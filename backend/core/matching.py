"""Visual matching signals (ORB keypoints, colour histogram, perceptual hash, logo) with caching."""

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import cv2
import imagehash
import numpy as np
from PIL import Image

from .logo import clear_logo_cache, find_logo_path, logo_match_score

SUPPORTED_EXTENSIONS = (".png", ".jpg", ".jpeg")


@dataclass
class ImageFeatures:
    """Precomputed visual features for a normalized screenshot."""

    rgb_array: np.ndarray
    gray_array: np.ndarray
    keypoints: tuple
    descriptors: np.ndarray | None
    color_hist: np.ndarray
    phash: imagehash.ImageHash


# Cache keyed by (resolved_path, mtime_ns, size_bytes, config_signature)
_REFERENCE_CACHE: dict[tuple[str, int, int, str], ImageFeatures] = {}


def normalize_image(img: Image.Image, target_width: int = 1000) -> Image.Image:
    """Convert image to RGB and resize proportionally to a standard width."""
    rgb = img.convert("RGB")
    if rgb.width <= 0 or rgb.height <= 0:
        raise ValueError("Image has invalid dimensions.")
    height = max(1, int(rgb.height * target_width / rgb.width))
    return rgb.resize((target_width, height))


def _config_signature(cfg: dict[str, Any]) -> str:
    relevant = {
        "image_width": cfg["image_width"],
        "orb_features": cfg["orb_features"],
        "color_hist_bins": cfg["color_hist_bins"],
    }
    return json.dumps(relevant, sort_keys=True)


def extract_features(img: Image.Image, cfg: dict[str, Any]) -> ImageFeatures:
    """Compute ORB keypoints, HSV colour histogram, and perceptual hash once."""
    normalized = normalize_image(img, target_width=int(cfg["image_width"]))
    rgb_array = np.array(normalized)

    gray = cv2.cvtColor(rgb_array, cv2.COLOR_RGB2GRAY)
    orb = cv2.ORB_create(int(cfg["orb_features"]))
    keypoints, descriptors = orb.detectAndCompute(gray, None)

    hsv = cv2.cvtColor(rgb_array, cv2.COLOR_RGB2HSV)
    bins = [int(b) for b in cfg["color_hist_bins"]]
    hist = cv2.calcHist([hsv], [0, 1, 2], None, bins, [0, 180, 0, 256, 0, 256])
    cv2.normalize(hist, hist, 1, 0, cv2.NORM_L1)

    phash = imagehash.phash(normalized)

    return ImageFeatures(
        rgb_array=rgb_array,
        gray_array=gray,
        keypoints=keypoints,
        descriptors=descriptors,
        color_hist=hist,
        phash=phash,
    )


def get_reference_features(path: Path, cfg: dict[str, Any]) -> ImageFeatures:
    """Load and cache reference features so each saved screenshot is processed once."""
    resolved = str(path.resolve())
    stat = path.stat()
    key = (resolved, stat.st_mtime_ns, stat.st_size, _config_signature(cfg))
    if key not in _REFERENCE_CACHE:
        with Image.open(path) as ref_img:
            _REFERENCE_CACHE[key] = extract_features(ref_img, cfg)
    return _REFERENCE_CACHE[key]


def clear_reference_cache() -> None:
    """Clear cached reference screenshot and logo features."""
    _REFERENCE_CACHE.clear()
    clear_logo_cache()


def cache_size() -> int:
    """Return the number of cached reference entries."""
    return len(_REFERENCE_CACHE)


def match_keypoints(
    query: ImageFeatures,
    ref: ImageFeatures,
    cfg: dict[str, Any],
) -> tuple[float, int, int, list[cv2.DMatch]]:
    """Return (score 0-1, raw match count, inlier count, sorted inlier matches)."""
    min_kp = int(cfg["min_keypoints"])
    min_matches = int(cfg["min_matches"])
    if (
        query.descriptors is None
        or ref.descriptors is None
        or len(query.keypoints) < min_kp
        or len(ref.keypoints) < min_kp
    ):
        return 0.0, 0, 0, []

    matches = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(
        query.descriptors, ref.descriptors
    )
    if len(matches) < min_matches:
        return 0.0, len(matches), 0, []

    src = np.float32([query.keypoints[m.queryIdx].pt for m in matches])
    dst = np.float32([ref.keypoints[m.trainIdx].pt for m in matches])
    _, mask = cv2.estimateAffinePartial2D(
        src, dst, ransacReprojThreshold=float(cfg["ransac_reproj_threshold"])
    )
    if mask is None:
        return 0.0, len(matches), 0, []

    mask_flat = mask.ravel().astype(bool)
    inlier_matches = [m for m, keep in zip(matches, mask_flat) if keep]
    inlier_matches.sort(key=lambda m: m.distance)
    inliers = len(inlier_matches)
    score = min(1.0, inliers / len(ref.keypoints))
    return score, len(matches), inliers, inlier_matches


def keypoint_score(query: ImageFeatures, ref: ImageFeatures, cfg: dict[str, Any]) -> tuple[float, int, int]:
    """Share of reference details that align geometrically (0-1), plus match/inlier counts."""
    score, raw_matches, inliers, _ = match_keypoints(query, ref, cfg)
    return score, raw_matches, inliers


def colour_score(query: ImageFeatures, ref: ImageFeatures) -> float:
    """HSV histogram similarity (0-1) using Bhattacharyya distance."""
    dist = cv2.compareHist(query.color_hist, ref.color_hist, cv2.HISTCMP_BHATTACHARYYA)
    return max(0.0, 1.0 - float(dist))


def layout_score(query: ImageFeatures, ref: ImageFeatures, cfg: dict[str, Any]) -> float:
    """Perceptual-hash similarity (0-1)."""
    diff = query.phash - ref.phash  # 0 same, ~32 unrelated
    max_dist = float(cfg["phash_max_distance"])
    return max(0.0, 1.0 - diff / max_dist)


def list_reference_files(refs_dir: Path) -> list[Path]:
    """Return sorted supported reference screenshot files in refs_dir."""
    if not refs_dir.exists():
        return []
    return sorted(
        p for p in refs_dir.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    )


def _weighted_total(
    k: float,
    c: float,
    l: float,
    logo: float | None,
    weights: dict[str, Any],
) -> int:
    w_d = float(weights["details"])
    w_c = float(weights["colour"])
    w_l = float(weights["layout"])
    w_logo = float(weights.get("logo", 0.0))

    if logo is not None and w_logo > 0:
        denom = w_d + w_c + w_l + w_logo
        score = (w_d * k + w_c * c + w_l * l + w_logo * logo) / denom
    else:
        denom = w_d + w_c + w_l
        score = (w_d * k + w_c * c + w_l * l) / denom
    return round(100 * score)


def compare_against_references(
    shot: Image.Image,
    refs_dir: Path,
    cfg: dict[str, Any],
    return_best_context: bool = False,
    logos_dir: Path | None = None,
) -> list[dict[str, Any]] | tuple[list[dict[str, Any]], dict[str, Any]]:
    """Score a screenshot against every reference image in refs_dir (and optional refs/logos/)."""
    ref_paths = list_reference_files(refs_dir)
    if not ref_paths:
        raise ValueError("No reference screenshots found in the refs folder.")

    effective_logos_dir = logos_dir if logos_dir is not None else (refs_dir / "logos")
    query = extract_features(shot, cfg)
    weights = cfg["weights"]

    rows: list[dict[str, Any]] = []
    best_context: dict[str, Any] | None = None
    best_score = -1

    for path in ref_paths:
        ref = get_reference_features(path, cfg)
        k, raw_matches, inliers, inlier_matches = match_keypoints(query, ref, cfg)
        c = colour_score(query, ref)
        l = layout_score(query, ref, cfg)
        logo_path = find_logo_path(path.stem, effective_logos_dir)
        logo_val = logo_match_score(query.gray_array, query.keypoints, query.descriptors, logo_path, cfg)

        # Dark-mode / inverted polarity fallback when brightness polarity differs sharply
        ev_query = query
        q_mean = float(np.mean(query.gray_array))
        r_mean = float(np.mean(ref.gray_array))
        if abs(q_mean - r_mean) > 85:
            inv_pil = Image.fromarray(cv2.bitwise_not(query.rgb_array))
            inv_query = extract_features(inv_pil, cfg)
            k_inv, raw_inv, inl_inv, matches_inv = match_keypoints(inv_query, ref, cfg)
            l_inv = layout_score(inv_query, ref, cfg)
            logo_inv = logo_match_score(inv_query.gray_array, inv_query.keypoints, inv_query.descriptors, logo_path, cfg)
            if k_inv > k:
                k, raw_matches, inliers, inlier_matches = k_inv, raw_inv, inl_inv, matches_inv
                ev_query = inv_query
            if l_inv > l:
                l = l_inv
            if logo_inv is not None and (logo_val is None or logo_inv > logo_val):
                logo_val = logo_inv
            c_inv = colour_score(inv_query, ref)
            if c_inv > c:
                c = c_inv

        total = _weighted_total(k, c, l, logo_val, weights)
        row: dict[str, Any] = {
            "bank": path.stem,
            "similarity": total,
            "details": round(100 * k),
            "colour": round(100 * c),
            "layout": round(100 * l),
            "logo": round(100 * logo_val) if logo_val is not None else None,
            "logo_available": logo_val is not None,
            "matches": raw_matches,
            "inliers": inliers,
        }
        rows.append(row)
        if total > best_score:
            best_score = total
            best_context = {
                "query": ev_query,
                "ref": ref,
                "bank": path.stem,
                "inliers": inliers,
                "inlier_matches": inlier_matches,
            }

    rows.sort(key=lambda r: r["similarity"], reverse=True)
    if return_best_context:
        return rows, best_context  # type: ignore[return-value]
    return rows

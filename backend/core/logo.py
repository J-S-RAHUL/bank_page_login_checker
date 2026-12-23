"""Offline logo matching using multi-scale template matching and ORB geometry."""

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

SUPPORTED_LOGO_EXTENSIONS = (".png", ".jpg", ".jpeg")


@dataclass
class LogoFeatures:
    """Cached grayscale template and ORB features for a bank logo."""

    gray: np.ndarray
    keypoints: tuple
    descriptors: np.ndarray | None


_LOGO_CACHE: dict[tuple[str, int, int, str], LogoFeatures] = {}


def clear_logo_cache() -> None:
    """Clear cached logo features."""
    _LOGO_CACHE.clear()


def find_logo_path(bank_stem: str, logos_dir: Path) -> Path | None:
    """Locate a logo image for bank_stem inside logos_dir, if present."""
    if not logos_dir.exists():
        return None
    for ext in SUPPORTED_LOGO_EXTENSIONS:
        candidate = logos_dir / f"{bank_stem}{ext}"
        if candidate.is_file():
            return candidate
    return None


def _logo_config_sig(cfg: dict[str, Any]) -> str:
    logo_cfg = cfg.get("logo", {})
    return json.dumps({"orb_features": int(logo_cfg.get("orb_features", 500))}, sort_keys=True)


def get_logo_features(path: Path, cfg: dict[str, Any]) -> LogoFeatures:
    """Load and cache grayscale template + ORB features for a saved logo."""
    resolved = str(path.resolve())
    stat = path.stat()
    key = (resolved, stat.st_mtime_ns, stat.st_size, _logo_config_sig(cfg))
    if key not in _LOGO_CACHE:
        with Image.open(path) as im:
            rgb = np.array(im.convert("RGB"))
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        max_kp = int(cfg.get("logo", {}).get("orb_features", 500))
        kp, des = cv2.ORB_create(max_kp).detectAndCompute(gray, None)
        _LOGO_CACHE[key] = LogoFeatures(gray=gray, keypoints=kp, descriptors=des)
    return _LOGO_CACHE[key]


def _template_match_score(query_gray: np.ndarray, logo_gray: np.ndarray, logo_cfg: dict[str, Any]) -> float:
    """Multi-scale normalized cross-correlation (0-1) searching logo inside screenshot."""
    q_h, q_w = query_gray.shape[:2]
    l_h, l_w = logo_gray.shape[:2]
    if l_h < 8 or l_w < 8 or q_h < 8 or q_w < 8:
        return 0.0

    scale_min = float(logo_cfg.get("scale_min", 0.25))
    scale_max = float(logo_cfg.get("scale_max", 1.6))
    steps = max(2, int(logo_cfg.get("scale_steps", 14)))
    best = 0.0

    for scale in np.linspace(scale_min, scale_max, steps):
        new_w = int(round(l_w * scale))
        new_h = int(round(l_h * scale))
        if new_w < 12 or new_h < 12 or new_w >= q_w or new_h >= q_h:
            continue
        interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR
        resized = cv2.resize(logo_gray, (new_w, new_h), interpolation=interp)
        if np.std(resized) < 1.0:
            continue
        res = cv2.matchTemplate(query_gray, resized, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, _ = cv2.minMaxLoc(res)
        if max_val > best:
            best = float(max_val)

    return max(0.0, min(1.0, best))


def _orb_logo_score(
    query_kp: tuple,
    query_des: np.ndarray | None,
    logo: LogoFeatures,
    cfg: dict[str, Any],
) -> float:
    """Geometric ORB match score (0-1) between logo and full screenshot."""
    logo_cfg = cfg.get("logo", {})
    min_inliers = int(logo_cfg.get("min_orb_inliers", 6))
    if (
        query_des is None
        or logo.descriptors is None
        or len(query_kp) < min_inliers
        or len(logo.keypoints) < min_inliers
    ):
        return 0.0

    matches = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(
        logo.descriptors, query_des
    )
    if len(matches) < min_inliers:
        return 0.0

    src = np.float32([logo.keypoints[m.queryIdx].pt for m in matches])
    dst = np.float32([query_kp[m.trainIdx].pt for m in matches])
    _, mask = cv2.estimateAffinePartial2D(
        src, dst, ransacReprojThreshold=float(cfg.get("ransac_reproj_threshold", 5.0))
    )
    if mask is None:
        return 0.0

    inliers = int(mask.sum())
    if inliers < min_inliers:
        return 0.0
    return min(1.0, inliers / max(1, len(logo.keypoints)))


def logo_match_score(
    query_gray: np.ndarray,
    query_kp: tuple,
    query_des: np.ndarray | None,
    logo_path: Path | None,
    cfg: dict[str, Any],
) -> float | None:
    """Return logo similarity (0-1) when logo_path exists, otherwise None."""
    if logo_path is None:
        return None
    logo_cfg = cfg.get("logo", {})
    logo = get_logo_features(logo_path, cfg)
    tmpl = _template_match_score(query_gray, logo.gray, logo_cfg)
    orb = _orb_logo_score(query_kp, query_des, logo, cfg)
    raw = max(tmpl, orb)
    # Treat weak accidental matches below floor as low signal
    min_floor = float(logo_cfg.get("min_match_score", 0.45))
    return raw if raw >= min_floor else raw * 0.5

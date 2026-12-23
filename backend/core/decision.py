"""Decision engine combining visual signals, logo matching, and URL comparison."""

import json
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

from .config import DOMAINS_FILE, REFS_DIR, load_config
from .domain import analyze_url_against_official, check_domain
from .evidence import render_evidence_image
from .logo import find_logo_path, logo_match_score
from .matching import (
    _weighted_total,
    colour_score,
    compare_against_references,
    extract_features,
    layout_score,
    match_keypoints,
)

# Risk flag codes that indicate active URL spoofing/impersonation even if the page looks redesigned.
_STRONG_SPOOF_CODES = {
    "subdomain_spoof",
    "typosquat",
    "punycode_homograph",
    "path_spoof",
    "userinfo_trick",
    "brand_in_wrong_domain",
    "http_downgrade",
}


def analyze_screenshot(
    shot: Image.Image,
    url: str = "",
    refs: Path | str = REFS_DIR,
    domains_file: Path | str = DOMAINS_FILE,
    config: dict[str, Any] | None = None,
    include_evidence: bool = False,
    logos_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Compare a screenshot against saved banks and decide the verdict."""
    started = time.perf_counter()
    cfg = config if config is not None else load_config()
    domains_path = Path(domains_file)
    domains = json.loads(domains_path.read_text(encoding="utf-8")) if domains_path.exists() else {}
    effective_logos = Path(logos_dir) if logos_dir is not None else (Path(refs) / "logos")

    if include_evidence:
        rows, best_context = compare_against_references(
            shot,
            Path(refs),
            cfg,
            return_best_context=True,
            logos_dir=effective_logos,
        )
    else:
        rows = compare_against_references(
            shot,
            Path(refs),
            cfg,
            logos_dir=effective_logos,
        )
        best_context = None

    best = rows[0]
    match_threshold = float(cfg["match_threshold"])

    bank_domains = domains.get(best["bank"], [])
    domain_result = analyze_url_against_official(url, bank_domains)
    reasons: list[str] = []

    logo_summary = f", logo {best['logo']}%" if best.get("logo") is not None else ""
    signals_line = (
        f"Visual similarity is {best['similarity']}% "
        f"(details {best['details']}%, layout {best['layout']}%, colour {best['colour']}%{logo_summary})."
    )

    if best["similarity"] < match_threshold:
        verdict = "Unknown"
        matched_brand = None
        reason = "No saved bank page matches. This does not mean the page is safe."
        reasons.append(reason)
        reasons.append(
            f"Closest visual score was {best['similarity']}% ({best['bank']}), below the {int(match_threshold)}% match threshold."
        )
    elif not domain_result["url_provided"]:
        verdict = "Check the address"
        matched_brand = best["bank"]
        reason = f"Looks like {best['bank']}. Add the URL to verify it."
        reasons.append(reason)
        reasons.append(signals_line)
    elif domain_result["is_official"] and not domain_result.get("https_downgrade"):
        verdict = "Safe"
        matched_brand = best["bank"]
        reason = f"Looks like {best['bank']} and is on its official domain."
        reasons.append(reason)
        reasons.append(
            f"Hostname '{domain_result['hostname']}' matches official domain '{domain_result['matched_domain']}'."
        )
        reasons.append(signals_line)
    else:
        verdict = "Suspicious"
        matched_brand = best["bank"]
        reason = f"Looks like {best['bank']} but the domain is not official."
        reasons.append(reason)
        for flag in domain_result.get("risk_flags", []):
            reasons.append(flag["message"])
        reasons.append(signals_line)

    evidence_img = None
    if include_evidence and best_context is not None:
        evidence_img = render_evidence_image(
            query=best_context["query"],
            ref=best_context["ref"],
            bank_name=best_context["bank"],
            inlier_matches=best_context["inlier_matches"],
            total_inliers=best_context["inliers"],
            max_matches=int(cfg.get("evidence_max_matches", 80)),
        )

    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)

    result: dict[str, Any] = {
        "verdict": verdict,
        "matched_brand": matched_brand,
        "similarity": best["similarity"],
        "signals": {
            "details": best["details"],
            "colour": best["colour"],
            "layout": best["layout"],
            "logo": best.get("logo"),
        },
        "domain_check": domain_result,
        "reason": reason,
        "reasons": reasons,
        "elapsed_ms": elapsed_ms,
        "best": best,
        "all": rows,
    }
    if include_evidence:
        result["evidence_image"] = evidence_img
    return result


def compare_pages(
    suspect_shot: Image.Image,
    official_shot: Image.Image,
    user_url: str = "",
    official_url: str = "",
    official_label: str = "Official Page",
    official_domains: list[str] | None = None,
    logo_path: Path | None = None,
    config: dict[str, Any] | None = None,
    include_evidence: bool = True,
) -> dict[str, Any]:
    """Directly compare a suspect/uploaded page against an original official bank page."""
    started = time.perf_counter()
    cfg = config if config is not None else load_config()
    weights = cfg["weights"]

    query = extract_features(suspect_shot, cfg)
    ref = extract_features(official_shot, cfg)

    k, raw_matches, inliers, inlier_matches = match_keypoints(query, ref, cfg)
    c = colour_score(query, ref)
    l = layout_score(query, ref, cfg)
    logo_val = logo_match_score(query.gray_array, query.keypoints, query.descriptors, logo_path, cfg)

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

    similarity = _weighted_total(k, c, l, logo_val, weights)
    row = {
        "bank": official_label,
        "similarity": similarity,
        "details": round(100 * k),
        "colour": round(100 * c),
        "layout": round(100 * l),
        "logo": round(100 * logo_val) if logo_val is not None else None,
        "logo_available": logo_val is not None,
        "matches": raw_matches,
        "inliers": inliers,
    }

    domain_list = list(official_domains or [])
    domain_result = analyze_url_against_official(
        user_url=user_url,
        official_domains=domain_list,
        official_url=official_url,
    )
    flag_codes = {f["code"] for f in domain_result.get("risk_flags", [])}
    has_strong_spoof = bool(flag_codes & _STRONG_SPOOF_CODES)
    match_threshold = float(cfg["match_threshold"])
    visually_similar = similarity >= match_threshold

    logo_summary = f", logo {row['logo']}%" if row["logo"] is not None else ""
    signals_line = (
        f"Visual similarity vs original is {similarity}% "
        f"(details {row['details']}%, layout {row['layout']}%, colour {row['colour']}%{logo_summary})."
    )

    reasons: list[str] = []
    if domain_result["url_provided"] and domain_result.get("https_downgrade"):
        verdict = "Suspicious"
        matched_brand = official_label if visually_similar else None
        reason = "Insecure HTTP downgrade detected compared to the official HTTPS URL."
        reasons.append(reason)
        for flag in domain_result.get("risk_flags", []):
            reasons.append(flag["message"])
        reasons.append(signals_line)
    elif domain_result["url_provided"] and domain_result["is_official"]:
        if visually_similar:
            verdict = "Safe"
            matched_brand = official_label
            reason = f"Matches the official domain and looks like {official_label}."
            reasons.append(reason)
            reasons.append(
                f"Hostname '{domain_result['hostname']}' matches official '{domain_result['matched_domain']}'."
            )
            reasons.append(signals_line)
        else:
            verdict = "Check the address"
            matched_brand = official_label
            reason = (
                f"Domain matches '{domain_result['matched_domain']}', but the page looks noticeably different "
                f"({similarity}%). It may be redesigned, loading slowly, or showing a different screen."
            )
            reasons.append(reason)
            reasons.append(signals_line)
    elif visually_similar and not domain_result["url_provided"]:
        verdict = "Check the address"
        matched_brand = official_label
        reason = f"Visually matches {official_label} ({similarity}%). Add the page URL to verify it."
        reasons.append(reason)
        reasons.append(signals_line)
    elif visually_similar and domain_result["url_provided"]:
        verdict = "Suspicious"
        matched_brand = official_label
        reason = f"Looks like {official_label} ({similarity}%) but is on a different/unofficial URL."
        reasons.append(reason)
        for flag in domain_result.get("risk_flags", []):
            reasons.append(flag["message"])
        reasons.append(signals_line)
    elif has_strong_spoof:
        verdict = "Suspicious"
        matched_brand = None
        reason = "URL shows strong impersonation/lookalike signs against the official bank address."
        reasons.append(reason)
        for flag in domain_result.get("risk_flags", []):
            reasons.append(flag["message"])
        reasons.append(signals_line)
    else:
        verdict = "Unknown"
        matched_brand = None
        reason = "Page does not match the original visually or by domain. This does not mean the page is safe."
        reasons.append(reason)
        for flag in domain_result.get("risk_flags", []):
            reasons.append(flag["message"])
        reasons.append(signals_line)

    evidence_img = None
    if include_evidence:
        evidence_img = render_evidence_image(
            query=ev_query,
            ref=ref,
            bank_name=official_label,
            inlier_matches=inlier_matches,
            total_inliers=inliers,
            max_matches=int(cfg.get("evidence_max_matches", 80)),
        )

    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    result: dict[str, Any] = {
        "verdict": verdict,
        "matched_brand": matched_brand,
        "similarity": similarity,
        "signals": {
            "details": row["details"],
            "colour": row["colour"],
            "layout": row["layout"],
            "logo": row["logo"],
        },
        "domain_check": domain_result,
        "reason": reason,
        "reasons": reasons,
        "elapsed_ms": elapsed_ms,
        "best": row,
        "all": [row],
    }
    if include_evidence:
        result["evidence_image"] = evidence_img
    return result


def check(
    shot: Image.Image,
    url: str = "",
    refs: Path | str = REFS_DIR,
    domains_file: Path | str = DOMAINS_FILE,
) -> dict[str, Any]:
    """Compatibility wrapper matching the original detector.check signature."""
    return analyze_screenshot(shot, url=url, refs=refs, domains_file=domains_file)

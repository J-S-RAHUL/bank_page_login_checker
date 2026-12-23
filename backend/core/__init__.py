"""Core visual matching, logo matching, URL comparison, evidence drawing, and decision logic."""

from .config import CONFIG_FILE, DOMAINS_FILE, LOGOS_DIR, PROJECT_ROOT, REFS_DIR, load_config
from .decision import analyze_screenshot, check, compare_pages
from .domain import analyze_url_against_official, check_domain, extract_hostname, official
from .evidence import render_evidence_image
from .logo import clear_logo_cache, find_logo_path
from .matching import clear_reference_cache, list_reference_files, normalize_image

__all__ = [
    "CONFIG_FILE",
    "DOMAINS_FILE",
    "LOGOS_DIR",
    "PROJECT_ROOT",
    "REFS_DIR",
    "analyze_screenshot",
    "analyze_url_against_official",
    "check",
    "check_domain",
    "clear_logo_cache",
    "clear_reference_cache",
    "compare_pages",
    "extract_hostname",
    "find_logo_path",
    "list_reference_files",
    "load_config",
    "normalize_image",
    "official",
    "render_evidence_image",
]

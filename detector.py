"""Thin wrapper keeping existing app.py and test.py compatible with backend.core."""

from backend.core import (
    analyze_screenshot,
    check,
    load_config,
    normalize_image as load,
    official,
)

MATCH_AT = load_config()["match_threshold"]

__all__ = ["MATCH_AT", "analyze_screenshot", "check", "load", "official"]
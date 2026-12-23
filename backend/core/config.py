"""Configuration loading and shared project paths."""

import json
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
CONFIG_FILE = BACKEND_DIR / "config.json"
REFS_DIR = PROJECT_ROOT / "refs"
LOGOS_DIR = REFS_DIR / "logos"
DOMAINS_FILE = PROJECT_ROOT / "domains.json"


def load_config(config_path: Path | str = CONFIG_FILE) -> dict[str, Any]:
    """Read detection weights and thresholds from the single JSON config file."""
    path = Path(config_path)
    return json.loads(path.read_text(encoding="utf-8"))

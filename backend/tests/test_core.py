"""Phase 1 tests for core visual matching, domain checks, and decision logic."""

import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from backend.core import analyze_screenshot, check_domain, clear_reference_cache
from backend.core.matching import cache_size


def make_page(name: str, colour: str, style: int, dy: int = 0) -> Image.Image:
    im = Image.new("RGB", (1200, 800), "white")
    d = ImageDraw.Draw(im)
    f = lambda s: ImageFont.load_default(size=s)
    if style == 0:
        d.rectangle([0, 0, 1200, 110], fill=colour)
        d.text((40, 30), name, font=f(44), fill="white")
        x = 700
    elif style == 1:
        d.rectangle([0, 0, 380, 800], fill=colour)
        d.text((40, 60), name, font=f(40), fill="white")
        x = 540
    else:
        d.ellipse([520, 30, 680, 190], fill=colour)
        d.text((470, 210), name, font=f(36), fill=colour)
        x = 400
    top = 270 + dy
    for i, t in enumerate(["User ID", "Password"]):
        d.text((x, top + i * 110), t, font=f(24), fill="black")
        d.rectangle([x, top + 35 + i * 110, x + 400, top + 85 + i * 110], outline="gray", width=2)
    d.rectangle([x, top + 240, x + 400, top + 300], fill=colour)
    d.text((x + 140, top + 252), "LOG IN", font=f(28), fill="white")
    d.text((40, 750), f"DEMO {name} secure net banking terms help", font=f(20), fill="gray")
    return im


@pytest.fixture
def demo_refs(tmp_path: Path):
    clear_reference_cache()
    make_page("Alpha Bank", "#14396b", 0).save(tmp_path / "alpha.png")
    make_page("Beta Bank", "#8b1e2d", 1).save(tmp_path / "beta.png")
    domains_file = tmp_path / "domains.json"
    domains_file.write_text(
        json.dumps({"alpha": ["alpha.example"], "beta": ["beta.example"]}),
        encoding="utf-8",
    )
    return tmp_path, domains_file


@pytest.mark.parametrize(
    "label,img_factory,url,expected",
    [
        ("genuine page", lambda: make_page("Alpha Bank", "#14396b", 0), "https://login.alpha.example", "Safe"),
        ("copy, other URL", lambda: make_page("Alpha Bank", "#14396b", 0), "http://secure-verify.test", "Suspicious"),
        ("lookalike domain", lambda: make_page("Alpha Bank", "#14396b", 0), "http://alpha.example.evil.test", "Suspicious"),
        (
            "moved form, smaller",
            lambda: make_page("Alpha Bank", "#14396b", 0, 40).resize((900, 600)),
            "http://x.test",
            "Suspicious",
        ),
        ("no url provided", lambda: make_page("Alpha Bank", "#14396b", 0), "", "Check the address"),
        ("unrelated page", lambda: make_page("City Library", "#2e7d4f", 2), "http://x.test", "Unknown"),
    ],
)
def test_verdicts(demo_refs, label, img_factory, url, expected):
    refs_dir, domains_file = demo_refs
    result = analyze_screenshot(img_factory(), url=url, refs=refs_dir, domains_file=domains_file)
    assert result["verdict"] == expected, f"{label}: got {result['verdict']} ({result['best']})"
    assert set(result["signals"].keys()) == {"details", "colour", "layout", "logo"}
    assert result["elapsed_ms"] >= 0
    assert len(result["reasons"]) >= 1
    if expected == "Unknown":
        assert result["matched_brand"] is None
        assert "not mean" in result["reason"].lower()


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://alpha.example", True),
        ("https://login.alpha.example/signin", True),
        ("https://a.b.alpha.example", True),
        ("https://ALPHA.EXAMPLE.", True),
        ("alpha.example", True),
        ("http://alpha.example.evil.test", False),
        ("https://notalpha.example", False),
        ("https://alpha.example@evil.test", False),
        ("https://evil.test/alpha.example", False),
        ("", False),
    ],
)
def test_domain_check(url, expected):
    res = check_domain(url, ["alpha.example"])
    assert res["is_official"] is expected


def test_empty_refs_raises(tmp_path: Path):
    domains_file = tmp_path / "domains.json"
    domains_file.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="No reference screenshots"):
        analyze_screenshot(make_page("Alpha Bank", "#14396b", 0), refs=tmp_path, domains_file=domains_file)


def test_reference_cache_reuses_features(demo_refs):
    refs_dir, domains_file = demo_refs
    assert cache_size() == 0
    analyze_screenshot(make_page("Alpha Bank", "#14396b", 0), refs=refs_dir, domains_file=domains_file)
    assert cache_size() == 2
    analyze_screenshot(make_page("Beta Bank", "#8b1e2d", 1), refs=refs_dir, domains_file=domains_file)
    assert cache_size() == 2

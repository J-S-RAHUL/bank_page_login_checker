"""Tests for direct original-vs-suspect comparison and URL impersonation detection."""

from io import BytesIO
from pathlib import Path
import py_compile

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
import pytest

from backend.core import analyze_url_against_official, clear_reference_cache, compare_pages
from backend.main import create_app


def _make_page(name: str, colour: str, style: int = 0) -> Image.Image:
    im = Image.new("RGB", (1200, 800), "#f3f5f8")
    d = ImageDraw.Draw(im)
    f = lambda s: ImageFont.load_default(size=s)
    if style == 0:
        d.rectangle([0, 0, 1200, 110], fill=colour)
        d.text((40, 30), name, font=f(42), fill="white")
        x = 700
    else:
        d.ellipse([520, 30, 680, 190], fill=colour)
        d.text((460, 210), name, font=f(38), fill=colour)
        x = 400
    d.rectangle([x, 220, x + 400, 560], fill="white", outline="#cbd5e1", width=2)
    d.text((x + 30, 250), "User ID", font=f(24), fill="black")
    d.rectangle([x + 30, 290, x + 370, 340], outline="gray", width=2)
    d.rectangle([x + 30, 460, x + 370, 520], fill=colour)
    d.text((x + 140, 474), "LOG IN", font=f(26), fill="white")
    return im


def _png_bytes(img: Image.Image) -> bytes:
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.parametrize(
    "user_url,official_url,expected_official,expected_code",
    [
        ("https://login.veridian.example/auth", "https://veridian.example", True, None),
        ("https://veridian.example", "https://login.veridian.example", True, None),
        ("http://veridian.example/login", "https://veridian.example", True, "http_downgrade"),
        ("https://veridian.example.evil.test/login", "https://veridian.example", False, "subdomain_spoof"),
        ("https://verldian.example/login", "https://veridian.example", False, "typosquat"),
        ("https://v3ridian.example/login", "https://veridian.example", False, "typosquat"),
        ("https://xn--veridin-8ya.example/", "https://veridian.example", False, "punycode_homograph"),
        ("https://evil.test/veridian.example/login", "https://veridian.example", False, "path_spoof"),
        ("https://veridian.example@evil.test/login", "https://veridian.example", False, "userinfo_trick"),
        ("http://203.0.113.10/login", "https://veridian.example", False, "ip_address_host"),
        ("https://secure-veridian-help.test/", "https://veridian.example", False, "brand_in_wrong_domain"),
    ],
)
def test_url_impersonation_flags(user_url, official_url, expected_official, expected_code):
    res = analyze_url_against_official(user_url, [], official_url=official_url)
    assert res["is_official"] is expected_official
    codes = {f["code"] for f in res["risk_flags"]}
    if expected_code is None:
        assert codes == set()
    else:
        assert expected_code in codes, f"Expected {expected_code} in {codes} for {user_url}"


def test_compare_pages_verdicts():
    orig = _make_page("DEMO Veridian Bank", "#0f3d5e", style=0)
    other = _make_page("DEMO City Library", "#2e7d4f", style=1)

    r_safe = compare_pages(orig, orig, user_url="https://login.veridian.example", official_url="https://veridian.example")
    assert r_safe["verdict"] == "Safe"
    assert r_safe["evidence_image"] is not None

    r_clone = compare_pages(orig, orig, user_url="http://unrelated-phish.test", official_url="https://veridian.example")
    assert r_clone["verdict"] == "Suspicious"

    r_downgrade = compare_pages(orig, orig, user_url="http://veridian.example", official_url="https://veridian.example")
    assert r_downgrade["verdict"] == "Suspicious"
    assert any(f["code"] == "http_downgrade" for f in r_downgrade["domain_check"]["risk_flags"])

    r_typosquat = compare_pages(other, orig, user_url="https://verldian.example", official_url="https://veridian.example")
    assert r_typosquat["verdict"] == "Suspicious"

    r_redesigned = compare_pages(other, orig, user_url="https://veridian.example", official_url="https://veridian.example")
    assert r_redesigned["verdict"] == "Check the address"

    r_no_url = compare_pages(orig, orig, user_url="", official_url="https://veridian.example")
    assert r_no_url["verdict"] == "Check the address"

    r_unknown = compare_pages(other, orig, user_url="https://random-library.test", official_url="https://veridian.example")
    assert r_unknown["verdict"] == "Unknown"
    assert "not mean" in r_unknown["reason"].lower()


def test_api_scan_compare_and_save_reference(tmp_path: Path):
    clear_reference_cache()
    app = create_app(
        refs_dir=tmp_path / "refs",
        domains_file=tmp_path / "domains.json",
        db_path=tmp_path / "data" / "cs05.db",
        evidence_dir=tmp_path / "data" / "evidence",
        allow_demo_localhost=False,
    )
    orig = _make_page("DEMO Veridian Bank", "#0f3d5e", style=0)
    with TestClient(app) as client:
        res = client.post(
            "/scan/compare",
            data={
                "official_url": "https://veridian.example",
                "suspect_url": "https://veridian.example.evil.test/login",
                "bank_name": "Veridian DEMO",
                "save_reference": "true",
            },
            files={
                "official_file": ("orig.png", _png_bytes(orig), "image/png"),
                "suspect_file": ("sus.png", _png_bytes(orig), "image/png"),
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["verdict"] == "Suspicious"
        assert body["reference_saved"] == "veridian-demo"
        assert body["evidence_url"] == f"/scans/{body['id']}/evidence"
        assert any(f["code"] == "subdomain_spoof" for f in body["domain_check"]["risk_flags"])

        ev = client.get(body["evidence_url"])
        assert ev.status_code == 200
        assert ev.headers["content-type"] == "image/png"

        refs = client.get("/references").json()["references"]
        assert len(refs) == 1
        assert refs[0]["domains"] == ["veridian.example"]

        # Subsequent offline scan works using the saved reference
        offline = client.post(
            "/scan/image",
            data={"url": "https://login.veridian.example"},
            files={"file": ("shot.png", _png_bytes(orig), "image/png")},
        )
        assert offline.status_code == 200
        assert offline.json()["verdict"] == "Safe"

        # Unsafe URLs are still blocked
        blocked = client.post(
            "/scan/compare",
            data={
                "official_url": "http://169.254.169.254/",
                "suspect_url": "https://example.com",
            },
        )
        assert blocked.status_code == 400


def test_updated_streamlit_ui_compiles():
    ui_file = Path(__file__).resolve().parents[2] / "ui" / "app.py"
    py_compile.compile(str(ui_file), doraise=True)

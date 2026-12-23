"""Tests for logo matching (Phase 4), safe URL capture (Phase 5), and UI syntax (Phase 3)."""

from io import BytesIO
from pathlib import Path
import py_compile
import socket

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
import pytest

from backend.capture import UnsafeURLError, validate_capture_url
from backend.core import analyze_screenshot, clear_reference_cache
from backend.main import create_app


def _make_logo(accent: str, primary: str) -> Image.Image:
    im = Image.new("RGB", (90, 90), primary)
    d = ImageDraw.Draw(im)
    d.polygon([(45, 8), (82, 45), (45, 82), (8, 45)], fill=accent)
    d.ellipse([30, 30, 60, 60], fill=primary)
    return im


def _make_branded_page(name: str, primary: str, accent: str, logo: Image.Image) -> Image.Image:
    im = Image.new("RGB", (1200, 800), "#f3f5f8")
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 1200, 110], fill=primary)
    im.paste(logo, (30, 10))
    d.text((140, 30), name, font=ImageFont.load_default(size=42), fill="white")
    d.rectangle([700, 200, 1100, 600], fill="white", outline="#cbd5e1", width=2)
    d.text((740, 240), "DEMO User ID", font=ImageFont.load_default(size=24), fill="black")
    d.rectangle([740, 280, 1060, 330], outline="gray", width=2)
    d.rectangle([740, 480, 1060, 540], fill=primary)
    d.text((840, 495), "LOG IN", font=ImageFont.load_default(size=26), fill="white")
    return im


def _png_bytes(img: Image.Image) -> bytes:
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_logo_matching_signal_present_and_high(tmp_path: Path):
    clear_reference_cache()
    refs_dir = tmp_path / "refs"
    logos_dir = refs_dir / "logos"
    logos_dir.mkdir(parents=True)

    logo = _make_logo("#facc15", "#0f3d5e")
    page = _make_branded_page("DEMO Veridian", "#0f3d5e", "#facc15", logo)
    page.save(refs_dir / "veridian.png")
    logo.save(logos_dir / "veridian.png")

    domains = tmp_path / "domains.json"
    domains.write_text('{"veridian": ["veridian.example"]}', encoding="utf-8")

    res = analyze_screenshot(page, url="https://evil.test", refs=refs_dir, domains_file=domains)
    assert res["verdict"] == "Suspicious"
    assert res["signals"]["logo"] is not None
    assert res["signals"]["logo"] >= 80


def test_reference_upload_with_optional_logo(tmp_path: Path):
    clear_reference_cache()
    app = create_app(
        refs_dir=tmp_path / "refs",
        domains_file=tmp_path / "domains.json",
        db_path=tmp_path / "data" / "cs05.db",
        evidence_dir=tmp_path / "data" / "evidence",
        allow_demo_localhost=False,
    )
    logo = _make_logo("#38bdf8", "#0f3d5e")
    page = _make_branded_page("DEMO Bank", "#0f3d5e", "#38bdf8", logo)
    with TestClient(app) as client:
        res = client.post(
            "/references",
            data={"bank": "demo_bank", "domains": "demobank.example"},
            files={
                "file": ("page.png", _png_bytes(page), "image/png"),
                "logo": ("logo.png", _png_bytes(logo), "image/png"),
            },
        )
        assert res.status_code == 201
        assert res.json()["has_logo"] is True

        refs = client.get("/references").json()["references"]
        assert refs[0]["has_logo"] is True


@pytest.mark.parametrize(
    "bad_url",
    [
        "file:///C:/Windows/win.ini",
        "ftp://example.com/file",
        "javascript:alert(1)",
        "http://user:pass@example.com",
        "http://127.0.0.1:8081/index.html",
        "http://localhost:8081/index.html",
        "http://[::1]:8081/index.html",
        "http://[::ffff:127.0.0.1]:8081/",
        "http://10.0.0.1/admin",
        "http://192.168.1.1/",
        "http://172.16.0.5/",
        "http://169.254.169.254/latest/meta-data/",
        "http://internal.local/",
        "http://service.internal/",
    ],
)
def test_capture_url_blocks_unsafe_targets(bad_url: str):
    with pytest.raises(UnsafeURLError):
        validate_capture_url(bad_url, allow_demo_localhost=False)


def test_capture_url_blocks_dns_rebinding_to_private_ip():
    def fake_resolver(_host, _port, type=None):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.20.30.40", 80))]

    with pytest.raises(UnsafeURLError, match="blocked internal address"):
        validate_capture_url(
            "https://looks-public.example/",
            allow_demo_localhost=False,
            resolver=fake_resolver,
        )


def test_capture_url_allows_localhost_only_in_demo_mode():
    assert validate_capture_url("http://127.0.0.1:8081/index.html", allow_demo_localhost=True)
    assert validate_capture_url("http://localhost:8081/index.html", allow_demo_localhost=True)
    with pytest.raises(UnsafeURLError):
        validate_capture_url("http://10.0.0.1:8081/index.html", allow_demo_localhost=True)


def test_api_scan_url_rejects_unsafe_url_with_400(tmp_path: Path):
    clear_reference_cache()
    app = create_app(
        refs_dir=tmp_path / "refs",
        domains_file=tmp_path / "domains.json",
        db_path=tmp_path / "data" / "cs05.db",
        evidence_dir=tmp_path / "data" / "evidence",
        allow_demo_localhost=False,
    )
    with TestClient(app) as client:
        res = client.post("/scan/url", json={"url": "http://127.0.0.1:8081/index.html"})
        assert res.status_code == 400
        assert "blocked" in res.json()["detail"].lower()

        res2 = client.post("/scan/url", json={"url": "file:///etc/passwd"})
        assert res2.status_code == 400


def test_streamlit_ui_compiles_cleanly():
    ui_file = Path(__file__).resolve().parents[2] / "ui" / "app.py"
    py_compile.compile(str(ui_file), doraise=True)

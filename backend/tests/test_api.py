"""Phase 2 tests for FastAPI endpoints, upload validation, SQLite history, and evidence PNGs."""

from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
import pytest

from backend.core import clear_reference_cache
from backend.main import create_app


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


def to_bytes(img: Image.Image, fmt: str = "PNG") -> bytes:
    buf = BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


@pytest.fixture
def client(tmp_path: Path):
    clear_reference_cache()
    app = create_app(
        refs_dir=tmp_path / "refs",
        domains_file=tmp_path / "domains.json",
        db_path=tmp_path / "data" / "cs05.db",
        evidence_dir=tmp_path / "data" / "evidence",
    )
    with TestClient(app) as tc:
        yield tc


@pytest.fixture
def seeded_client(client: TestClient):
    r1 = client.post(
        "/references",
        data={"bank": "alpha", "display_name": "Alpha Bank", "domains": "alpha.example"},
        files={"file": ("alpha.png", to_bytes(make_page("Alpha Bank", "#14396b", 0)), "image/png")},
    )
    assert r1.status_code == 201
    r2 = client.post(
        "/references",
        data={"bank": "beta", "display_name": "Beta Bank", "domains": "https://beta.example/login"},
        files={"file": ("beta.png", to_bytes(make_page("Beta Bank", "#8b1e2d", 1)), "image/png")},
    )
    assert r2.status_code == 201
    return client


def test_health(client: TestClient):
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["offline"] is True
    assert body["references_count"] == 0


def test_scan_with_empty_refs_returns_400(client: TestClient):
    res = client.post(
        "/scan/image",
        data={"url": "https://alpha.example"},
        files={"file": ("shot.png", to_bytes(make_page("Alpha Bank", "#14396b", 0)), "image/png")},
    )
    assert res.status_code == 400
    assert "reference" in res.json()["detail"].lower()


def test_references_crud_and_validation(seeded_client: TestClient):
    res = seeded_client.get("/references")
    assert res.status_code == 200
    refs = res.json()["references"]
    assert res.json()["count"] == 2
    by_bank = {r["bank"]: r for r in refs}
    assert by_bank["alpha"]["domains"] == ["alpha.example"]
    assert by_bank["beta"]["domains"] == ["beta.example"]

    bad_name = seeded_client.post(
        "/references",
        data={"bank": "../evil", "domains": "evil.test"},
        files={"file": ("evil.png", to_bytes(make_page("Alpha Bank", "#14396b", 0)), "image/png")},
    )
    assert bad_name.status_code == 400


@pytest.mark.parametrize(
    "img_factory,url,fmt,content_type,expected_verdict",
    [
        (lambda: make_page("Alpha Bank", "#14396b", 0), "https://login.alpha.example", "PNG", "image/png", "Safe"),
        (lambda: make_page("Alpha Bank", "#14396b", 0), "https://secure-verify.test", "JPEG", "image/jpeg", "Suspicious"),
        (lambda: make_page("Alpha Bank", "#14396b", 0), "http://alpha.example.evil.test", "PNG", "image/png", "Suspicious"),
        (lambda: make_page("Alpha Bank", "#14396b", 0), "", "PNG", "image/png", "Check the address"),
        (lambda: make_page("City Library", "#2e7d4f", 2), "http://x.test", "PNG", "image/png", "Unknown"),
    ],
)
def test_scan_image_verdicts_and_fields(
    seeded_client: TestClient, img_factory, url, fmt, content_type, expected_verdict
):
    ext = "png" if fmt == "PNG" else "jpg"
    res = seeded_client.post(
        "/scan/image",
        data={"url": url},
        files={"file": (f"shot.{ext}", to_bytes(img_factory(), fmt=fmt), content_type)},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["verdict"] == expected_verdict
    for key in (
        "id",
        "created_at",
        "verdict",
        "matched_brand",
        "similarity",
        "signals",
        "domain_check",
        "reasons",
        "elapsed_ms",
        "evidence_url",
    ):
        assert key in body
    assert set(body["signals"].keys()) == {"details", "colour", "layout", "logo"}
    assert body["elapsed_ms"] >= 0
    assert body["evidence_url"] == f"/scans/{body['id']}/evidence"
    if expected_verdict == "Unknown":
        assert body["matched_brand"] is None
        assert "not mean" in body["reasons"][0].lower()

    ev = seeded_client.get(body["evidence_url"])
    assert ev.status_code == 200
    assert ev.headers["content-type"] == "image/png"
    with Image.open(BytesIO(ev.content)) as ev_img:
        assert ev_img.format == "PNG"
        assert ev_img.width > 1000


def test_history_persistence_and_404(seeded_client: TestClient):
    r1 = seeded_client.post(
        "/scan/image",
        data={"url": "https://login.alpha.example"},
        files={"file": ("a.png", to_bytes(make_page("Alpha Bank", "#14396b", 0)), "image/png")},
    ).json()
    r2 = seeded_client.post(
        "/scan/image",
        data={"url": "http://fake.test"},
        files={"file": ("b.png", to_bytes(make_page("Beta Bank", "#8b1e2d", 1)), "image/png")},
    ).json()

    history = seeded_client.get("/scans")
    assert history.status_code == 200
    assert history.json()["count"] == 2
    assert [s["id"] for s in history.json()["scans"]] == [r2["id"], r1["id"]]

    detail = seeded_client.get(f"/scans/{r1['id']}")
    assert detail.status_code == 200
    assert detail.json()["verdict"] == "Safe"

    assert seeded_client.get("/scans/99999").status_code == 404
    assert seeded_client.get("/scans/99999/evidence").status_code == 404


def test_upload_security_rejects_bad_files(seeded_client: TestClient):
    # Spoofed text file with .png extension
    fake_png = seeded_client.post(
        "/scan/image",
        files={"file": ("fake.png", b"not really an image", "image/png")},
    )
    assert fake_png.status_code == 400

    # Real image but disallowed format (GIF)
    gif_buf = BytesIO()
    Image.new("RGB", (64, 64), "red").save(gif_buf, format="GIF")
    bad_fmt = seeded_client.post(
        "/scan/image",
        files={"file": ("anim.gif", gif_buf.getvalue(), "image/gif")},
    )
    assert bad_fmt.status_code == 400

    # Oversized (> 5 MB)
    oversized = b"\x89PNG\r\n\x1a\n" + b"0" * (5 * 1024 * 1024)
    too_big = seeded_client.post(
        "/scan/image",
        files={"file": ("huge.png", oversized, "image/png")},
    )
    assert too_big.status_code == 400
    assert "large" in too_big.json()["detail"].lower()

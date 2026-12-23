"""FastAPI server for offline bank login impersonation detection."""

import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path
import re
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .capture import (
    CaptureError,
    UnsafeURLError,
    capture_url_screenshot,
    is_demo_localhost_enabled,
)
from .core import (
    CONFIG_FILE,
    DOMAINS_FILE,
    REFS_DIR,
    analyze_screenshot,
    clear_reference_cache,
    compare_pages,
    extract_hostname,
    find_logo_path,
    list_reference_files,
    load_config,
)
from .db import (
    DEFAULT_DB_PATH,
    DEFAULT_EVIDENCE_DIR,
    get_scan,
    init_db,
    list_reference_meta,
    list_scans,
    save_scan,
    update_scan_evidence_path,
    upsert_reference_meta,
)
from .lookup import lookup_official_bank_candidates
from .security import UploadValidationError, validate_bank_slug, validate_image_upload


class URLScanRequest(BaseModel):
    url: str = Field(..., min_length=1, max_length=2048)


def _parse_domains(raw_domains: str) -> list[str]:
    """Parse comma-separated or JSON array domain input into clean hostnames."""
    text = (raw_domains or "").strip()
    if not text:
        return []
    items: list[str]
    if text.startswith("["):
        try:
            parsed = json.loads(text)
            items = [str(x) for x in parsed] if isinstance(parsed, list) else []
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=400,
                detail="Domains must be comma-separated or a JSON list.",
            ) from exc
    else:
        items = text.split(",")

    cleaned: list[str] = []
    for item in items:
        host = extract_hostname(item)
        if host and host not in cleaned:
            cleaned.append(host)
    return cleaned


def _load_domains_map(domains_file: Path) -> dict[str, list[str]]:
    if not domains_file.exists():
        return {}
    return json.loads(domains_file.read_text(encoding="utf-8"))


def _save_domains_map(domains_file: Path, data: dict[str, list[str]]) -> None:
    domains_file.parent.mkdir(parents=True, exist_ok=True)
    domains_file.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _public_scan(record: dict[str, Any]) -> dict[str, Any]:
    """Strip internal filesystem path before returning scan JSON."""
    out = dict(record)
    out.pop("evidence_path", None)
    return out


def _auto_slug(raw_name: str, fallback_url: str) -> str:
    candidate = (raw_name or "").strip().lower()
    if not candidate and fallback_url:
        candidate = extract_hostname(fallback_url).replace(".", "-")
    candidate = re.sub(r"[^a-z0-9_-]+", "-", candidate).strip("-_")
    candidate = candidate[:45] if candidate else "official-bank"
    return validate_bank_slug(candidate)


def create_app(
    refs_dir: Path = REFS_DIR,
    domains_file: Path = DOMAINS_FILE,
    db_path: Path = DEFAULT_DB_PATH,
    evidence_dir: Path = DEFAULT_EVIDENCE_DIR,
    config_file: Path = CONFIG_FILE,
    allow_demo_localhost: bool | None = None,
) -> FastAPI:
    """Create a FastAPI app configured with the given storage paths."""

    def _demo_localhost_flag(cfg: dict[str, Any]) -> bool:
        if allow_demo_localhost is not None:
            return allow_demo_localhost
        default_flag = bool(cfg.get("capture", {}).get("allow_demo_localhost", False))
        return is_demo_localhost_enabled(config_default=default_flag)

    def _persist_analysis(
        analysis: dict[str, Any],
        url: str,
        source_type: str,
    ) -> dict[str, Any]:
        evidence_img = analysis.pop("evidence_image", None)
        record = save_scan(
            analysis,
            source_type=source_type,
            input_url=url,
            evidence_path=None,
            db_path=db_path,
        )
        if evidence_img is not None:
            evidence_dir.mkdir(parents=True, exist_ok=True)
            evidence_file = evidence_dir / f"scan_{record['id']}.png"
            evidence_img.save(evidence_file, format="PNG")
            update_scan_evidence_path(record["id"], str(evidence_file), db_path=db_path)
            record = get_scan(record["id"], db_path=db_path)  # type: ignore[assignment]
        return _public_scan(record)

    def _run_and_persist(
        image,
        url: str,
        source_type: str,
        cfg: dict[str, Any],
    ) -> dict[str, Any]:
        analysis = analyze_screenshot(
            image,
            url=url,
            refs=refs_dir,
            domains_file=domains_file,
            config=cfg,
            include_evidence=True,
            logos_dir=refs_dir / "logos",
        )
        return _persist_analysis(analysis, url=url, source_type=source_type)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        refs_dir.mkdir(parents=True, exist_ok=True)
        (refs_dir / "logos").mkdir(parents=True, exist_ok=True)
        evidence_dir.mkdir(parents=True, exist_ok=True)
        init_db(db_path)
        yield

    app = FastAPI(
        title="Bank Login Impersonation Detector",
        version="0.6.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:8501",
            "http://localhost:8501",
            "http://127.0.0.1:5173",
            "http://localhost:5173",
        ],
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health() -> dict[str, Any]:
        cfg = load_config(config_file)
        return {
            "status": "ok",
            "offline": True,
            "references_count": len(list_reference_files(refs_dir)),
            "demo_localhost_enabled": _demo_localhost_flag(cfg),
        }

    @app.get("/lookup/bank")
    def lookup_bank(
        name: str = Query(..., min_length=2, max_length=120),
        online: bool = Query(True),
    ) -> dict[str, Any]:
        """Find candidate official websites for a bank name (local first, then Wikidata P856)."""
        try:
            return lookup_official_bank_candidates(
                bank_name=name,
                refs_dir=refs_dir,
                domains_file=domains_file,
                db_path=db_path,
                allow_online=online,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/scan/image")
    async def scan_image(
        file: UploadFile = File(...),
        url: str = Form(""),
    ) -> dict[str, Any]:
        cfg = load_config(config_file)
        max_bytes = int(cfg.get("max_upload_bytes", 5 * 1024 * 1024))
        raw_bytes = await file.read(max_bytes + 1)
        try:
            image, _img_format = validate_image_upload(
                raw_bytes,
                max_bytes=max_bytes,
                content_type=file.content_type,
            )
        except UploadValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        cleaned_url = (url or "").strip()
        try:
            return _run_and_persist(image, cleaned_url, "image", cfg)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/scan/url")
    def scan_url(payload: URLScanRequest) -> dict[str, Any]:
        cfg = load_config(config_file)
        cap_cfg = cfg.get("capture", {})
        demo_ok = _demo_localhost_flag(cfg)
        try:
            shot, final_url = capture_url_screenshot(
                payload.url,
                timeout_ms=int(cap_cfg.get("timeout_ms", 20000)),
                viewport_width=int(cap_cfg.get("viewport_width", 1280)),
                viewport_height=int(cap_cfg.get("viewport_height", 800)),
                allow_demo_localhost=demo_ok,
            )
        except UnsafeURLError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except CaptureError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        try:
            return _run_and_persist(shot, final_url, "url", cfg)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/scan/compare")
    async def scan_compare(
        official_url: str = Form(""),
        official_file: UploadFile | None = File(None),
        suspect_url: str = Form(""),
        suspect_file: UploadFile | None = File(None),
        bank_name: str = Form(""),
        save_reference: bool = Form(False),
    ) -> dict[str, Any]:
        """Directly compare an uploaded/captured page against an original official bank page."""
        cfg = load_config(config_file)
        cap_cfg = cfg.get("capture", {})
        max_bytes = int(cfg.get("max_upload_bytes", 5 * 1024 * 1024))
        demo_ok = _demo_localhost_flag(cfg)

        off_url_in = (official_url or "").strip()
        sus_url_in = (suspect_url or "").strip()
        has_off_file = official_file is not None and bool(official_file.filename)
        has_sus_file = suspect_file is not None and bool(suspect_file.filename)

        if not off_url_in and not has_off_file:
            raise HTTPException(
                status_code=400,
                detail="Provide the Official Bank URL or upload a screenshot of the original page.",
            )
        if not sus_url_in and not has_sus_file:
            raise HTTPException(
                status_code=400,
                detail="Provide the URL to check or upload a screenshot to check.",
            )

        # Load / capture the original official page
        resolved_official_url = off_url_in
        try:
            if has_off_file and official_file is not None:
                raw_off = await official_file.read(max_bytes + 1)
                official_img, _ = validate_image_upload(
                    raw_off, max_bytes=max_bytes, content_type=official_file.content_type
                )
            else:
                official_img, resolved_official_url = await asyncio.to_thread(
                    capture_url_screenshot,
                    off_url_in,
                    timeout_ms=int(cap_cfg.get("timeout_ms", 20000)),
                    viewport_width=int(cap_cfg.get("viewport_width", 1280)),
                    viewport_height=int(cap_cfg.get("viewport_height", 800)),
                    allow_demo_localhost=demo_ok,
                )
        except UploadValidationError as exc:
            raise HTTPException(status_code=400, detail=f"Original page image invalid: {exc}") from exc
        except UnsafeURLError as exc:
            raise HTTPException(status_code=400, detail=f"Official URL blocked: {exc}") from exc
        except CaptureError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Could not capture Official URL: {exc} You can upload a screenshot of the original page instead.",
            ) from exc

        # Load / capture the suspect (user) page
        resolved_suspect_url = sus_url_in
        try:
            if has_sus_file and suspect_file is not None:
                raw_sus = await suspect_file.read(max_bytes + 1)
                suspect_img, _ = validate_image_upload(
                    raw_sus, max_bytes=max_bytes, content_type=suspect_file.content_type
                )
            else:
                suspect_img, resolved_suspect_url = await asyncio.to_thread(
                    capture_url_screenshot,
                    sus_url_in,
                    timeout_ms=int(cap_cfg.get("timeout_ms", 20000)),
                    viewport_width=int(cap_cfg.get("viewport_width", 1280)),
                    viewport_height=int(cap_cfg.get("viewport_height", 800)),
                    allow_demo_localhost=demo_ok,
                )
        except UploadValidationError as exc:
            raise HTTPException(status_code=400, detail=f"Checked page image invalid: {exc}") from exc
        except UnsafeURLError as exc:
            raise HTTPException(status_code=400, detail=f"Checked URL blocked: {exc}") from exc
        except CaptureError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Could not capture checked URL: {exc} You can upload its screenshot instead.",
            ) from exc

        official_host = extract_hostname(resolved_official_url)
        label = bank_name.strip() or official_host or "Original Bank Page"
        official_domains = [official_host] if official_host else []

        # Optionally check if a saved logo exists for this bank slug
        logo_path = None
        if bank_name.strip():
            try:
                slug_check = _auto_slug(bank_name, resolved_official_url)
                logo_path = find_logo_path(slug_check, refs_dir / "logos")
            except UploadValidationError:
                logo_path = None

        analysis = compare_pages(
            suspect_shot=suspect_img,
            official_shot=official_img,
            user_url=resolved_suspect_url,
            official_url=resolved_official_url,
            official_label=label,
            official_domains=official_domains,
            logo_path=logo_path,
            config=cfg,
            include_evidence=True,
        )

        saved_bank = None
        if save_reference and official_host:
            try:
                slug = _auto_slug(bank_name, resolved_official_url)
                refs_dir.mkdir(parents=True, exist_ok=True)
                ref_path = refs_dir / f"{slug}.png"
                official_img.save(ref_path, format="PNG")
                domains_map = _load_domains_map(domains_file)
                domains_map[slug] = [official_host]
                _save_domains_map(domains_file, domains_map)
                clear_reference_cache()
                upsert_reference_meta(
                    bank=slug,
                    filename=ref_path.name,
                    domains=[official_host],
                    display_name=label,
                    db_path=db_path,
                )
                saved_bank = slug
            except UploadValidationError:
                saved_bank = None

        result = _persist_analysis(analysis, url=resolved_suspect_url, source_type="compare")
        result["official_url"] = resolved_official_url
        result["suspect_url"] = resolved_suspect_url
        result["reference_saved"] = saved_bank
        return result

    @app.get("/scans")
    def get_scans(limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
        scans = [_public_scan(row) for row in list_scans(limit=limit, db_path=db_path)]
        return {"count": len(scans), "scans": scans}

    @app.get("/scans/{scan_id}")
    def get_scan_detail(scan_id: int) -> dict[str, Any]:
        record = get_scan(scan_id, db_path=db_path)
        if record is None:
            raise HTTPException(status_code=404, detail="Scan not found.")
        return _public_scan(record)

    @app.get("/scans/{scan_id}/evidence")
    def get_scan_evidence(scan_id: int) -> FileResponse:
        record = get_scan(scan_id, db_path=db_path)
        if record is None or not record.get("evidence_path"):
            raise HTTPException(status_code=404, detail="Evidence image not found.")
        evidence_path = Path(record["evidence_path"]).resolve()
        allowed_dir = evidence_dir.resolve()
        if allowed_dir not in evidence_path.parents or not evidence_path.exists():
            raise HTTPException(status_code=404, detail="Evidence image not found.")
        return FileResponse(str(evidence_path), media_type="image/png")

    @app.get("/references")
    def get_references() -> dict[str, Any]:
        domains_map = _load_domains_map(domains_file)
        meta_map = list_reference_meta(db_path=db_path)
        logos_dir = refs_dir / "logos"
        items: list[dict[str, Any]] = []

        for path in list_reference_files(refs_dir):
            bank = path.stem
            domains = domains_map.get(bank, [])
            meta = meta_map.get(bank)
            if meta is None:
                meta = upsert_reference_meta(bank, path.name, domains, db_path=db_path)
            logo_path = find_logo_path(bank, logos_dir)
            items.append(
                {
                    "bank": bank,
                    "display_name": meta["display_name"],
                    "filename": path.name,
                    "domains": domains,
                    "has_logo": logo_path is not None,
                    "updated_at": meta["updated_at"],
                }
            )
        return {"count": len(items), "references": items}

    @app.post("/references", status_code=201)
    async def add_reference(
        bank: str = Form(...),
        domains: str = Form(""),
        display_name: str = Form(""),
        file: UploadFile = File(...),
        logo: UploadFile | None = File(None),
    ) -> dict[str, Any]:
        cfg = load_config(config_file)
        max_bytes = int(cfg.get("max_upload_bytes", 5 * 1024 * 1024))
        try:
            slug = validate_bank_slug(bank)
            raw_bytes = await file.read(max_bytes + 1)
            image, _img_format = validate_image_upload(
                raw_bytes,
                max_bytes=max_bytes,
                content_type=file.content_type,
            )
            logo_img = None
            if logo is not None and logo.filename:
                logo_bytes = await logo.read(max_bytes + 1)
                logo_img, _logo_fmt = validate_image_upload(
                    logo_bytes,
                    max_bytes=max_bytes,
                    content_type=logo.content_type,
                )
        except UploadValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        parsed_domains = _parse_domains(domains)

        refs_dir.mkdir(parents=True, exist_ok=True)
        out_path = refs_dir / f"{slug}.png"
        image.save(out_path, format="PNG")

        if logo_img is not None:
            logos_dir = refs_dir / "logos"
            logos_dir.mkdir(parents=True, exist_ok=True)
            logo_img.save(logos_dir / f"{slug}.png", format="PNG")

        domains_map = _load_domains_map(domains_file)
        if parsed_domains:
            domains_map[slug] = parsed_domains
        else:
            domains_map.setdefault(slug, [])
        _save_domains_map(domains_file, domains_map)

        clear_reference_cache()
        meta = upsert_reference_meta(
            bank=slug,
            filename=out_path.name,
            domains=domains_map[slug],
            display_name=display_name or slug,
            db_path=db_path,
        )
        meta["has_logo"] = find_logo_path(slug, refs_dir / "logos") is not None
        return meta

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000, reload=False)

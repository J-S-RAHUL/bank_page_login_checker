"""SQLite storage for scan history and bank reference metadata."""

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any

from .core.config import PROJECT_ROOT

DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "cs05.db"
DEFAULT_EVIDENCE_DIR = PROJECT_ROOT / "data" / "evidence"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Create tables for scan history and bank reference metadata if missing."""
    with _connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS scans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                source_type TEXT NOT NULL,
                input_url TEXT NOT NULL,
                verdict TEXT NOT NULL,
                matched_brand TEXT,
                similarity INTEGER NOT NULL,
                signals_json TEXT NOT NULL,
                domain_check_json TEXT NOT NULL,
                reasons_json TEXT NOT NULL,
                elapsed_ms REAL NOT NULL,
                all_scores_json TEXT NOT NULL,
                evidence_path TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS references_meta (
                bank TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                filename TEXT NOT NULL,
                domains_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


def save_scan(
    result: dict[str, Any],
    source_type: str = "image",
    input_url: str = "",
    evidence_path: str | None = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Insert a scan record and return the saved row dictionary."""
    created_at = _utc_now()
    with _connect(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO scans (
                created_at, source_type, input_url, verdict, matched_brand,
                similarity, signals_json, domain_check_json, reasons_json,
                elapsed_ms, all_scores_json, evidence_path
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                created_at,
                source_type,
                input_url,
                result["verdict"],
                result["matched_brand"],
                int(result["similarity"]),
                json.dumps(result["signals"]),
                json.dumps(result["domain_check"]),
                json.dumps(result["reasons"]),
                float(result["elapsed_ms"]),
                json.dumps(result["all"]),
                evidence_path,
            ),
        )
        scan_id = int(cursor.lastrowid)
        conn.commit()
    return get_scan(scan_id, db_path=db_path)  # type: ignore[return-value]


def update_scan_evidence_path(
    scan_id: int,
    evidence_path: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    """Attach the saved evidence image path to an existing scan row."""
    with _connect(db_path) as conn:
        conn.execute(
            "UPDATE scans SET evidence_path = ? WHERE id = ?",
            (evidence_path, scan_id),
        )
        conn.commit()


def _row_to_scan_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "source_type": row["source_type"],
        "input_url": row["input_url"],
        "verdict": row["verdict"],
        "matched_brand": row["matched_brand"],
        "similarity": row["similarity"],
        "signals": json.loads(row["signals_json"]),
        "domain_check": json.loads(row["domain_check_json"]),
        "reasons": json.loads(row["reasons_json"]),
        "elapsed_ms": row["elapsed_ms"],
        "all": json.loads(row["all_scores_json"]),
        "evidence_url": f"/scans/{row['id']}/evidence" if row["evidence_path"] else None,
        "evidence_path": row["evidence_path"],
    }


def list_scans(limit: int = 50, db_path: Path = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """Return recent scans, newest first."""
    safe_limit = max(1, min(int(limit), 200))
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM scans ORDER BY id DESC LIMIT ?",
            (safe_limit,),
        ).fetchall()
    return [_row_to_scan_dict(r) for r in rows]


def get_scan(scan_id: int, db_path: Path = DEFAULT_DB_PATH) -> dict[str, Any] | None:
    """Return a single scan record by ID, or None if not found."""
    with _connect(db_path) as conn:
        row = conn.execute("SELECT * FROM scans WHERE id = ?", (scan_id,)).fetchone()
    return _row_to_scan_dict(row) if row is not None else None


def upsert_reference_meta(
    bank: str,
    filename: str,
    domains: list[str],
    display_name: str | None = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Insert or update metadata for a saved bank reference."""
    now = _utc_now()
    label = display_name.strip() if display_name and display_name.strip() else bank
    with _connect(db_path) as conn:
        existing = conn.execute(
            "SELECT created_at FROM references_meta WHERE bank = ?",
            (bank,),
        ).fetchone()
        created_at = existing["created_at"] if existing is not None else now
        conn.execute(
            """
            INSERT INTO references_meta (bank, display_name, filename, domains_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(bank) DO UPDATE SET
                display_name = excluded.display_name,
                filename = excluded.filename,
                domains_json = excluded.domains_json,
                updated_at = excluded.updated_at
            """,
            (bank, label, filename, json.dumps(domains), created_at, now),
        )
        conn.commit()
    return {
        "bank": bank,
        "display_name": label,
        "filename": filename,
        "domains": domains,
        "created_at": created_at,
        "updated_at": now,
    }


def list_reference_meta(db_path: Path = DEFAULT_DB_PATH) -> dict[str, dict[str, Any]]:
    """Return reference metadata indexed by bank slug."""
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT * FROM references_meta ORDER BY bank ASC").fetchall()
    return {
        r["bank"]: {
            "bank": r["bank"],
            "display_name": r["display_name"],
            "filename": r["filename"],
            "domains": json.loads(r["domains_json"]),
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        }
        for r in rows
    }

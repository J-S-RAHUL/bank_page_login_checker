"""Tests for official bank website candidate lookup (local + Wikidata P856)."""

from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from backend.lookup import lookup_official_bank_candidates
from backend.main import create_app


class _FakeResp:
    def __init__(self, payload: dict):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def _fake_wikidata_get(_url, params=None, **_kwargs):
    action = (params or {}).get("action")
    if action == "wbsearchentities":
        return _FakeResp(
            {
                "search": [
                    {"id": "Q1", "label": "Alpha Bank Movie"},
                    {"id": "Q2", "label": "Alpha Bank"},
                    {"id": "Q3", "label": "Alpha Credit"},
                ]
            }
        )
    if action == "wbgetentities":
        return _FakeResp(
            {
                "entities": {
                    "Q1": {
                        "id": "Q1",
                        "labels": {"en": {"value": "Alpha Bank Movie"}},
                        "descriptions": {"en": {"value": "2020 film"}},
                        "claims": {"P856": [{"mainsnak": {"datavalue": {"value": "https://film.example"}}}]},
                    },
                    "Q2": {
                        "id": "Q2",
                        "labels": {"en": {"value": "Alpha Bank"}},
                        "descriptions": {"en": {"value": "multinational public sector bank"}},
                        "claims": {
                            "P856": [
                                {"mainsnak": {"datavalue": {"value": "ftp://bad.example"}}},
                                {"mainsnak": {"datavalue": {"value": "http://alphabank.example"}}},
                                {"mainsnak": {"datavalue": {"value": "https://alphabank.example"}}},
                            ]
                        },
                    },
                    "Q3": {
                        "id": "Q3",
                        "labels": {"en": {"value": "Alpha Credit"}},
                        "descriptions": {"en": {"value": "savings bank"}},
                        "claims": {},  # no P856 website -> must be skipped
                    },
                }
            }
        )
    raise AssertionError(f"Unexpected action: {action}")


def test_lookup_prefers_local_and_ranks_bank_wikidata_first(tmp_path: Path):
    refs = tmp_path / "refs"
    refs.mkdir()
    Image.new("RGB", (64, 64), "white").save(refs / "local_alpha.png")
    domains = tmp_path / "domains.json"
    domains.write_text('{"local_alpha": ["localalpha.example"]}', encoding="utf-8")

    res = lookup_official_bank_candidates(
        "Alpha",
        refs_dir=refs,
        domains_file=domains,
        db_path=tmp_path / "cs05.db",
        allow_online=True,
        http_get=_fake_wikidata_get,
    )
    assert res["count"] == 2
    # Local saved reference comes first
    assert res["candidates"][0]["source"] == "local_verified"
    assert res["candidates"][0]["domain"] == "localalpha.example"
    # Real bank is included and prefers HTTPS over HTTP/FTP
    assert res["candidates"][1]["bank_name"] == "Alpha Bank"
    assert res["candidates"][1]["url"] == "https://alphabank.example"
    assert res["candidates"][1]["verified_locally"] is False
    # Non-bank movie entry is excluded completely
    assert all("Movie" not in c["bank_name"] for c in res["candidates"])
    assert "never auto-trusted" in res["warning"].lower()


def test_lookup_handles_network_failure_gracefully(tmp_path: Path):
    refs = tmp_path / "refs"
    refs.mkdir()
    Image.new("RGB", (64, 64), "white").save(refs / "alpha.png")
    domains = tmp_path / "domains.json"
    domains.write_text('{"alpha": ["alpha.example"]}', encoding="utf-8")

    def boom(*_args, **_kwargs):
        raise ConnectionError("offline")

    res = lookup_official_bank_candidates(
        "Alpha",
        refs_dir=refs,
        domains_file=domains,
        db_path=tmp_path / "cs05.db",
        allow_online=True,
        http_get=boom,
    )
    assert res["count"] == 1
    assert res["candidates"][0]["domain"] == "alpha.example"
    assert res["online_error"] is not None


def test_api_lookup_bank_endpoint_offline(tmp_path: Path):
    app = create_app(
        refs_dir=tmp_path / "refs",
        domains_file=tmp_path / "domains.json",
        db_path=tmp_path / "data" / "cs05.db",
        evidence_dir=tmp_path / "data" / "evidence",
        allow_demo_localhost=False,
    )
    with TestClient(app) as client:
        bad = client.get("/lookup/bank?name=a")
        assert bad.status_code == 422

        ok = client.get("/lookup/bank?name=Alpha&online=false")
        assert ok.status_code == 200
        body = ok.json()
        assert body["query"] == "Alpha"
        assert body["online_used"] is False
        assert "candidates" in body

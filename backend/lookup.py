"""Free, zero-API-key official bank website candidate lookup.

Sources checked in order:
1. Local saved references (refs/ + domains.json + SQLite) — works 100% offline.
2. Wikidata public API (wbsearchentities + P856 official website property) —
   curated open knowledge graph without paid search ads.

Safety rule:
- Lookup results are CANDIDATES for user confirmation, never silently trusted
  as Safe. This protects against SEO poisoning and typo/fake entries.
"""

from html.parser import HTMLParser
import json
from pathlib import Path
import re
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from .core.domain import extract_hostname
from .core.matching import list_reference_files
from .db import DEFAULT_DB_PATH, list_reference_meta

WIKIDATA_API = "https://www.wikidata.org/w/api.php"
DDG_HTML_URL = "https://html.duckduckgo.com/html/"
USER_AGENT = "BankLoginChecker/1.0 (https://localhost; local-hackathon-edu)"
BANK_KEYWORDS = (
    "bank",
    "banking",
    "financial institution",
    "financial services",
    "credit union",
    "building society",
    "savings",
    "cooperative bank",
    "central bank",
    "microfinance",
    "neobank",
)
# Wikidata QIDs representing actual banking institutions (P31 "instance of")
BANK_P31_QIDS = {
    "Q22687",     # bank
    "Q161726",    # commercial bank
    "Q66344",     # central bank
    "Q191848",    # cooperative bank
    "Q1545721",   # savings bank
    "Q13407834",  # public sector bank
    "Q1049195",   # investment bank
    "Q750351",    # direct / online bank
    "Q1138509",   # private bank
    "Q681674",    # credit union
    "Q201658",    # building society
    "Q6400400",   # Islamic bank
    "Q7428382",   # rural bank
    "Q7316180",   # retail bank
    "Q3695082",   # mortgage bank
}
NON_BANK_DESCRIPTION_RE = re.compile(
    r"\b("
    r"film|movie|documentary|tv series|television|novel|book|album|song|"
    r"tournament|championship|tennis|cricket|football|soccer|sports|cup|trophy|award|"
    r"act of |statute|parliament|legislation|law|amendment|treaty|"
    r"building|tower|skyscraper|headquarters|station|railway|metro|stadium|museum|park|bridge|street|road|"
    r"university|college|school|hospital|"
    r"scandal|strike|robbery|heist|lawsuit|court case|"
    r"disambiguation|wikimedia|category|template|"
    r"magazine|newspaper|journal|"
    r"food bank|blood bank|seed bank|data bank|image bank|time bank|banknote|embankment|"
    r"mobile app|software|video game|"
    r"former |defunct "
    r")\b",
    re.IGNORECASE,
)
BANK_DESC_RE = re.compile(
    r"\b("
    r"bank|banking|credit union|building society|financial institution|financial services|"
    r"savings bank|cooperative bank|central bank|commercial bank|investment bank|"
    r"retail bank|public sector bank|private sector bank|microfinance|neobank"
    r")\b",
    re.IGNORECASE,
)
NON_BANK_WEB_HOSTS = (
    "duckduckgo.com",
    "wikipedia.org",
    "wikidata.org",
    "linkedin.com",
    "facebook.com",
    "instagram.com",
    "twitter.com",
    "x.com",
    "youtube.com",
    "reddit.com",
    "play.google.com",
    "apps.apple.com",
    "bloomberg.com",
    "reuters.com",
    "forbes.com",
    "investopedia.com",
    "bankbazaar.com",
    "paisabazaar.com",
    "egazette.nic.in",
)


def _is_safe_http_url(url: str) -> bool:
    raw = (url or "").strip()
    if not raw:
        return False
    parsed = urlparse(raw)
    if (parsed.scheme or "").lower() not in {"http", "https"}:
        return False
    if not parsed.hostname:
        return False
    if (parsed.path or "").lower().endswith(".pdf"):
        return False
    return True


def _entity_p31_qids(entity: dict[str, Any]) -> set[str]:
    qids: set[str] = set()
    for claim in entity.get("claims", {}).get("P31", []):
        val = claim.get("mainsnak", {}).get("datavalue", {}).get("value", {})
        if isinstance(val, dict) and isinstance(val.get("id"), str):
            qids.add(val["id"])
    return qids


def _is_actual_bank_entity(entity: dict[str, Any], label: str, description: str, url: str) -> bool:
    """Strictly keep real banking institutions and reject tournaments, laws, films, PDFs, etc."""
    host = extract_hostname(url)
    if any(host == blocked or host.endswith(f".{blocked}") for blocked in NON_BANK_WEB_HOSTS):
        return False

    desc = (description or "").strip()
    combined = f"{label} {desc}"

    if NON_BANK_DESCRIPTION_RE.search(desc) or NON_BANK_DESCRIPTION_RE.search(label):
        return False

    # Require positive bank evidence from Wikidata P31 OR description text.
    if _entity_p31_qids(entity) & BANK_P31_QIDS:
        return True
    if desc and BANK_DESC_RE.search(desc):
        return True
    # Only accept empty-description entities if the label itself explicitly mentions a bank term.
    if not desc and re.search(r"\b(bank|credit union|building society)\b", combined, re.IGNORECASE):
        return True
    return False


def _search_local_references(
    query: str,
    refs_dir: Path,
    domains_file: Path,
    db_path: Path,
) -> list[dict[str, Any]]:
    q = query.strip().lower()
    if not q:
        return []

    domains_map: dict[str, list[str]] = {}
    if domains_file.exists():
        try:
            domains_map = json.loads(domains_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            domains_map = {}

    meta_map: dict[str, dict[str, Any]] = {}
    if db_path.exists():
        try:
            meta_map = list_reference_meta(db_path=db_path)
        except Exception:
            meta_map = {}

    matches: list[dict[str, Any]] = []
    for path in list_reference_files(refs_dir):
        bank_slug = path.stem
        meta = meta_map.get(bank_slug, {})
        display_name = str(meta.get("display_name") or bank_slug)
        domains = domains_map.get(bank_slug, [])
        haystack = f"{bank_slug} {display_name} {' '.join(domains)}".lower()
        if q not in haystack and not all(tok in haystack for tok in q.split()):
            continue

        # Skip placeholder entries like "put-sbi-domain-here"
        valid_domains = [
            d for d in domains
            if d and not d.lower().startswith("put-") and "." in d
        ]
        if not valid_domains:
            continue

        primary_domain = valid_domains[0]
        matches.append(
            {
                "bank_name": display_name,
                "bank_slug": bank_slug,
                "url": f"https://{primary_domain}",
                "domain": primary_domain,
                "all_domains": valid_domains,
                "description": "Saved locally in your references (offline verified).",
                "source": "local_verified",
                "verified_locally": True,
                "entity_id": None,
                "trust_note": "Saved locally by you — works 100% offline.",
            }
        )
    return matches


def _extract_p856_urls(entity: dict[str, Any]) -> list[str]:
    claims = entity.get("claims", {})
    raw_claims = claims.get("P856", [])
    urls: list[str] = []
    for claim in raw_claims:
        mainsnak = claim.get("mainsnak", {})
        datavalue = mainsnak.get("datavalue", {})
        val = datavalue.get("value")
        if isinstance(val, str) and _is_safe_http_url(val):
            cleaned = val.strip()
            if cleaned not in urls:
                urls.append(cleaned)
    # Prefer HTTPS URLs first
    urls.sort(key=lambda u: 0 if u.lower().startswith("https://") else 1)
    return urls


def _bank_relevance_score(label: str, description: str, query: str) -> int:
    text = f"{label} {description}".lower()
    q = query.strip().lower()
    score = 0
    if q == label.lower():
        score += 6
    elif q in label.lower():
        score += 3
    for kw in BANK_KEYWORDS:
        if kw in description.lower():
            score += 4
            break
        if kw in label.lower():
            score += 2
            break
    if "former " in description.lower() or "defunct" in description.lower():
        score -= 3
    if "wikimedia" in description.lower() or "disambiguation" in description.lower():
        score -= 5
    return score


def _search_wikidata(
    query: str,
    timeout: float = 12.0,
    limit: int = 12,
    http_get: Callable[..., Any] | None = None,
) -> list[dict[str, Any]]:
    getter = http_get or httpx.get
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}

    search_resp = getter(
        WIKIDATA_API,
        params={
            "action": "wbsearchentities",
            "search": query,
            "language": "en",
            "format": "json",
            "limit": limit,
        },
        headers=headers,
        timeout=timeout,
    )
    search_resp.raise_for_status()
    hits = search_resp.json().get("search", [])
    qids = [h.get("id") for h in hits if h.get("id")]
    if not qids:
        return []

    entity_resp = getter(
        WIKIDATA_API,
        params={
            "action": "wbgetentities",
            "ids": "|".join(qids),
            "props": "labels|descriptions|claims",
            "languages": "en",
            "format": "json",
        },
        headers=headers,
        timeout=timeout,
    )
    entity_resp.raise_for_status()
    entities = entity_resp.json().get("entities", {})

    scored: list[tuple[int, dict[str, Any]]] = []
    for qid in qids:
        ent = entities.get(qid)
        if not ent:
            continue
        urls = _extract_p856_urls(ent)
        if not urls:
            continue
        label = ent.get("labels", {}).get("en", {}).get("value") or qid
        description = ent.get("descriptions", {}).get("en", {}).get("value") or ""
        primary_url = urls[0]
        if not _is_actual_bank_entity(ent, label, description, primary_url):
            continue
        domain = extract_hostname(primary_url)
        if not domain:
            continue
        score = _bank_relevance_score(label, description, query)
        scored.append(
            (
                score,
                {
                    "bank_name": label,
                    "bank_slug": "",
                    "url": primary_url,
                    "domain": domain,
                    "all_domains": [extract_hostname(u) for u in urls if extract_hostname(u)],
                    "description": description or "Wikidata entry",
                    "source": "wikidata_p856",
                    "verified_locally": False,
                    "entity_id": qid,
                    "trust_note": (
                        "Suggested from Wikidata (official website property P856). "
                        "Confirm this matches your real bank before trusting."
                    ),
                },
            )
        )

    scored.sort(key=lambda item: item[0], reverse=True)
    return [item[1] for item in scored]


def _extract_ddg_url(href: str) -> str:
    raw = (href or "").strip()
    if not raw:
        return ""
    if "uddg=" in raw:
        parsed = urlparse(raw)
        vals = parse_qs(parsed.query).get("uddg", [])
        if vals:
            return unquote(vals[0])
    return raw


class _DDGResultParser(HTMLParser):
    """Minimal stdlib parser for DuckDuckGo HTML search result links."""

    def __init__(self) -> None:
        super().__init__()
        self.results: list[tuple[str, str]] = []
        self._in_link = False
        self._current_href = ""
        self._current_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        attr_map = dict(attrs)
        cls = attr_map.get("class") or ""
        if "result__a" in cls:
            self._in_link = True
            self._current_href = attr_map.get("href") or ""
            self._current_text = []

    def handle_data(self, data: str) -> None:
        if self._in_link:
            self._current_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._in_link:
            title = "".join(self._current_text).strip()
            url = _extract_ddg_url(self._current_href)
            if url and title:
                self.results.append((title, url))
            self._in_link = False


def _search_web_fallback(
    query: str,
    timeout: float = 12.0,
    limit: int = 5,
    http_post: Callable[..., Any] | None = None,
) -> list[dict[str, Any]]:
    poster = http_post or httpx.post
    resp = poster(
        DDG_HTML_URL,
        data={"q": f"{query} official bank website"},
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=timeout,
    )
    resp.raise_for_status()
    parser = _DDGResultParser()
    parser.feed(resp.text)

    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for title, url in parser.results:
        if not _is_safe_http_url(url):
            continue
        domain = extract_hostname(url)
        if not domain or domain in seen:
            continue
        if any(domain == blocked or domain.endswith(f".{blocked}") for blocked in NON_BANK_WEB_HOSTS):
            continue
        if not re.search(r"\b(bank|banking|credit union|building society|netbanking|sbi|hdfc|icici|axis|kotak|citi|hsbc)\b", f"{title} {domain}", re.IGNORECASE):
            continue
        seen.add(domain)
        out.append(
            {
                "bank_name": title[:80],
                "bank_slug": "",
                "url": url,
                "domain": domain,
                "all_domains": [domain],
                "description": "Web search result (DuckDuckGo fallback).",
                "source": "web_search",
                "verified_locally": False,
                "entity_id": None,
                "trust_note": (
                    "From web search — double-check carefully against your bank card or bookmark "
                    "because search results can contain lookalikes."
                ),
            }
        )
        if len(out) >= limit:
            break
    return out


def lookup_official_bank_candidates(
    bank_name: str,
    refs_dir: Path,
    domains_file: Path,
    db_path: Path = DEFAULT_DB_PATH,
    allow_online: bool = True,
    timeout: float = 12.0,
    http_get: Callable[..., Any] | None = None,
    http_post: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Search local references first, then Wikidata P856, then DuckDuckGo fallback."""
    query = (bank_name or "").strip()
    if len(query) < 2:
        raise ValueError("Please enter at least 2 characters of the bank name.")

    local_hits = _search_local_references(query, refs_dir, domains_file, db_path)
    seen_domains = {c["domain"] for c in local_hits}

    online_hits: list[dict[str, Any]] = []
    online_errors: list[str] = []
    if allow_online:
        try:
            raw_online = _search_wikidata(query, timeout=timeout, http_get=http_get)
            for item in raw_online:
                if item["domain"] not in seen_domains:
                    online_hits.append(item)
                    seen_domains.add(item["domain"])
        except Exception as exc:
            online_errors.append(f"Wikidata lookup unavailable ({exc}).")

        # Fallback to DuckDuckGo web search only when Wikidata didn't return candidates (and caller isn't mocking only http_get)
        if not online_hits and http_get is None:
            try:
                raw_web = _search_web_fallback(query, timeout=timeout, http_post=http_post)
                for item in raw_web:
                    if item["domain"] not in seen_domains:
                        online_hits.append(item)
                        seen_domains.add(item["domain"])
            except Exception as exc:
                online_errors.append(f"Web search fallback unavailable ({exc}).")

    online_error = " ".join(online_errors) if (not online_hits and online_errors) else None

    return {
        "query": query,
        "count": len(local_hits) + len(online_hits),
        "candidates": local_hits + online_hits,
        "online_used": allow_online,
        "online_error": online_error,
        "warning": (
            "Search suggestions are NEVER auto-trusted as Safe. "
            "Always confirm the domain matches your real bank (bookmark, app, or card)."
        ),
    }

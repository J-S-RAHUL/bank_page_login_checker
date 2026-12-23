"""Official domain verification and URL impersonation analysis.

Checks:
- Exact hostname or true subdomain match
- Subdomain spoofing (bank.example.evil.test)
- Path/query brand hiding (evil.test/bank.example)
- Embedded @ userinfo tricks (bank.example@evil.test)
- IP-address hostnames
- Punycode (xn--) and non-ASCII Unicode homographs
- Typosquatting via Levenshtein distance and common lookalike substitutions
- HTTPS -> HTTP downgrade relative to the official URL
"""

import ipaddress
import re
from typing import Any
from urllib.parse import urlparse


_LEET_MAP = str.maketrans(
    {
        "0": "o",
        "1": "l",
        "3": "e",
        "4": "a",
        "5": "s",
        "7": "t",
        "@": "a",
        "$": "s",
    }
)


def extract_scheme(url: str) -> str:
    raw = (url or "").strip()
    if not raw or "://" not in raw:
        return ""
    return (urlparse(raw).scheme or "").lower()


def extract_hostname(url: str) -> str:
    """Return a normalized lowercase hostname from a URL or bare domain."""
    raw = (url or "").strip()
    if not raw:
        return ""
    candidate = raw if "://" in raw else f"https://{raw}"
    host = urlparse(candidate).hostname or ""
    return host.rstrip(".").lower()


def _normalize_domain(domain: str) -> str:
    return (domain or "").strip().rstrip(".").lower()


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def _skeleton(text: str) -> str:
    """Fold common visual lookalikes (0->o, 1->l, rn->m, vv->w) for comparison."""
    s = text.lower().translate(_LEET_MAP)
    s = s.replace("rn", "m").replace("vv", "w").replace("cl", "d")
    return s


def _domain_core(host: str) -> str:
    """Return a simplified registrable-style label for typosquat comparison."""
    parts = [p for p in host.split(".") if p and p != "www"]
    if not parts:
        return ""
    if len(parts) >= 2:
        # Take second-level label unless using common multi-part ccTLD like .co.in / .com.au
        if len(parts) >= 3 and parts[-2] in {"co", "org", "net", "gov", "ac", "com"} and len(parts[-1]) == 2:
            return parts[-3]
        return parts[-2]
    return parts[0]


def _has_userinfo(raw_url: str) -> bool:
    if not raw_url:
        return False
    candidate = raw_url if "://" in raw_url else f"https://{raw_url}"
    parsed = urlparse(candidate)
    return bool(parsed.username or parsed.password)


def check_domain(url: str, official_domains: list[str]) -> dict[str, Any]:
    """Check whether url matches an exact official domain or true subdomain."""
    raw = (url or "").strip()
    host = extract_hostname(raw)
    if not raw:
        return {
            "url_provided": False,
            "hostname": "",
            "scheme": "",
            "is_official": False,
            "matched_domain": None,
            "risk_flags": [],
        }

    for entry in official_domains:
        domain = _normalize_domain(entry)
        if not domain:
            continue
        if host == domain or host.endswith(f".{domain}"):
            return {
                "url_provided": True,
                "hostname": host,
                "scheme": extract_scheme(raw),
                "is_official": True,
                "matched_domain": domain,
                "risk_flags": [],
            }

    return {
        "url_provided": True,
        "hostname": host,
        "scheme": extract_scheme(raw),
        "is_official": False,
        "matched_domain": None,
        "risk_flags": [],
    }


def analyze_url_against_official(
    user_url: str,
    official_domains: list[str],
    official_url: str = "",
) -> dict[str, Any]:
    """Compare a user/suspect URL directly against official bank domain(s) and URL.

    Detects exact/subdomain match, HTTPS downgrade, subdomain spoofing,
    path/query hiding, @ userinfo tricks, IP literals, punycode/Unicode
    homographs, and typosquatting.
    """
    raw_user = (user_url or "").strip()
    raw_official = (official_url or "").strip()
    official_scheme = extract_scheme(raw_official)
    official_host = extract_hostname(raw_official)

    targets = [_normalize_domain(d) for d in official_domains if _normalize_domain(d)]
    if official_host and official_host not in targets:
        targets.insert(0, official_host)

    # Also allow matching the parent domain when the user pasted e.g. https://login.bank.example
    expanded_targets: list[str] = []
    for t in targets:
        if t not in expanded_targets:
            expanded_targets.append(t)
        parts = t.split(".")
        if len(parts) >= 3:
            # Handle .co.in style domains carefully (keep 3 labels if ccTLD)
            keep = 3 if (parts[-2] in {"co", "org", "net", "gov", "ac", "com"} and len(parts[-1]) == 2) else 2
            if len(parts) > keep:
                parent = ".".join(parts[-keep:])
                if parent not in expanded_targets:
                    expanded_targets.append(parent)

    base = check_domain(raw_user, expanded_targets)
    base["official_hostname"] = official_host or (expanded_targets[0] if expanded_targets else "")
    base["official_scheme"] = official_scheme
    base["https_downgrade"] = False
    base["levenshtein_distance"] = None

    if not raw_user:
        return base

    host = base["hostname"]
    scheme = base["scheme"]
    flags: list[dict[str, str]] = []

    if _has_userinfo(raw_user):
        flags.append(
            {
                "code": "userinfo_trick",
                "message": "URL uses '@' to hide the real website host.",
            }
        )

    if base["is_official"]:
        if official_scheme == "https" and scheme == "http":
            base["https_downgrade"] = True
            flags.append(
                {
                    "code": "http_downgrade",
                    "message": f"Official page uses HTTPS, but this URL downgraded to insecure HTTP ({host}).",
                }
            )
        base["risk_flags"] = flags
        return base

    if not host:
        flags.append({"code": "invalid_url", "message": "The URL could not be parsed into a valid hostname."})
        base["risk_flags"] = flags
        return base

    if _is_ip_literal(host):
        flags.append(
            {
                "code": "ip_address_host",
                "message": f"URL uses a raw IP address ({host}) instead of a bank domain name.",
            }
        )

    if "xn--" in host or any(ord(ch) > 127 for ch in host):
        flags.append(
            {
                "code": "punycode_homograph",
                "message": f"Hostname '{host}' contains punycode or non-ASCII characters (possible lookalike letters).",
            }
        )

    candidate_full = raw_user if "://" in raw_user else f"https://{raw_user}"
    parsed_user = urlparse(candidate_full)
    path_and_query = f"{parsed_user.path} {parsed_user.query}".lower()

    best_dist: int | None = None
    user_core = _domain_core(host)
    user_skel = _skeleton(user_core)

    for target in expanded_targets:
        if not target:
            continue
        target_core = _domain_core(target)
        target_skel = _skeleton(target_core)

        # Subdomain/embedded domain trick: bank.example.evil.test or my-bank.example.evil.test
        if target in host:
            if not any(f["code"] == "subdomain_spoof" for f in flags):
                flags.append(
                    {
                        "code": "subdomain_spoof",
                        "message": f"Hostname '{host}' embeds '{target}' inside a different website domain.",
                    }
                )
        elif target_core and len(target_core) >= 4 and re.search(rf"(^|[^a-z0-9]){re.escape(target_core)}([^a-z0-9]|$)", host):
            if not any(f["code"] == "brand_in_wrong_domain" for f in flags):
                flags.append(
                    {
                        "code": "brand_in_wrong_domain",
                        "message": f"Hostname '{host}' mentions '{target_core}' but does not belong to '{target}'.",
                    }
                )

        # Path/query trick: evil.test/bank.example/login
        if target in path_and_query:
            if not any(f["code"] == "path_spoof" for f in flags):
                flags.append(
                    {
                        "code": "path_spoof",
                        "message": f"'{target}' appears in the URL path/query instead of the actual hostname '{host}'.",
                    }
                )

        # Typosquatting / lookalike substitution check on hostname and core label
        if user_core and target_core and len(target_core) >= 4:
            dist_raw = _levenshtein(user_core, target_core)
            dist_skel = _levenshtein(user_skel, target_skel)
            dist = min(dist_raw, dist_skel)
            if best_dist is None or dist < best_dist:
                best_dist = dist
            if (dist == 0 and user_core != target_core) or (0 < dist <= 2 and len(target_core) >= 5) or (dist == 1 and len(target_core) == 4):
                if not any(f["code"] == "typosquat" for f in flags):
                    flags.append(
                        {
                            "code": "typosquat",
                            "message": f"Hostname '{host}' closely resembles '{target}' (lookalike/typo spelling detected).",
                        }
                    )

    base["levenshtein_distance"] = best_dist
    if not flags:
        flags.append(
            {
                "code": "different_domain",
                "message": f"Hostname '{host}' does not match official domain '{base['official_hostname']}'.",
            }
        )
    base["risk_flags"] = flags
    return base


def official(url: str, domains: list[str]) -> bool:
    """Backward-compatible boolean helper matching the original detector.official."""
    return check_domain(url, domains)["is_official"]

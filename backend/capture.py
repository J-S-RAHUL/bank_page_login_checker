"""Safe Playwright URL screenshot capture with SSRF protection.

Security guarantees:
- Allows only http and https URLs.
- Resolves hostnames and blocks private, loopback, link-local, multicast,
  reserved, unspecified, and IPv4-mapped IPv6 internal addresses.
- Allows localhost/127.0.0.1/::1 ONLY when allow_demo_localhost=True
  (explicit demo mode, off by default).
- Re-validates every redirect and sub-request via Playwright routing.
- Uses a fresh browser context, strict timeout, and downloads disabled.
- Never types, fills, or submits any form, password, or OTP data.
"""

from io import BytesIO
import ipaddress
import os
import socket
from typing import Callable
from urllib.parse import urljoin, urlparse

from PIL import Image

DEMO_HOSTS = {"localhost", "127.0.0.1", "::1"}
BLOCKED_SUFFIXES = (".local", ".internal", ".localhost")


class UnsafeURLError(ValueError):
    """Raised when a URL fails scheme, DNS, or private-network safety checks."""


class CaptureError(RuntimeError):
    """Raised when Playwright fails to safely capture a page screenshot."""


def is_demo_localhost_enabled(config_default: bool = False) -> bool:
    """Check explicit environment override for localhost demo capture."""
    env = os.environ.get("CS05_ALLOW_DEMO_LOCALHOST")
    if env is None:
        return bool(config_default)
    return env.strip().lower() in {"1", "true", "yes", "on"}


def _is_blocked_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def _is_loopback_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    return ip_obj.is_loopback


def validate_capture_url(
    url: str,
    allow_demo_localhost: bool = False,
    resolver: Callable[..., list] = socket.getaddrinfo,
) -> str:
    """Validate URL scheme, hostname, and resolved IP addresses before fetching."""
    raw = (url or "").strip()
    if not raw:
        raise UnsafeURLError("Please provide an http:// or https:// URL.")

    parsed = urlparse(raw)
    scheme = (parsed.scheme or "").lower()
    if scheme not in {"http", "https"}:
        raise UnsafeURLError("Only http:// and https:// URLs are allowed.")
    if parsed.username or parsed.password:
        raise UnsafeURLError("URLs with embedded usernames or passwords are not allowed.")

    host = (parsed.hostname or "").rstrip(".").lower()
    if not host:
        raise UnsafeURLError("URL must include a valid hostname.")

    is_demo_host = allow_demo_localhost and host in DEMO_HOSTS
    if not is_demo_host and host.endswith(BLOCKED_SUFFIXES):
        raise UnsafeURLError(f"Internal hostname '{host}' is blocked.")

    # Direct IP literal check
    try:
        ip_obj = ipaddress.ip_address(host)
        if is_demo_host and _is_loopback_ip(ip_obj):
            return raw
        if _is_blocked_ip(ip_obj):
            raise UnsafeURLError(f"Private or internal IP address '{host}' is blocked.")
        return raw
    except ValueError as exc:
        if isinstance(exc, UnsafeURLError):
            raise

    # DNS resolution check
    port = parsed.port or (443 if scheme == "https" else 80)
    try:
        infos = resolver(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise UnsafeURLError(f"Could not resolve hostname '{host}'.") from exc

    if not infos:
        raise UnsafeURLError(f"Hostname '{host}' did not resolve to any address.")

    for info in infos:
        ip_str = info[4][0]
        try:
            resolved_ip = ipaddress.ip_address(ip_str)
        except ValueError as exc:
            raise UnsafeURLError(f"Invalid resolved address '{ip_str}'.") from exc

        if is_demo_host and _is_loopback_ip(resolved_ip):
            continue
        if _is_blocked_ip(resolved_ip):
            raise UnsafeURLError(
                f"Hostname '{host}' resolves to blocked internal address '{ip_str}'."
            )

    return raw


def capture_url_screenshot(
    url: str,
    timeout_ms: int = 10000,
    viewport_width: int = 1280,
    viewport_height: int = 800,
    allow_demo_localhost: bool = False,
) -> tuple[Image.Image, str]:
    """Capture a safe headless Chromium screenshot and return (PIL.Image, final_url)."""
    safe_url = validate_capture_url(url, allow_demo_localhost=allow_demo_localhost)

    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise CaptureError("Playwright is not installed. Run pip install playwright and playwright install chromium.") from exc

    blocked_main_error: list[str] = []
    redirect_hops = {"count": 0}
    max_redirects = 5

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": int(viewport_width), "height": int(viewport_height)},
                accept_downloads=False,
                ignore_https_errors=False,
            )
            page = context.new_page()
            page.set_default_timeout(int(timeout_ms))

            def handle_route(route):
                req = route.request
                req_url = req.url
                if req_url == "about:blank":
                    route.continue_()
                    return
                try:
                    validate_capture_url(req_url, allow_demo_localhost=allow_demo_localhost)
                except UnsafeURLError as exc:
                    if req.is_navigation_request():
                        blocked_main_error.append(str(exc))
                    route.abort("blockedbyclient")
                    return

                # Inspect server-side HTTP redirects before Chromium ever connects to them.
                if req.is_navigation_request():
                    try:
                        resp = route.fetch(max_redirects=0, timeout=int(timeout_ms))
                    except Exception:
                        route.abort("failed")
                        return
                    if resp.status in {301, 302, 303, 307, 308}:
                        location = resp.headers.get("location")
                        if location:
                            redirect_hops["count"] += 1
                            if redirect_hops["count"] > max_redirects:
                                blocked_main_error.append("Too many redirects while loading page.")
                                route.abort("blockedbyclient")
                                return
                            target = urljoin(req_url, location)
                            try:
                                validate_capture_url(target, allow_demo_localhost=allow_demo_localhost)
                            except UnsafeURLError as exc:
                                blocked_main_error.append(f"Blocked redirect: {exc}")
                                route.abort("blockedbyclient")
                                return
                    route.fulfill(response=resp)
                    return

                route.continue_()

            def cancel_download(download):
                try:
                    download.cancel()
                except Exception:
                    pass

            page.route("**/*", handle_route)
            page.on("download", cancel_download)

            try:
                page.goto(safe_url, wait_until="domcontentloaded", timeout=int(timeout_ms))
                page.wait_for_timeout(1500)
            except PlaywrightTimeout as exc:
                raise CaptureError(
                    f"Page capture timed out after {timeout_ms} ms. "
                    "The site may be slow, unreachable, or blocking automated browsers."
                ) from exc
            except PlaywrightError as exc:
                if blocked_main_error:
                    raise UnsafeURLError(blocked_main_error[0]) from exc
                raise CaptureError(f"Failed to load URL: {exc}") from exc
            finally:
                pass

            if blocked_main_error:
                raise UnsafeURLError(blocked_main_error[0])

            final_url = validate_capture_url(
                page.url,
                allow_demo_localhost=allow_demo_localhost,
            )
            png_bytes = page.screenshot(type="png", full_page=False, timeout=int(timeout_ms))
            context.close()
            browser.close()
    except UnsafeURLError:
        raise
    except CaptureError:
        raise
    except Exception as exc:
        raise CaptureError(f"Browser capture failed: {exc}") from exc

    with Image.open(BytesIO(png_bytes)) as img:
        return img.convert("RGB"), final_url

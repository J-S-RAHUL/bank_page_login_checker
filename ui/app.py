"""Streamlit UI for Bank Login Impersonation Detector.

Calls the local FastAPI backend on http://127.0.0.1:8000.
Never asks for, stores, or submits any password, OTP, or account data.
"""

import os
from typing import Any

import httpx
import streamlit as st

API_URL = os.environ.get("CS05_API_URL", "http://127.0.0.1:8000").rstrip("/")

st.set_page_config(
    page_title="Bank Login Checker",
    page_icon="🛡️",
    layout="wide",
)

st.title("🛡️ Bank Login Page Checker")
st.caption(
    "Compare any suspicious URL or screenshot directly against the original official bank page. "
    "Never enter real passwords or OTPs anywhere in this app."
)


def api_get(path: str, timeout: float = 15.0, params: dict[str, Any] | None = None) -> httpx.Response:
    return httpx.get(f"{API_URL}{path}", params=params, timeout=timeout)


def render_verdict_banner(result: dict[str, Any]) -> None:
    verdict = result["verdict"]
    primary_reason = result["reasons"][0] if result.get("reasons") else ""
    if verdict == "Safe":
        st.success(f"**Safe** — {primary_reason}")
    elif verdict == "Suspicious":
        st.error(f"**Suspicious** — {primary_reason}")
    elif verdict == "Check the address":
        st.warning(f"**Check the address** — {primary_reason}")
    else:
        # Unknown MUST NEVER look safe
        st.warning(f"**Unknown (NOT verified as safe)** — {primary_reason}")


def render_scan_result(result: dict[str, Any]) -> None:
    render_verdict_banner(result)

    if result.get("reference_saved"):
        st.info(f"Saved the original page locally as reference `{result['reference_saved']}` for faster offline scans.")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Verdict", result["verdict"])
    c2.metric("Matched Brand", result["matched_brand"] or "None")
    c3.metric("Similarity", f"{result['similarity']}%")
    c4.metric("Time Taken", f"{result['elapsed_ms']} ms")

    st.subheader("Why this verdict?")
    for line in result.get("reasons", []):
        st.write(f"- {line}")

    left, right = st.columns(2)
    with left:
        st.subheader("Visual Signal Breakdown")
        signals = result.get("signals", {})
        for label, key in [
            ("Keypoint Details (ORB + RANSAC)", "details"),
            ("Page Layout (pHash)", "layout"),
            ("Colour Histogram (HSV)", "colour"),
            ("Logo Match", "logo"),
        ]:
            val = signals.get(key)
            if val is None:
                st.write(f"**{label}:** not configured")
            else:
                st.write(f"**{label}:** {val}%")
                st.progress(max(0.0, min(1.0, val / 100.0)))

    with right:
        st.subheader("URL Comparison & Security Flags")
        dc = result.get("domain_check", {})
        if dc.get("official_hostname"):
            st.write(f"**Official Host:** `{dc['official_hostname']}` ({dc.get('official_scheme') or 'n/a'})")
        if not dc.get("url_provided"):
            st.info("No checked URL was provided. Paste the page URL to verify domain authenticity.")
        else:
            st.write(f"**Checked Host:** `{dc.get('hostname') or '(invalid)'}` ({dc.get('scheme') or 'n/a'})")
            if dc.get("is_official") and not dc.get("https_downgrade"):
                st.success(
                    f"Official match: `{dc.get('hostname')}` belongs to `{dc.get('matched_domain')}`."
                )
            else:
                st.error("URL did not safely match the official domain.")

        flags = dc.get("risk_flags") or []
        if flags:
            st.write("**Detected URL Flags:**")
            for f in flags:
                st.write(f"- `{f['code']}`: {f['message']}")

    if result.get("evidence_url"):
        st.subheader("Side-by-Side Evidence Image (Aligned Keypoints)")
        try:
            ev = api_get(result["evidence_url"], timeout=15.0)
            if ev.status_code == 200:
                st.image(
                    ev.content,
                    caption="Green lines connect matching visual points between the checked page (left) and the original bank page (right).",
                    use_container_width=True,
                )
            else:
                st.warning("Evidence image could not be loaded.")
        except httpx.HTTPError as exc:
            st.warning(f"Could not fetch evidence image: {exc}")

    if result.get("all"):
        st.subheader("Detailed Match Scores")
        st.dataframe(result["all"], use_container_width=True, hide_index=True)


# Sidebar health status
with st.sidebar:
    st.header("System Status")
    st.text(f"API: {API_URL}")
    try:
        health_res = api_get("/health", timeout=5.0)
        if health_res.status_code == 200:
            info = health_res.json()
            st.success("Backend connected")
            st.write(f"Saved references: **{info.get('references_count', 0)}**")
            demo_flag = info.get("demo_localhost_enabled", False)
            st.write(f"Demo localhost capture: **{'ON' if demo_flag else 'OFF'}**")
        else:
            st.error(f"Backend returned HTTP {health_res.status_code}")
    except httpx.HTTPError:
        st.error("Cannot reach FastAPI backend. Start it with uvicorn on 127.0.0.1:8000.")
        st.stop()

    st.divider()
    st.markdown(
        "**Safety reminders**\n"
        "- Always copy the **original bank URL** from your bookmark or card — never from an SMS/email.\n"
        "- `Unknown` does **not** mean safe.\n"
        "- PNG/JPEG only, max 5 MB."
    )


tab_compare, tab_history = st.tabs(
    ["Compare vs Original", "Scan History"]
)

with tab_compare:
    st.write(
        "Type the **bank name** — we'll search your saved local references first and then **Wikidata (official website P856)** "
        "to suggest candidate official websites. Confirm the right one, then compare it against the suspicious URL or screenshot."
    )
    st.warning(
        "Safety rule: Search suggestions are NEVER auto-trusted as Safe (attackers can spoof search results). "
        "Always confirm the suggested domain matches your real bank card, app, or bookmark."
    )

    col_off, col_sus = st.columns(2)
    with col_off:
        st.subheader("1. Find Official Bank Site")
        search_col, btn_col = st.columns([3, 1])
        bank_query = search_col.text_input(
            "Bank name",
            placeholder="e.g. State Bank of India",
            key="cmp_bank_query",
        )
        online_lookup = st.checkbox("Search online via Wikidata if not saved locally", value=True, key="cmp_online_lookup")
        if btn_col.button("Find Site", key="btn_find_bank", use_container_width=True):
            if len(bank_query.strip()) < 2:
                st.error("Enter at least 2 characters of the bank name.")
            else:
                with st.spinner("Searching local references and Wikidata (P856)..."):
                    try:
                        lk = api_get(
                            "/lookup/bank",
                            params={"name": bank_query.strip(), "online": "true" if online_lookup else "false"},
                            timeout=15.0,
                        )
                        if lk.status_code == 200:
                            st.session_state["lookup_result"] = lk.json()
                        else:
                            st.error(f"Lookup failed: {lk.json().get('detail', lk.text)}")
                    except httpx.HTTPError as exc:
                        st.error(f"Lookup error: {exc}")

        selected_off_url = ""
        selected_off_name = bank_query.strip()

        lookup_res = st.session_state.get("lookup_result")
        if lookup_res:
            if lookup_res.get("online_error"):
                st.info(lookup_res["online_error"])
            candidates = lookup_res.get("candidates", [])
            if not candidates:
                st.warning("No matching official bank found. Try a different spelling of the bank name.")
            else:
                labels = [
                    f"{'Saved' if c['verified_locally'] else ('Web search' if c['source'] == 'web_search' else 'Wikidata')} — {c['bank_name']} ({c['domain']})"
                    for c in candidates
                ]
                chosen_idx = st.radio(
                    "Select candidate official bank",
                    options=list(range(len(candidates))),
                    format_func=lambda i: labels[i],
                    key="cmp_candidate_idx",
                )
                chosen = candidates[chosen_idx]
                st.caption(f"**Description:** {chosen['description']}")
                st.caption(f"**URL:** `{chosen['url']}` — {chosen['trust_note']}")
                selected_off_url = chosen["url"]
                selected_off_name = chosen["bank_name"]

    with col_sus:
        st.subheader("2. Page You Want to Check")
        check_mode = st.radio(
            "What do you want to provide?",
            options=["Screenshot only", "URL only", "Both (Screenshot + URL)"],
            index=2,
            horizontal=True,
            key="cmp_check_mode",
        )
        sus_url = ""
        sus_file = None
        if check_mode in ("URL only", "Both (Screenshot + URL)"):
            sus_url = st.text_input(
                "Suspicious / User URL",
                placeholder="https://...",
                key="cmp_sus_url",
            )
        if check_mode in ("Screenshot only", "Both (Screenshot + URL)"):
            sus_file = st.file_uploader(
                "Upload screenshot of the page to check (PNG/JPEG, max 5 MB)",
                type=["png", "jpg", "jpeg"],
                key="cmp_sus_file",
            )
        if check_mode == "Screenshot only":
            st.caption("Visual check only — if it matches the bank, we'll tell you to check the address.")
        elif check_mode == "URL only":
            st.caption("Safely captures the page screenshot and checks the URL for spoofing tricks.")
        else:
            st.caption("Best accuracy: checks your uploaded screenshot AND verifies the URL (works even if the site blocks bots).")

    if st.button("Compare Original vs Page", type="primary", use_container_width=True):
        if not selected_off_url:
            st.error("Search and select an official bank website first.")
        elif check_mode == "Screenshot only" and sus_file is None:
            st.error("Upload a screenshot of the page to check.")
        elif check_mode == "URL only" and not sus_url.strip():
            st.error("Enter the URL of the page to check.")
        elif check_mode == "Both (Screenshot + URL)" and (not sus_url.strip() or sus_file is None):
            st.error("Provide both the screenshot and the URL (or switch to 'Screenshot only' / 'URL only').")
        else:
            files: dict[str, Any] = {}
            if sus_file is not None:
                files["suspect_file"] = (
                    sus_file.name,
                    sus_file.getvalue(),
                    sus_file.type or "image/png",
                )
            data = {
                "official_url": selected_off_url,
                "suspect_url": sus_url.strip() if check_mode != "Screenshot only" else "",
                "bank_name": selected_off_name,
                "save_reference": "true",
            }
            with st.spinner("Capturing (if needed), checking URL spoofing, and comparing visuals..."):
                try:
                    resp = httpx.post(
                        f"{API_URL}/scan/compare",
                        data=data,
                        files=files if files else None,
                        timeout=60.0,
                    )
                    if resp.status_code == 200:
                        render_scan_result(resp.json())
                    else:
                        detail = resp.json().get("detail", resp.text)
                        st.error(f"Comparison failed: {detail}")
                except httpx.HTTPError as exc:
                    st.error(f"Request error: {exc}")

with tab_history:
    st.write("Recent scans stored locally in SQLite.")
    try:
        hist_res = api_get("/scans?limit=50")
        scans = hist_res.json().get("scans", []) if hist_res.status_code == 200 else []
    except httpx.HTTPError as exc:
        scans = []
        st.error(f"Could not load scan history: {exc}")

    if not scans:
        st.info("No scans saved yet.")
    else:
        summary_rows = [
            {
                "ID": s["id"],
                "Time (UTC)": s["created_at"][:19].replace("T", " "),
                "Source": s["source_type"],
                "Verdict": s["verdict"],
                "Brand": s["matched_brand"] or "None",
                "Similarity %": s["similarity"],
                "URL": s["input_url"] or "(none)",
                "ms": s["elapsed_ms"],
            }
            for s in scans
        ]
        st.dataframe(summary_rows, use_container_width=True, hide_index=True)

        selected_id = st.selectbox(
            "Inspect scan details & evidence",
            options=[s["id"] for s in scans],
            format_func=lambda sid: f"Scan #{sid}",
        )
        if selected_id is not None:
            detail_res = api_get(f"/scans/{selected_id}")
            if detail_res.status_code == 200:
                render_scan_result(detail_res.json())

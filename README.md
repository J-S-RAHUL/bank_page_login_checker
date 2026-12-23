# Visual Impersonation Detection of Bank Login Pages

A **defensive, offline-first** hackathon tool that spots fake bank login pages from a screenshot (or a safely captured URL), even when the URL does not contain the bank's name.

- **100% free & open-source** — zero paid APIs.
- **Offline detection** — FastAPI, OpenCV, ImageHash, Pillow, SQLite, Streamlit.
- **Zero credential collection** — never asks for, stores, or submits passwords, OTPs, or account data.
- **Honest verdicts** — `Unknown` always warns that it does **not** mean safe.

---

## Architecture

```mermaid
flowchart LR
    U["User / Browser"] --> UI["Streamlit UI (ui/app.py)"]
    UI -->|HTTP 127.0.0.1:8000| API["FastAPI Backend (backend/main.py)"]

    subgraph Core["Detection Engine (backend/core/)"]
        CFG["config.json"] --> M["matching.py + logo.py\n(ORB+RANSAC, pHash, HSV, Logo)"]
        M --> D["domain.py\n(exact host / true subdomain)"]
        D --> DEC["decision.py\n(Safe / Suspicious / Check / Unknown)"]
        M --> EV["evidence.py\n(aligned keypoints PNG)"]
    end

    API --> SEC["security.py\n(PNG/JPEG, <5 MB, real image)"]
    API --> CAP["capture.py\n(Playwright, SSRF guard, no downloads)"]
    API --> Core
    API --> DB["db.py (SQLite data/cs05.db)"]
    DB --> EVF["data/evidence/*.png"]
    REFS["refs/ + refs/logos/ + domains.json"] --> M
    CAP -. "DEMO mode only" .-> DEMO["demo_site/ (127.0.0.1:8081)"]
```

---

## Folder Structure

```text
cs05/
├── backend/
│   ├── config.json           # Single file for weights, thresholds, capture limits
│   ├── main.py               # FastAPI routes (bound to 127.0.0.1:8000)
│   ├── db.py                 # SQLite scan history & reference metadata
│   ├── security.py           # PNG/JPEG <5 MB + magic/decode checks + slug validation
│   ├── capture.py            # Safe Playwright URL capture with SSRF protection
│   ├── core/
│   │   ├── config.py         # Config loader & paths
│   │   ├── matching.py       # ORB keypoints + pHash + colour histogram + cache
│   │   ├── logo.py           # Multi-scale template + ORB logo matching
│   │   ├── domain.py         # Strict hostname / true subdomain verifier
│   │   ├── evidence.py       # Side-by-side aligned keypoints PNG renderer
│   │   └── decision.py       # Verdict engine with plain-English reasons
│   └── tests/                # pytest unit & API tests
├── ui/
│   └── app.py                # Streamlit web UI calling the FastAPI API
├── demo_site/                # Fictional localhost-only DEMO bank pages (no form submit)
├── refs/                     # Genuine bank screenshots (named by bank, e.g. sbi.png)
│   └── logos/                # Optional bank logos (e.g. sbi.png)
├── domains.json              # Official domains (copy from browser address bar!)
├── evaluate.py               # Generates separate tune/test DEMO sets & saves CSV
├── docs/
│   └── demo_script.md        # 2-minute hackathon demo script
└── detector.py               # Thin compatibility wrapper for original app.py / test.py
```

---

## Setup (Windows 11 PowerShell)

```powershell
cd c:\Users\jshan\Downloads\cs05\cs05
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
```

*(Note: `playwright install chromium` is only needed for `POST /scan/url`. Image scanning works completely offline without Playwright.)*

---

## Adding Your Own Bank References

> **Never guess a bank's official domain.** Always open the bank's login page yourself, copy the exact domain from the browser address bar, and enter it via the **Bank References** tab in Streamlit or into `domains.json`.

- Screenshot path: `refs/<bank-id>.png`
- Optional logo path: `refs/logos/<bank-id>.png`
- If a bank has no logo file yet, the detector automatically renormalizes the remaining three weights (`details`, `layout`, `colour`) so scoring remains 0–100%.

---

## Running Locally

### 1. Start the FastAPI backend (bound to `127.0.0.1:8000`)
```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
To allow safe Playwright capture of the localhost **DEMO** site (`127.0.0.1:8081`), explicitly opt in:
```powershell
$env:CS05_ALLOW_DEMO_LOCALHOST = "true"
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

### 2. Start the Streamlit UI (new PowerShell window)
```powershell
.\.venv\Scripts\python.exe -m streamlit run ui/app.py
```

### 3. Optional: Start the fictional DEMO site (new PowerShell window)
```powershell
.\.venv\Scripts\python.exe demo_site\serve.py
```
Serves `http://127.0.0.1:8081/index.html` and `http://127.0.0.1:8081/copy.html`. Rejects `POST` requests and has disabled read-only inputs.

---

## API Endpoints

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/health` | Backend health, reference count, demo localhost flag |
| `POST` | `/scan/image` | Upload PNG/JPEG (<5 MB) + optional URL |
| `POST` | `/scan/url` | Safe Playwright capture (`http`/`https`, SSRF blocked) + scan |
| `GET` | `/scans` | Recent scan history (newest first) |
| `GET` | `/scans/{id}` | Single scan record with signals, domain check, reasons |
| `GET` | `/scans/{id}/evidence` | Evidence PNG with aligned keypoints drawn |
| `GET` | `/references` | List saved bank references and logo status |
| `POST` | `/references` | Add/update bank screenshot, official domain(s), optional logo |

Every scan result includes: `verdict` (`Safe`, `Suspicious`, `Check the address`, `Unknown`), `matched_brand`, `similarity`, `signals` (`details`, `colour`, `layout`, `logo`), `domain_check`, `reasons`, `elapsed_ms`, and `evidence_url`.

---

## Security Design

- **Uploads:** Only real PNG or JPEG under 5 MB; verified via Pillow header check + full decode + pixel limit. Bank names are sanitized to prevent path traversal.
- **Domain check:** Exact hostname or true subdomain match only (case-insensitive, trailing dots stripped). Blocks lookalikes like `bank.example.evil.test`, `notbank.example`, and `bank.example@evil.test`.
- **URL capture:** `http://` and `https://` only. Resolves DNS and blocks private, loopback, link-local, multicast, reserved, unspecified, and IPv4-mapped IPv6 addresses — **including on redirects and every sub-request**. Fresh browser context, timeout (`10s`), downloads disabled.
- **Local binding:** API binds strictly to `127.0.0.1`.
- **Unknown verdict:** Always displays an amber warning: *"No saved bank page matches. This does not mean the page is safe."*

---

## Testing & Evaluation

Run all automated tests:
```powershell
.\.venv\Scripts\python.exe test.py
.\.venv\Scripts\python.exe -m pytest -v
```

Generate the separate synthetic DEMO tuning/test sets and evaluate honestly:
```powershell
.\.venv\Scripts\python.exe evaluate.py --generate --split test
.\.venv\Scripts\python.exe evaluate.py --split tune
```
Results are saved to `eval_results/evaluation_test.csv` and `eval_results/evaluation_tune.csv`.
See [docs/demo_script.md](docs/demo_script.md) for the 2-minute hackathon demo script.

# 2-Minute Hackathon Demo Script

## Before you go on stage
Open **three** PowerShell terminals in `c:\Users\jshan\Downloads\cs05\cs05`:

1. **DEMO site (localhost only, sends zero data):**
   ```powershell
   .\.venv\Scripts\python.exe demo_site\serve.py
   ```
2. **FastAPI backend (bound to 127.0.0.1, explicit demo localhost flag):**
   ```powershell
   $env:CS05_ALLOW_DEMO_LOCALHOST = "true"
   .\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
   ```
3. **Streamlit UI:**
   ```powershell
   .\.venv\Scripts\python.exe -m streamlit run ui/app.py
   ```

Upload your fictional DEMO reference (`Veridian Civic Bank (DEMO)`) and its official demo domain before presenting (do **not** use real user credentials).

---

## Script

### 0:00 – 0:20 | The Problem
> "Phishing sites often copy a bank's login page pixel-for-pixel while hiding on a completely unrelated URL with no bank name in it. Our tool catches those visually, 100% offline, using free open-source tools — and never touches or stores passwords or OTPs."

### 0:20 – 0:50 | Visual Match + Evidence Image
- Open **Scan Screenshot** tab.
- Upload a copied DEMO login screenshot with a fake URL (e.g. `http://secure-verify.test`).
- Click **Analyze Screenshot**.
> "Even though the URL doesn't mention the bank, it flags **Suspicious**, shows the four signals (ORB keypoints, layout pHash, colour histogram, and logo match), explains why in plain English, and draws green lines on the evidence image proving which points lined up."

### 0:50 – 1:20 | Lookalike Domain & Unknown Warning
- Show a lookalike URL such as `https://veridiancivic.example.evil.test`.
> "Our strict domain checker rejects lookalike subdomains — only the exact hostname or a true subdomain passes."
- Briefly upload an unrelated login page.
> "And when nothing matches, it reports **Unknown** with an amber warning: *this does not mean the page is safe*."

### 1:20 – 1:45 | Safe Localhost URL Capture & History
- Open **Scan URL** tab.
- First enter `http://169.254.169.254/` to show private/internal IPs are blocked immediately.
- Then scan `http://127.0.0.1:8081/copy.html` (explicit DEMO localhost mode).
> "Playwright uses a fresh context, no downloads, and checks every redirect and sub-request so internal addresses stay blocked."
- Open **Scan History** tab to show the persisted SQLite records and evidence images.

### 1:45 – 2:00 | Honest Results & Close
- Show your actual `eval_results/evaluation_test.csv` numbers printed by `python evaluate.py --split test`.
> "We keep our tuning and test sets strictly separate and report misses honestly — including hard cases like dark mode or recoloured pages. Everything runs offline on a laptop with zero paid APIs."

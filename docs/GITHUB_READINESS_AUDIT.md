# MONTHLYBANKQR – GITHUB READINESS & PRIVATE REPOSITORY AUDIT

**Project Root:** `<PROJECT_ROOT>`  
**Target Remote:** Newly created **private** GitHub repository (remote not yet linked locally)  
**Audit Date:** 2026-12-18  
**Audit Mode:** Read-Only Audit & Preparation Only (No `.gitignore` edit, `git init`, `git commit`, or `git push` executed)

---

## 1. Git Status

| Check | Observed Status |
|---|---|
| Git Initialized Locally (`.git` exists) | **No (`False`)** |
| Current Branch | None (Git not initialized) |
| Configured Remotes | None |
| Existing Commits | `0` |
| Tracked Sensitive Files | **`0`** (nothing tracked yet; `.gitignore` must be fixed **before** first `git add`) |
| Production Local State | **Preserved** — all `6` PostgreSQL backups (`backups/postgres/*.dump`), `logs/`, `certs/`, and `5/5` healthy production containers untouched |

---

## 2. Sensitive Files Found & Exclusion Status

### A. Sensitive / Runtime Artifacts On Disk (`~590.51 MB` Excluded vs `~1.28 MB` Publishable Code)

| Path / Pattern | Observed Size / Count | Current `.gitignore` Status | Action Required |
|---|---:|---|---|
| `backend/.venv/` | `475,693,066` B (~453.7 MB) | Ignored (`.venv/`) | Safe |
| `frontend/node_modules/` | `137,608,321` B (~131.2 MB) | Ignored (`node_modules/`) | Safe |
| **`reports/` (root)** | `1,355,128` B (`92` files) | **NOT ignored by folder** (only `*.pdf` & `backend/reports/` are ignored) | **Add `reports/` to `.gitignore`** |
| **`qr_codes/` (root)** | `585,654` B (`236` PNGs) | **NOT ignored** (only `backend/qr_codes/` is ignored) | **Add `qr_codes/` to `.gitignore`** |
| **`uploads/` (root)** | `7,644` B (`55` CSVs) | **NOT ignored** (only `backend/uploads/` is ignored) | **Add `uploads/` to `.gitignore`** |
| **`models_store/` (root)** | `0` B (runtime directory) | **NOT ignored** (only `backend/models_store/` is ignored) | **Add `models_store/` to `.gitignore`** |
| `backend/qr_codes/` | `82,069` B (`33` PNGs) | Ignored (`backend/qr_codes/`) | Safe |
| `backups/` | `293,644` B (`6` `.dump` + `6` `.sha256` + `backup.log`) | Ignored (`backups/`) | Add `*.dump`, `*.dump.sha256`, `*.sql`, `*.bak` defense-in-depth |
| `certs/` | `3,270` B (`fullchain.pem`, `privkey.pem`) | Ignored (`certs/`, `*.pem`, `*.key`) | Add `*.crt`, `*.p12`, `*.pfx` defense-in-depth |
| `logs/` | `12,072` B (`monitor.log`, `recovery.log`) | Ignored (`logs/`) | Add `*.log` defense-in-depth |
| `.env`, `backend/.env`, `frontend/.env` | `1,045` B, `730` B, `168` B | Ignored (`.env`, `.env.*`) | Add explicit `!backend/.env.example`, `!frontend/.env.example` |
| `.pytest_cache/` | `8,289` B (`5` files) | Ignored (`.pytest_cache/`) | Safe |

> **Why `.gitignore` matters before `git add`:** Once a file is committed to Git, adding a rule to `.gitignore` does **not** untrack it automatically (it remains in Git history unless `git rm --cached` + history rewrite are run). Because Git is not initialized yet, fixing `.gitignore` *now* guarantees zero sensitive files ever enter commit history.

---

## 3. Proposed `.gitignore` Changes (Awaiting Approval Before Editing)

Current [`.gitignore`](../.gitignore) (`48` lines) leaves root-level `uploads/`, `reports/`, `qr_codes/`, `models_store/` exposed. Proposed exact replacement for the environment, uploads, backups, and database sections:

```diff
 # Environment & Secrets & Local TLS Certs
 .env
 .env.*
 !.env.example
 !.env.production.example
+!backend/.env.example
+!frontend/.env.example
 certs/
 *.pem
 *.key
+*.crt
+*.p12
+*.pfx

 # Uploads & Generated Reports & ML Models & QR Codes
+uploads/
+reports/
+qr_codes/
+models_store/
 backend/uploads/
 backend/reports/
 backend/qr_codes/
 backend/models_store/
 *.pdf
 *.db
+*.sqlite
 *.sqlite3

 # Backups & Operational Logs
 backups/
 logs/
+*.dump
+*.dump.sha256
+*.sql
+*.bak
+*.log
```

*(Optional if you also wish to keep generated local TLS host files unversioned in favor of `.template` files: add `frontend/nginx.local.ssl.conf` and `docker-compose.prod.local-https.override.yml`, though neither file contains secrets.)*

---

## 4. Hardcoded Secrets Scan & `.env.production.example` Verification

- **Source & Config Secret Scan (`204` Publishable Files):**
  - Scanned all non-ignored source, test, script, Docker, and documentation files for Fernet keys, JWT `SECRET_KEY` values, PostgreSQL passwords, private key headers, and API keys: **0 hardcoded secrets found**.
  - Regex hits were exclusively `Fernet(...)` code in `config.py`/`encryption.py`, Compose `${POSTGRES_PASSWORD}` interpolations, and benign test strings (e.g., `SuperSecretPass99`) inside `backend/tests/test_stage13_hardening.py`.
- **[`.env.production.example`](../.env.production.example) Check:** Verified placeholders only (`CHANGE_ME_STRONG_RANDOM_SECRET_KEY_MIN_32_CHARS`, `CHANGE_ME_VALID_32_BYTE_FERNET_KEY`, `CHANGE_ME_STRONG_POSTGRES_PASSWORD`, blank `AA_WEBHOOK_SECRET=`, `ALERT_WEBHOOK_URL=`, `LLM_API_KEY=`).
- **[`.env.example`](../.env.example), [`backend/.env.example`](../backend/.env.example), [`frontend/.env.example`](../frontend/.env.example):** Verified placeholders only.
- **Privacy Note (`docs/`):** [`docs/STAGE21H_FINAL_VERIFICATION_REPORT.md`](./STAGE21H_FINAL_VERIFICATION_REPORT.md) and [`docs/STAGE21M2_RECOVERY_RELIABILITY_REPORT.md`](./STAGE21M2_RECOVERY_RELIABILITY_REPORT.md) show the local `mkcert` CA string (`<WINDOWS_PC>\<LOCAL_USER>`, `<OWNER_NAME>`) in captured certificate outputs. Even for a private repository, you can optionally redact those two lines before pushing.

---

## 5. Safe-to-Publish File Categories (`~1.28 MB` Total Clean Repo)

1. **Backend Source, Migrations & Tests:** `backend/app/`, `backend/alembic/`, `backend/alembic.ini`, `backend/tests/`, `backend/requirements.txt` (`569` B), `backend/Dockerfile`
2. **Frontend Application & Nginx Configs:** `frontend/src/`, `frontend/index.html`, `frontend/package.json` (`586` B), `frontend/package-lock.json` (`99,370` B), Vite/TypeScript configs, `frontend/Dockerfile*`, `frontend/nginx.conf`, `frontend/nginx*.template`
3. **Infrastructure & Automation Scripts:** `docker-compose.yml`, `docker-compose.prod.yml`, `docker-compose.prod.*.template`, `scripts/` (`backup_postgres.py`, `test_restore_temp_db.py`, `monitor_stack.py`, `pc_boot_recovery.ps1`, `register_*.ps1`)
4. **Sanitized Config Templates:** `.env.example`, `.env.production.example`, `backend/.env.example`, `frontend/.env.example`
5. **Documentation & Audit Trail:** `README.md` (`12,049` B) and `docs/STAGE*.md` (preserving all existing operational/QA reports)

---

## 6. `README.md` Recommendations for a Professional AI Engineer Portfolio

[`README.md`](../README.md) (`192` lines) is well structured, but updating it for an **AI Engineer portfolio** will highlight technical rigor and bring it in sync with Stages 15–21M.2:

1. **System & AI Architecture Diagram (Mermaid):** Add a clear visual diagram showing `Nginx TLS -> FastAPI (3 Uvicorn workers) -> PostgreSQL 16 + Redis 7` alongside the dedicated single-process `scheduler` worker and ML pipeline boundaries.
2. **AI / ML Engineering Deep-Dive Section:**
   - **Transaction Categorization (`TF-IDF + LogisticRegression`):** Emphasize strict per-user model isolation, leakage-free stratified train/test splitting before fitting, confidence thresholding (`0.45` fallback to deterministic rules), and `is_category_locked` feedback-loop protection.
   - **Anomaly Detection (`Isolation Forest` + statistical heuristics):** Explain why alerts are surfaced as explainable observations (never blindly labeled as fraud).
   - **Spending Forecasting & Evaluation:** Highlight chronological/walk-forward backtesting (`>= 4` completed months required) and honest uncertainty intervals rather than black-box extrapolations.
   - **Grounded Financial AI Assistant Architecture:** Highlight deterministic Python SQL/numeric aggregation first, with optional LLM phrasing only when configured — preventing LLM hallucination of account balances or financial math, and protecting user PII.
   - **Synthetic vs. Real-World Evaluation Discipline:** Explicitly separate synthetic benchmark metrics (`backend/app/ml/synthetic_benchmark.py`) from real-world accuracy, and document that Indian bank/UPI parsers remain synthetic-tested pending genuine redacted samples.
3. **Production Engineering & Security Highlights:** Update worker count from `2` to `3`, document Redis-backed fail-closed sliding-window rate limiting, Fernet (`DATA_ENCRYPTION_KEY`) encryption-at-rest for future Account Aggregator tokens (`UnconfiguredAAAdapter`), local `mkcert` HTTPS (`monthlybankqr.home.arpa`), Alembic migration discipline (`20261208_0001`–`0003`), and automated PostgreSQL backup + isolated restore rehearsal scripts.
4. **Update API Reference & Features List:** Add Stage 15–18 modules (`/bank-connections`, `/reconciliation`, `/goals`, `/ai-lab`, `/insights/recurring`).
5. **Visual Portfolio Assets (`docs/screenshots/`):** Capture 4–6 clean UI screenshots using **100% synthetic demo data** (`Overview`, `Spending Insights`, `AI Model Lab`, `Upload Statement / Reconciliation`, `QR Verification`).
6. **Add `LICENSE` File:** Include an explicit `LICENSE` (or clearly state private/all-rights-reserved terms if preferred).

---

## 7. Remaining Blockers Before First Commit & Push

| Blocker | Severity | Resolution |
|---|---|---|
| Root `uploads/`, `qr_codes/`, `reports/`, `models_store/` not in `.gitignore` | **High (Must Fix First)** | Apply the proposed `.gitignore` patch in Section 3 before running `git init` / `git add` |
| `README.md` reflects pre-Stage 21L production specs (`2` workers, HTTP-only, missing Stage 15–18 endpoints) | **Medium (Recommended)** | Refresh `README.md` with accurate Stage 21M.2 architecture & AI portfolio sections |
| No `LICENSE` file | **Low** | Add `LICENSE` if desired |
| Local machine/username (`<WINDOWS_PC>\<LOCAL_USER>`, `<OWNER_NAME>`) in 2 stage docs | **Low (Optional)** | Redact in `STAGE21H_FINAL_VERIFICATION_REPORT.md` & `STAGE21M2_RECOVERY_RELIABILITY_REPORT.md` if desired |

**Stopped after audit and preparation. Waiting for your approval before modifying `.gitignore`, updating `README.md`, initializing Git, or committing/pushing anything.**

# MONTHLYBANKQR – GITHUB PREPARATION REPORT

**Project Root:** `<PROJECT_ROOT>`  
**Completion Date:** 2026-12-18  
**Scope:** `.gitignore` hardening, AI Engineer portfolio `README.md`, documentation privacy review (propose-only), and final safety verification  
**Git Status:** Uninitialized (`WORKSPACE_DOT_GIT=False` — no `git init`, `git add`, `git commit`, or `git push` executed)

---

## 1. Phase 1 – `.gitignore` Security Improvements

Updated [`.gitignore`](../.gitignore) (`64` lines) while preserving all source code, `.example` templates, Docker/Nginx configs, and documentation:
- Added root-level runtime exclusions: `uploads/`, `reports/`, `qr_codes/`, `models_store/` (in addition to `backend/{uploads,reports,qr_codes,models_store}/`).
- Added explicit environment template exceptions: `!backend/.env.example`, `!frontend/.env.example` alongside `.env`, `.env.*`, `!.env.example`, `!.env.production.example`.
- Added certificate, database dump, checksum, and log patterns: `*.crt`, `*.p12`, `*.pfx`, `*.sqlite`, `*.dump`, `*.dump.sha256`, `*.sql`, `*.bak`, `*.log`, `backups/`, `logs/`, `certs/`, `*.pem`, `*.key`, `*.pdf`, `*.db`, `*.sqlite3`.
- Retained `.venv/`, `venv/`, `env/`, `node_modules/`, `frontend/dist/`, `frontend/.vite/`, `dist/`, `build/`, `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`.

---

## 2. Phase 2 – Portfolio-Grade `README.md` Rewrite

Rewrote [`README.md`](../README.md) for an AI Engineer portfolio covering all 12 required sections:
1. Project introduction & privacy-first Windows PC hosting stance.
2. Problem statement (fragmented bank/UPI feeds, double counting, brittle rules, unsafe LLM wrappers).
3. Main features (Stage 1–21M.2).
4. Complete technology stack.
5. Mermaid system architecture diagram (Browser -> Nginx TLS -> 3-worker FastAPI + Redis + PostgreSQL 16 + single-instance Scheduler).
6. AI/ML models & actual observed evaluation metrics:
   - **Categorizer (`TF-IDF` n-gram (1,2) + `LogisticRegression`):** Stratified leakage-free synthetic benchmark (`78` samples: `52` train / `26` test, `13` categories, `data_leakage_overlap_count=0`) -> Accuracy `0.5769`, Weighted Precision `0.5449`, Recall `0.5769`, F1 `0.5462`; low-confidence `< 0.45` rule fallback & `is_category_locked` preservation.
   - **Spending Forecaster:** Synthetic 8-month walk-forward evaluation (`5` backtest months) -> Linear Regression `MAE 1084.29 / RMSE 1296.79 / MAPE 5.15%`, Moving Average `1396.67 / 1508.07 / 6.58%`, Exponential Smoothing `1537.56 / 1650.03 / 7.21%`.
   - **Anomaly Detection (`IsolationForest` + statistical fallback):** Active at `>= 8` non-transfer debits; explainable observations only.
   - **Grounded AI Financial Assistant:** Deterministic Python SQL aggregations first; external LLMs disabled by default.
   - Explicit synthetic vs. real-world evaluation disclaimer.
7. Backend & frontend architecture summary.
8. Local Windows development setup & test commands.
9. Personal Windows PC Docker + local `mkcert` HTTPS (`https://monthlybankqr.home.arpa`) + automated backup/recovery scripts.
10. Security & privacy controls.
11. Screenshots section with clean `docs/screenshots/*-placeholder.png` links.
12. Honest limitations (unconfigured Account Aggregator, synthetic-tested parsers pending real redacted bank/UPI samples, personal Windows PC hosting only, scanned PDF `ocr_required` flag, ML data thresholds).

---

## 3. Phase 3 – Documentation Privacy Review (Propose-Only; No Historical Reports Modified)

Scanned all files under `docs/*.md` for personal names, Windows usernames, machine names, and local user paths. **No existing historical reports were modified or deleted.**

### Privacy Findings & Proposed Redactions

| Category | Scope Found | Proposed Redaction (Await Approval) |
|---|---|---|
| **Local PC Name, Windows Username & Full Name** (`<WINDOWS_PC>\<LOCAL_USER>`, `<OWNER_NAME>`) | Non-path occurrences in [`STAGE21G_LOCAL_HTTPS_SETUP_REPORT.md`](./STAGE21G_LOCAL_HTTPS_SETUP_REPORT.md) (L16), [`STAGE21H_FINAL_VERIFICATION_REPORT.md`](./STAGE21H_FINAL_VERIFICATION_REPORT.md) (L26), [`STAGE21M_POST_CUTOVER_STABILIZATION_AUDIT.md`](./STAGE21M_POST_CUTOVER_STABILIZATION_AUDIT.md) (L69), [`STAGE21M1_OPERATIONAL_AUTOMATION_REPORT.md`](./STAGE21M1_OPERATIONAL_AUTOMATION_REPORT.md) (L32, L67), [`STAGE21M2_RECOVERY_RELIABILITY_REPORT.md`](./STAGE21M2_RECOVERY_RELIABILITY_REPORT.md) (L79), and [`GITHUB_READINESS_AUDIT.md`](./GITHUB_READINESS_AUDIT.md) (L139) | Replace `<WINDOWS_PC>\<LOCAL_USER>` -> `<WINDOWS_PC>\<LOCAL_USER>` and `<OWNER_NAME>` -> `<OWNER_NAME>` if publishing externally or sharing broadly (low risk in a private repo; recommended before making public) |
| **Absolute Local User File Paths** (`<PROJECT_ROOT>\...` and `../...`) | Appears across `17` report files in `docs/` (`71` total lines including markdown local IDE file URI links generated during stage audits) | Normalize markdown links in `docs/` from `../...` to repo-relative links (e.g. `../scripts/monitor_stack.py`) and replace `<PROJECT_ROOT>` with `<PROJECT_ROOT>` (also makes links clickable inside GitHub!) |

---

## 4. Phase 4 – Final Safety Verification

Because `git init` was explicitly prohibited inside `<PROJECT_ROOT>`, `git check-ignore` and `git status --ignored` cannot run directly on the uninitialized workspace. Therefore, `.gitignore` rules were verified by copying the exact workspace `.gitignore` into an isolated temporary directory (`%TEMP%\mbqr_gitignore_*`), running `git init -q` there, testing all paths, and deleting only the temporary directory:

| Check | Result | Observed Details |
|---|---|---|
| Workspace `.git` Absence | **PASS** | `WORKSPACE_DOT_GIT=False`; `0` files staged or committed |
| `git check-ignore -v` on Sensitive Files (Isolated Temp Repo) | **PASS** | All `31` sensitive paths matched ignore rules (`.env`, `backend/.env`, `frontend/.env`, `uploads/`, `reports/`, `qr_codes/`, `models_store/`, `backend/{uploads,reports,qr_codes,models_store}/`, `certs/`, `*.crt`, `*.p12`, `*.pfx`, `backups/`, `*.dump`, `*.dump.sha256`, `*.sql`, `*.bak`, `*.db`, `*.sqlite`, `*.sqlite3`, `logs/`, `*.log`, `.venv/`, `node_modules/`, `frontend/dist/`) |
| `git status --ignored -uall -s` Negations (Isolated Temp Repo) | **PASS** | `.env.example`, `.env.production.example`, `backend/.env.example`, `frontend/.env.example`, `backend/app/main.py`, `README.md`, `docker-compose.prod.yml` shown as trackable (`??`), while all sensitive paths shown as ignored (`!!`) |
| Production Backups Preserved | **PASS** | `DUMP_COUNT=6` (`backups/postgres/*.dump` + `.sha256` untouched) |
| Local `.env` & `certs/` Preserved | **PASS** | `.env`, `backend/.env`, `frontend/.env`, `certs/fullchain.pem`, `certs/privkey.pem` present locally and excluded by `.gitignore` |
| Production Containers & Local HTTPS App | **PASS** | All `5` containers (`monthlybankqr_postgres_prod`, `monthlybankqr_redis_prod`, `monthlybankqr_backend_prod`, `monthlybankqr_scheduler_prod`, `monthlybankqr_frontend_prod`) `Up (healthy)` on `127.0.0.1:80/443`; `GET https://monthlybankqr.home.arpa/api/v1/health` -> `200` (`database_connected=true`); `GET https://monthlybankqr.home.arpa/` -> `200` |

**Stopped after Stage GitHub Preparation. Waiting for your review before any optional `docs/` redaction or `git init` / first push.**

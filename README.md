# MonthlyBankQR

**AI-Powered Personal Finance Analytics, Reconciliation & Cryptographically Verified Monthly Reporting**

MonthlyBankQR is a privacy-first full-stack personal finance intelligence platform built for personal Windows PC hosting. It ingests bank and UPI statements (CSV, XLSX/XLS, and text-selectable PDF), reconciles bank vs. UPI records without double-counting, learns per-user categorization with explainable ML fallback, forecasts monthly expenses, generates monthly PDF statements embedded with SHA-256 tamper-evident QR verification codes, and automates scheduled runs and encrypted local backups.

> **Security & Privacy Stance:** MonthlyBankQR is hosted exclusively on a personal Windows PC (`127.0.0.1` / `https://monthlybankqr.home.arpa`). It never scrapes unofficial PhonePe or Google Pay endpoints, never collects UPI PINs, ATM PINs, OTPs, or netbanking passwords, keeps Account Aggregator integrations safely disabled (`Provider Not Configured`) without live credentials, and never sends user financial records to external LLMs unless explicitly configured.

---

## 1. Problem Statement

Personal banking and UPI transactions in India are fragmented across bank statements (HDFC, SBI, ICICI, Axis, Kotak) and UPI apps (PhonePe, Google Pay), leading to:
- **Double counting** when both bank ledger entries and UPI wallet exports exist for the same payment.
- **Brittle keyword rules** that misclassify real-world merchant descriptors or overwrite manual user corrections.
- **Unsafe AI wrappers** that pass raw financial tables to external APIs or hallucinate balances and forecasts.
- **Unverified static exports** that lack integrity checks or reproducible audit trails.

MonthlyBankQR addresses these problems through a deterministic accounting core, per-user leakage-free Scikit-learn pipelines, walk-forward forecasting, reconciled duplicate exclusion across all analytics, and SHA-256 verifiable monthly PDF reports.

---

## 2. Main Features

- **Universal Statement Ingestion & Validation:** Multi-bank parser strategy layer (`HDFC`, `SBI`, `ICICI`, `Axis`, `Kotak`, `Generic`, plus `PhonePe` and `Google Pay` import interfaces) supporting CSV, XLSX/XLS, and text-selectable PDFs with opening/closing balance validation and preview confirmation before persistence.
- **Bank-to-UPI Reconciliation Engine:** Tiered matching (`Tier 1` auto-linked exact reference + amount/direction match, `Tier 2` probabilistic review queue, `Tier 3` unmatched) with non-destructive `is_reconciled_duplicate` tracking so original rows are never deleted while analytics exclude duplicates consistently.
- **Personal Finance Dashboard & Savings Goals:** Monthly income/expenses/net savings, savings rate, month-over-month deltas, category/merchant/daily charts, custom date/source/category filters, and Savings Goals CRUD (`target_amount`, `saved_amount`, target date, progress tracking).
- **AI / ML Finance Intelligence & AI Model Lab:**
  - Per-user `TF-IDF + LogisticRegression` transaction categorizer with confidence thresholding and manual lock protection (`is_category_locked`).
  - `IsolationForest` + statistical anomaly observation detection.
  - Walk-forward spending forecaster (`Moving Average`, `Exponential Smoothing`, `Linear Regression`).
  - Deterministic Python-grounded AI Financial Assistant (`POST /api/v1/assistant/ask`).
  - Interactive **AI Model Lab** for inspecting synthetic benchmarks and model behavior safely.
- **Account Aggregator Foundation (`Provider Not Configured`):** Provider-independent `AccountAggregatorAdapter` (`UnconfiguredAAAdapter`), Fernet (`DATA_ENCRYPTION_KEY`) encrypted token storage, HMAC webhook validation, consent lifecycle, and sync audit logs.
- **Monthly PDF Reports & QR Integrity Verification:** ReportLab monthly PDF generation with SHA-256 file checksums, QR code generation, public `/verify/{token}` integrity verification, and an `Asia/Kolkata` dedicated scheduler worker.
- **Personal Windows PC Operational Automation:** Local `mkcert` HTTPS (`https://monthlybankqr.home.arpa`), Redis-backed multi-worker fail-closed rate limiting, automated daily `pg_dump` backups with SHA-256 + 30-day retention, weekly isolated Docker restore verification, and Windows logon recovery tasks.

---

## 3. Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend** | React 19, TypeScript, Vite 6, Tailwind CSS v4, Recharts, Lucide React, Nginx 1.27 (`TLSv1.2`/`TLSv1.3`) |
| **Backend API** | Python 3.12+/3.14, FastAPI, Uvicorn (`3` workers), SQLAlchemy 2.0, Alembic (`20261208_0003`), Pydantic v2 |
| **AI / ML & Data** | Scikit-learn (`TfidfVectorizer`, `LogisticRegression`, `IsolationForest`), NumPy, Pandas, Joblib |
| **Parsing, PDF & QR** | `pdfplumber`, `openpyxl`, `xlrd`, ReportLab, `qrcode` |
| **Data & Rate Limiting** | PostgreSQL 16 (container-internal), Redis 7 (sliding-window rate limiter & multi-worker coordination) |
| **Security & Crypto** | `pwdlib` (`bcrypt` `$2b$12$`), PyJWT (`HS256`, `jti` revocation), `cryptography.fernet`, `mkcert` local CA |
| **Ops & Automation** | Docker Compose, PowerShell Task Scheduler scripts (`backup_postgres.py`, `test_restore_temp_db.py`, `monitor_stack.py`, `pc_boot_recovery.ps1`) |

---

## 4. System Architecture

```mermaid
flowchart LR
    Browser["Browser on Windows PC<br/>https://monthlybankqr.home.arpa<br/>(mkcert Root CA Trusted)"]
    Nginx["Nginx TLS Proxy<br/>(127.0.0.1:80 -> 301 -> 443)<br/>Security Headers + SPA"]
    API["FastAPI Backend<br/>(3 Uvicorn Workers)<br/>JWT Auth + RBAC/IDOR + ML"]
    Scheduler["Dedicated Scheduler Worker<br/>(python -m app.worker)<br/>Asia/Kolkata, Single Instance"]
    Postgres[("PostgreSQL 16<br/>18 Tables (Alembic head)<br/>Internal Network Only")]
    Redis[("Redis 7<br/>Multi-Worker Sliding-Window<br/>Rate Limiter (Fail-Closed)")]

    Browser -->|"HTTPS TLS 1.3"| Nginx
    Nginx -->|"Static SPA"| Browser
    Nginx -->|"/api/* proxy_pass"| API
    API -->|"SQLAlchemy Pool (8+8/worker)"| Postgres
    API -->|"Rate Limit Checks"| Redis
    Scheduler -->|"Pool (4+4) + Advisory Locks"| Postgres
```

---

## 5. AI / ML Models & Actual Evaluation Metrics

> **Important Benchmark Disclaimer:** The quantitative figures below come from the repository's **non-PII synthetic evaluation fixtures** (`backend/app/ml/synthetic_benchmark.py` and `backend/app/api/v1/ai_lab.py`). They verify pipeline behavior and leakage-free splitting; they **must not** be interpreted as real-world accuracy on unseen user statements.

### A. Transaction Categorization (`backend/app/ml/categorization_model.py`)
- **Architecture:** Per-user `Pipeline` (`TfidfVectorizer(ngram_range=(1, 2), min_df=1, max_features=3000)` + `LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42)`) across `13` transaction categories.
- **Leakage & Safety Controls:** Stratified `train_test_split` occurs *before* fitting `Pipeline` (`data_leakage_overlap_count = 0`); requires `>= 15` labeled samples across `>= 2` classes before training; predictions with confidence `< 0.45` fall back to deterministic rules; `is_category_locked = True` rows are never overwritten.
- **Observed Synthetic Benchmark (`78` samples: `52` train / `26` held-out test across `13` classes):**
  - **Accuracy:** `0.5769` (`57.69%`)
  - **Weighted Precision:** `0.5449`
  - **Weighted Recall:** `0.5769`
  - **Weighted F1:** `0.5462`

### B. Spending Forecasting (`backend/app/ml/spending_forecaster.py`)
- **Models Evaluated:** `Moving Average`, `Exponential Smoothing`, and `Linear Regression` using chronological **walk-forward evaluation** (no random shuffling across time; minimum `4` historical months required for user backtesting).
- **Observed Synthetic 8-Month Walk-Forward Evaluation (`5` backtest months):**

| Method | MAE | RMSE | MAPE (%) |
|---|---:|---:|---:|
| **Linear Regression** *(Best on synthetic series)* | `1084.29` | `1296.79` | `5.15%` |
| **Moving Average** | `1396.67` | `1508.07` | `6.58%` |
| **Exponential Smoothing** | `1537.56` | `1650.03` | `7.21%` |

### C. Anomaly Detection (`backend/app/services/insights_service.py` & `ai_lab.py`)
- **Architecture:** Per-user `IsolationForest` combined with statistical dispersion checks over non-transfer debit transactions (`>= 8` active expenses -> `IsolationForest + Statistical`; `4–7` expenses -> statistical fallback; `< 4` -> `Insufficient Data`).
- **Design Guardrail:** Surfaces explainable spending observations (never automatically treats high-value legitimate payments as fraud).

### D. Grounded AI Financial Assistant (`backend/app/services/assistant_service.py`)
- Computes all totals, category rankings, month-over-month comparisons, recurring counts, savings, and forecasts deterministically via Python SQLAlchemy queries scoped strictly to `current_user.id`. Optional external LLM phrasing (`LLM_PROVIDER`, `LLM_API_KEY`) is disabled by default.

---

## 6. Backend & Frontend Architecture

- **Backend (`backend/`):**
  - `app/api/v1/` — Modular FastAPI routers (`/health`, `/auth`, `/payment-sources`, `/statements`, `/transactions`, `/analytics`, `/insights`, `/assistant`, `/forecasts`, `/budgets`, `/goals`, `/reports`, `/qr`, `/scheduler`, `/ai-lab`, `/bank-connections`, `/reconciliation`).
  - `app/models/` — `17` SQLAlchemy ORM models (`users`, `transactions`, `statements`, `payment_sources`, `reports`, `qr_tokens`, `budgets`, `spending_insights`, `assistant_messages`, `revoked_tokens`, `scheduling_configurations`, `scheduled_job_runs`, `bank_connections`, `aa_consents`, `sync_audit_logs`, `reconciliation_matches`, `savings_goals`).
  - `app/parsers/` — Bank-specific and UPI import parsers with balance validation and duplicate guards.
  - `app/ml/` & `app/services/` — Categorizer, forecaster, anomaly insights, reconciliation engine, PDF/QR generators, bank sync service.
  - `alembic/` — Sequential additive migrations `20261208_0001` -> `20261208_0002` -> `20261208_0003`.
- **Frontend (`frontend/src/`):**
  - Six core navigation sections (`Overview`, `Upload Statement`, `Spending Insights`, `Monthly Report`, `QR`, `Auto Scheduling`) + header-accessible `AI Model Lab` and public `/verify/:token` route.
  - Preserves an orange-and-white financial theme with responsive desktop sidebar and mobile drawer layouts.

---

## 7. Local Windows Development Setup

### Prerequisites
- Windows 10/11 with Python 3.12+ and Node.js 20/22+
- Docker Desktop (for isolated PostgreSQL container)

### Setup & Run
```powershell
# 1. Copy example environment files and populate local secrets (never commit .env files)
Copy-Item .env.example .env
Copy-Item backend\.env.example backend\.env
Copy-Item frontend\.env.example frontend\.env

# Generate local SECRET_KEY and DATA_ENCRYPTION_KEY:
python -c "import secrets; print(secrets.token_hex(32))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

# 2. Start development PostgreSQL and apply Alembic migrations
docker compose up -d postgres
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head

# 3. Start FastAPI dev server
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

In a second PowerShell window:
```powershell
cd frontend
npm install
npm run dev
```

- Frontend Dev UI: `http://localhost:5173`
- Backend Swagger (dev only): `http://127.0.0.1:8000/docs`

### Running Tests & Benchmarks
```powershell
# Full backend pytest suite
.\backend\.venv\Scripts\python.exe -m pytest backend\tests -v

# Synthetic ML benchmark (non-PII synthetic data only)
$env:PYTHONPATH = "backend"; .\backend\.venv\Scripts\python.exe -m app.ml.synthetic_benchmark

# Frontend TypeScript check & production build
cd frontend
npm run build
```

---

## 8. Personal Windows PC Docker & Local HTTPS Setup

Production runs cleanly on the personal Windows PC via `docker-compose.prod.yml` + `docker-compose.prod.local-https.override.yml`:
1. Install `mkcert`, trust the local Root CA (`mkcert -install`), issue `certs/fullchain.pem` & `certs/privkey.pem` for `monthlybankqr.home.arpa`, and map `127.0.0.1 monthlybankqr.home.arpa` in Windows `hosts`.
2. Configure `.env` using `.env.production.example` as reference (`APP_BASE_URL=https://monthlybankqr.home.arpa`, `BACKEND_CORS_ORIGINS=https://monthlybankqr.home.arpa`, `BIND_HOST=127.0.0.1`).
3. Start PostgreSQL + Redis, run migrations once, then launch the 5-service stack:
   ```powershell
   docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml up -d postgres redis
   docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml run --rm --no-deps backend alembic upgrade head
   docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml up -d --build
   ```
4. **Operational Automation Scripts (`scripts/`):**
   - `scripts/backup_postgres.py` — Timestamped custom-format `pg_dump`, `pg_restore --list`, SHA-256 verification, 30-day retention outside Docker volumes.
   - `scripts/test_restore_temp_db.py` — Isolated temporary container/volume restore validation.
   - `scripts/monitor_stack.py` — 5-service container check + strict `mkcert` CA HTTPS verification.
   - `scripts/register_daily_backup_task.ps1` & `scripts/register_pc_recovery_tasks.ps1` — Registers Windows Task Scheduler automation (`MonthlyBankQR_Daily_Postgres_Backup`, `MonthlyBankQR_Weekly_Restore_Verify`, `MonthlyBankQR_Stack_Health_Monitor`, `MonthlyBankQR_PC_Boot_Recovery`).

---

## 9. Security & Privacy Features

- **Strict Ownership & Auth:** `bcrypt` (`$2b$12$`) password hashing via `pwdlib`, `HS256` JWTs with `jti` revocation (`revoked_tokens`), and explicit `user_id` ownership/IDOR checks on every user resource.
- **Encryption at Rest:** External provider token fields (`aa_consents.encrypted_token_blob`) are encrypted with `Fernet` (`DATA_ENCRYPTION_KEY`) and validated on startup.
- **Multi-Worker Fail-Closed Rate Limiting:** Redis sliding-window rate limiter on login, registration, statement upload, QR verification, and bank connection endpoints; fails closed (`HTTP 503`) in production if Redis is unavailable.
- **Sanitized Logging:** Automatically redacts JWTs, Bearer headers, passwords, DB URI credentials, UPI VPAs, and 10–19 digit account/card numbers.
- **Network Isolation:** PostgreSQL and Redis expose zero host ports (`internal Docker network only`); Nginx binds strictly to `127.0.0.1:80/443` with `HSTS`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, and `Permissions-Policy`.

---

## 10. Screenshots

*Place sanitized synthetic-data UI screenshots under `docs/screenshots/` before showcasing externally:*

- **Overview Dashboard (Income, Expenses, Charts & Savings Goals):** `![Overview Dashboard](docs/screenshots/overview-placeholder.png)` *(placeholder — capture with synthetic demo data only)*
- **Upload Statement, Bank Connections & Reconciliation Review:** `![Upload Statement & Reconciliation](docs/screenshots/upload-reconciliation-placeholder.png)` *(placeholder)*
- **Spending Insights & AI Financial Assistant:** `![Spending Insights](docs/screenshots/spending-insights-placeholder.png)` *(placeholder)*
- **AI Model Lab (Synthetic Benchmarks & Walk-Forward Evaluation):** `![AI Model Lab](docs/screenshots/ai-model-lab-placeholder.png)` *(placeholder)*
- **Monthly PDF Report & SHA-256 QR Verification:** `![QR Verification](docs/screenshots/qr-verification-placeholder.png)` *(placeholder)*

---

## 11. Current Limitations

- **No Live Account Aggregator Integration:** Account Aggregator (`AA_PROVIDER`) is intentionally unconfigured (`UnconfiguredAAAdapter` returns `HTTP 503` / `Provider Not Configured`); no live RBI FIU/AA bank sync is active.
- **Pending Real-Format Bank & UPI Verification:** Bank parsers (`HDFC`, `SBI`, `ICICI`, `Axis`, `Kotak`, `Generic`) and `PhonePe` / `Google Pay` import parsers are tested with synthetic fixtures only; real-format verification requires genuine redacted official sample statements.
- **Synthetic vs. Real-World ML Metrics:** Published ML accuracy and forecast error numbers reflect small non-PII synthetic test fixtures rather than live production user data.
- **Personal Windows PC Hosting Only:** Configured exclusively for single-host localhost HTTPS (`127.0.0.1` / `https://monthlybankqr.home.arpa`) on the user's Windows PC, not cloud or public-internet multi-tenant hosting.
- **Scanned Image PDFs:** Image-only scanned statements are safely detected and flagged (`ocr_required: true`) rather than parsed because OCR (Tesseract) is not enabled.
- **ML Minimum Data Thresholds:** Per-user categorization requires `>= 15` labeled rows across `>= 2` classes, and walk-forward forecast backtesting requires `>= 4` completed historical months.

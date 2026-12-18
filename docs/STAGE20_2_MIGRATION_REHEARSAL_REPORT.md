# MonthlyBankQR — Stage 20.2 Production Blocker Resolution & Migration Rehearsal Report

**Stage:** 20.2 — Production Blocker Resolution and Migration Rehearsal (Development Verification Only)  
**Date:** 2026-12-09  
**Safety Compliance:** Production PostgreSQL (`monthlybankqr_postgres_prod`) was **not** modified; no production migrations were executed; no deployment was performed; no production backup task was registered; no Docker volumes or existing backup archives were deleted; no secrets are exposed in this report.

---

## 1. Remaining Blockers Reviewed

From Stage 20.1, the following remaining items were addressed or prepared in Stage 20.2:
1. **In-memory single-worker rate limiters** on `/api/v1/qr/verify` and `/api/v1/bank-connections/*` (plus missing limits on AI assistant and PDF report generation endpoints) -> **Resolved via migration to shared Redis limiter**.
2. **Unrehearsed schema upgrade path** from the 12-table production baseline (`monthlybankqr_postgres_prod`) to `20261208_0003` -> **Rehearsed end-to-end on an isolated ephemeral database**.
3. **Host daily backup scheduler procedure**, **domain/HTTPS checklist**, and **real-world bank/UPI parser verification plan** -> **Documented and verified below without altering production infrastructure**.

---

## 2. Rate-Limiting Improvements

All remaining API rate limiters were consolidated onto `backend/app/core/rate_limit.py` (`enforce_rate_limit` + `get_client_ip`) using Redis sorted-set sliding windows (`rl:<scope>:<identifier>`) with fail-closed HTTP `503` behavior in `production` if Redis is unavailable/unconfigured and thread-safe in-memory fallback in non-production environments:

| Endpoint | File | Scope Key | Limit |
|---|---|---|---|
| `GET /api/v1/qr/verify/{token}` | `backend/app/api/v1/qr.py` | Client IP (`qr_verify`) | 30 req / 60s |
| `/api/v1/bank-connections/*` user actions | `backend/app/api/v1/bank_connections.py` | Authenticated `user.id` (`bc_user`) | 20 req / 60s |
| `POST /api/v1/bank-connections/webhook/{provider}` | `backend/app/api/v1/bank_connections.py` | `provider:client_ip` (`bc_webhook`) | 60 req / 60s |
| `POST /api/v1/assistant/ask` | `backend/app/api/v1/assistant.py` | Authenticated `user.id` (`assistant_ask`) | 30 req / 60s |
| `POST /api/v1/reports/generate` & `/{id}/regenerate` | `backend/app/api/v1/reports.py` | Authenticated `user.id` (`report_generate`) | 15 req / 60s |
| `POST /api/v1/auth/login` (Stage 20.1) | `backend/app/api/v1/auth.py` | Client IP (`auth_login`) | 15 req / 60s |
| `POST /api/v1/auth/register` (Stage 20.1) | `backend/app/api/v1/auth.py` | Client IP (`auth_register`) | 10 req / 60s |
| `POST /api/v1/statements/upload` (Stage 20.1) | `backend/app/api/v1/statements.py` | Authenticated `user.id` (`statement_upload`) | 20 req / 60s |

- Added `ScopedRateLimitShim` in `backend/app/core/rate_limit.py` so existing Stage 11 / 15B / 15D test resets continue working without duplicating rate-limit logic.
- Added [test_stage20_2_rate_limiting.py](../backend/tests/test_stage20_2_rate_limiting.py) verifying shared Redis enforcement across workers, production HTTP `503` fail-closed handling on `/qr/verify`, and HTTP `429` enforcement on `/assistant/ask` and `/reports/generate`.

---

## 3. Database Migration Rehearsal Details

Rehearsal ran inside an isolated ephemeral `--rm` `postgres:16-alpine` container (`monthlybankqr_rehearsal_pg_stage20_2`, port `5439`, database `rehearsal_db`, removed on exit), never connecting to `monthlybankqr_postgres_prod` or `monthlybankqr_postgres_dev`.
The rehearsal DB was initialized by restoring the verified baseline archive `backups/postgres/monthlybankqr_20261208_161037.dump` (`--no-owner --no-privileges`), reproducing the exact 12-table pre-Stage 15A schema and representative rows.

### Execution Sequence
1. Verified baseline: `12` tables, `transactions` = `26` columns, `alembic_version` absent.
2. Executed `alembic upgrade 20261208_0001` -> succeeded.
3. Executed `alembic upgrade 20261208_0002` -> succeeded.
4. Executed `alembic upgrade 20261208_0003` -> succeeded (`alembic_version = 20261208_0003`).
5. Verified SQLAlchemy ORM read compatibility (`User`, `Transaction`, `BankConnection`, `SavingsGoal`).
6. Tested rollback: `alembic downgrade base` -> succeeded (reverted added tables/columns while preserving all 12 baseline tables and exact row counts, leaving `alembic_version` empty).
7. Re-ran `alembic upgrade head` -> cleanly returned to `18` tables at `20261208_0003`.

---

## 4. Before / After Database Validation

| Table | Before Count | After Upgrade (`0003`) | After Rollback (`base`) | After Re-Upgrade (`head`) |
|---|---:|---:|---:|---:|
| `users` | 10 | 10 | 10 | 10 |
| `transactions` | 17 | 17 | 17 | 17 |
| `assistant_messages` | 4 | 4 | 4 | 4 |
| `qr_tokens` | 3 | 3 | 3 | 3 |
| `reports` | 2 | 2 | 2 | 2 |
| `budgets` | 1 | 1 | 1 | 1 |
| `spending_insights` | 1 | 1 | 1 | 1 |
| `statements` | 1 | 1 | 1 | 1 |
| `payment_sources` | 0 | 0 | 0 | 0 |
| `revoked_tokens` | 0 | 0 | 0 | 0 |
| `scheduled_job_runs` | 0 | 0 | 0 | 0 |
| `scheduling_configurations` | 0 | 0 | 0 | 0 |
| `bank_connections` *(new)* | — | 0 | *(dropped)* | 0 |
| `aa_consents` *(new)* | — | 0 | *(dropped)* | 0 |
| `sync_audit_logs` *(new)* | — | 0 | *(dropped)* | 0 |
| `reconciliation_matches` *(new)* | — | 0 | *(dropped)* | 0 |
| `savings_goals` *(new)* | — | 0 | *(dropped)* | 0 |
| `alembic_version` *(new)* | — | 1 | 0 | 1 |
| **Total Tables** | **12** | **18** | **13** | **18** |

- `transactions` columns expanded cleanly from **26** to **29** (`source_origin`, `external_txn_id`, `is_reconciled_duplicate`), with **0** backfill anomalies (`source_origin = 'statement_upload'`, `is_reconciled_duplicate = false` on all 17 existing rows).
- Constraints & indexes verified via SQLAlchemy inspector:
  - `bank_connections`: FKs=2, Indexes=4, Check=1, Unique=1
  - `aa_consents`: FKs=2, Indexes=7, Check=1, Unique=2
  - `sync_audit_logs`: FKs=2, Indexes=3, Check=2, Unique=0
  - `reconciliation_matches`: FKs=3, Indexes=5, Check=2, Unique=1
  - `savings_goals`: FKs=1, Indexes=1, Check=2, Unique=0

---

## 5. Backup Scheduler Status

- **Script Reviewed:** `scripts/backup_postgres.py`, `scripts/test_restore_temp_db.py`, `scripts/register_daily_backup_task.ps1`.
- **Verified Design Controls:** Daily `02:00` schedule trigger (`New-ScheduledTaskTrigger -Daily -At 02:00`), output stored outside Docker DB volume at `backups/postgres/monthlybankqr_<timestamp>.dump`, archive integrity check (`pg_restore --list`), `.sha256` sidecar generation, `30`-day pruning retention, structured `[SUCCESS]`/`[FAILURE]` logs in `backups/logs/backup.log`, and isolated temporary restore validation (`--network none`).
- **Status:** **Not registered** in Windows Task Scheduler yet (awaiting deployment approval); existing backups untouched.
- **Safe Registration Procedure (For Approved Maintenance Window):**
  1. Confirm `.env` contains valid non-secret DB targeting settings (`POSTGRES_USER`, `POSTGRES_DB`, `APP_BASE_URL`).
  2. Run `powershell -ExecutionPolicy Bypass -File scripts/register_daily_backup_task.ps1` from an elevated/authorized host session.
  3. Trigger an immediate dry verification run of `scripts/backup_postgres.py` + `scripts/test_restore_temp_db.py` and copy `.dump` + `.sha256` to off-site encrypted storage.

---

## 6. HTTPS Readiness

- **Status:** **Template Prepared — HTTPS NOT ACTIVE.**
- Reviewed [nginx.prod.ssl.conf.template](../frontend/nginx.prod.ssl.conf.template) (`YOUR_DOMAIN_HERE` and placeholder certificate paths only).
- **HTTPS Cutover Checklist:**
  - [ ] Provision real production domain name and DNS `A`/`AAAA` records pointing to the host/load balancer.
  - [ ] Provision valid TLS 1.2/1.3 certificates (e.g., Let's Encrypt Certbot or cloud ACM/ALB).
  - [ ] Replace `YOUR_DOMAIN_HERE` and cert paths in `nginx.prod.ssl.conf.template` and mount it as Nginx config exposing `443:443` + `80:80` redirect (`return 301 https://$host$request_uri;`).
  - [ ] Verify HSTS (`Strict-Transport-Security`), `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, and `Permissions-Policy`.
  - [ ] Set `APP_BASE_URL=https://<real-domain>` and `BACKEND_CORS_ORIGINS=https://<real-domain>`.
  - [ ] Confirm `uvicorn --proxy-headers --forwarded-allow-ips "*"` receives `X-Real-IP` / `X-Forwarded-For` / `X-Forwarded-Proto https` from Nginx.
  - [ ] Note on Cookies: Application currently uses Authorization Bearer JWTs (no auth cookies set yet); if migrating to cookie auth later, enforce `HttpOnly; Secure; SameSite=Lax`.

---

## 7. Real-World Bank & UPI Parser Verification Plan

Inspected `backend/app/services/statement_strategies.py`, `phonepe_parser.py`, `gpay_parser.py`, and `statement_validator.py`:

| Parser Strategy | Format Scope | Synthetic Tests | Real Official Format Verified (`real_format_verified`) | Verification Checklist (Requires Genuine Official User Samples) |
|---|---|---|---|---|
| `hdfc_bank` | CSV / XLSX / XLS / PDF | Passed (synthetic fixtures) | **False (Pending)** | Verify official NetBanking CSV/XLS headers (`Narration`, `Withdrawal Amt.`, `Deposit Amt.`, `Closing Balance`), multi-line PDF narration wraps, and opening/closing balance check. |
| `sbi_bank` | CSV / XLSX / XLS / PDF | Passed (synthetic fixtures) | **False (Pending)** | Verify YONO/Onlinesbi header variants (`Txn Date`, `Ref No./Cheque No.`), comma-formatted INR amounts, and balance continuity. |
| `icici_bank` | CSV / XLSX / XLS / PDF | Passed (synthetic fixtures) | **False (Pending)** | Verify trailing-space headers (`Withdrawal Amount (INR )`, `Balance (INR )`) and multi-page PDF table extraction. |
| `axis_bank` | CSV / XLSX / XLS / PDF | Passed (synthetic fixtures) | **False (Pending)** | Verify `Tran Date`, `Particulars`, `DR`/`CR`, `BAL`, and `CHQNO` columns across Axis PDF/CSV exports. |
| `kotak_bank` | CSV / XLSX / XLS / PDF | Passed (synthetic fixtures) | **False (Pending)** | Verify `Dr / Cr` indicator column normalization and date formats (`DD-MM-YYYY` / `DD MMM YYYY`). |
| `generic_bank` | CSV / XLSX / XLS / PDF | Passed (synthetic fixtures) | **False (Pending)** | Validate fallback mapping, missing opening balance graceful reporting, and malformed row rejection. |
| `phonepe_export` | CSV / XLSX / PDF | Passed (synthetic fixtures) | **False (Pending)** | Verify official PhonePe statement headers (`Transaction Details`, `UTR No.`, `Paid by`), failed/pending status skipping, and UPI reconciliation matching. |
| `gpay_export` | CSV / XLSX / PDF | Passed (synthetic fixtures) | **False (Pending)** | Verify official Google Pay activity export columns (`Time`, `Transaction ID`, `Status`), failed transaction filtering, and bank-to-UPI dedup linkage. |

---

## 8. Security & Regression Test Results

| Verification Check | Observed Result |
|---|---|
| Full Backend Pytest Suite (`pytest backend\tests -v`, `PYTHONPATH=backend`) | **78 passed, 1 warning in 66.85s** (exit `0`) — includes Stages 1–18, cross-user IDOR tests, Fernet encryption tests, Stage 20.1 (`4` tests) and Stage 20.2 (`2` tests) |
| Isolated Migration Rehearsal (`rehearse_migration.py`) | **Passed** (exit `0`): `12` tables -> `18` tables (`20261208_0001`–`0003`), `0` data loss, `0` backfill anomalies, `downgrade base` & re-`upgrade head` succeeded |
| Frontend TypeScript + Vite Build (`npm run build`) | **Passed** (exit `0`, `2015` modules, `dist/assets/index-CVALaDrd.js 864.15 kB`) |
| Backend Docker Build (`monthlybankqr-backend:stage20_2`) | **Passed** (exit `0`) |
| Frontend Docker Build (`monthlybankqr-frontend:stage20_2`) | **Passed** (exit `0`) |
| Docker Compose Config Validation (`docker compose -f docker-compose.prod.yml config --quiet`) | **Passed** (exit `0`) |
| Nginx Syntax Validation (`nginx -t` with `--add-host=backend:127.0.0.1`) | **Passed** (exit `0`) |

---

## 9. Remaining Risks & Classification

- **Critical:**
  1. Production PostgreSQL (`monthlybankqr_postgres_prod`) remains on the pre-Stage 15A 12-table baseline until the approved migration window executes `alembic upgrade head`.
  2. Production domain DNS, TLS certificates, and active HTTPS Nginx configuration (`443`) are not yet provisioned (HTTPS is **not active**).
- **High:**
  3. Real-world Indian bank (`HDFC`, `SBI`, `ICICI`, `Axis`, `Kotak`), PhonePe, and Google Pay statement exports remain **pending real official samples** (`real_format_verified = False`).
  4. Account Aggregator provider remains unconfigured (`Provider Not Configured`, HTTP 503).
  5. Daily host backup scheduled task (`MonthlyBankQR_Daily_Postgres_Backup`) is prepared but not registered, and off-site backup copy is not configured.
- **Medium:**
  6. Production `--forwarded-allow-ips "*"` trusts upstream Docker/proxy headers and relies on backend port `8000` staying internal-only (not host-exposed, verified in `docker-compose.prod.yml`).
  7. Docker container log rotation (`max-size`/`max-file`) and `HttpOnly` cookie auth migration (currently JSON Bearer JWT) remain open hardening enhancements.
- **Low:**
  8. Minor mobile header text truncation at `375px` viewport width.

---

## 10. Production Deployment Checklist (Pending Approval)

1. Provision domain DNS + TLS 1.2/1.3 certificates and configure `nginx.prod.ssl.conf.template` with real domain/cert paths.
2. Populate production host `.env` with strong `SECRET_KEY`, `DATA_ENCRYPTION_KEY`, `POSTGRES_PASSWORD`, `APP_BASE_URL=https://...`, and `BACKEND_CORS_ORIGINS=https://...`.
3. Capture fresh pre-migration backup (`scripts/backup_postgres.py`) and verify restore (`scripts/test_restore_temp_db.py`).
4. Rebuild/start production stack (`docker compose -f docker-compose.prod.yml up -d --build`) including `redis` service.
5. Run `alembic upgrade head` (`20261208_0001 -> 20261208_0002 -> 20261208_0003`) inside production backend container during maintenance window.
6. Verify `alembic current == 20261208_0003 (head)`, `18` tables, `29` `transactions` columns, HTTPS `/api/v1/health`, and `scripts/monitor_stack.py`.
7. Register daily backup task (`scripts/register_daily_backup_task.ps1`) and schedule stack monitoring with alert webhook.

**Stage 20.2 stopped here as instructed; waiting for approval before any production actions.**

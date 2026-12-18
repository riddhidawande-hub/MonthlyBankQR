# MonthlyBankQR — Stage 20.3 Final Production Readiness & Go/No-Go Report

**Stage:** 20.3 — Final Production Readiness and Go/No-Go Audit (Audit Only)  
**Date:** 2026-12-09  
**Consolidated Basis:** [STAGE20_PRODUCTION_READINESS_REPORT.md](./STAGE20_PRODUCTION_READINESS_REPORT.md), [STAGE20_1_REMEDIATION_REPORT.md](./STAGE20_1_REMEDIATION_REPORT.md), [STAGE20_2_MIGRATION_REHEARSAL_REPORT.md](./STAGE20_2_MIGRATION_REHEARSAL_REPORT.md), and fresh verification runs.  
**Safety Compliance:** Production PostgreSQL (`monthlybankqr_postgres_prod`) was **not** modified; no production migrations were applied; no deployment was executed; no production backup task was registered; no Docker volumes were deleted; no secrets are printed in this report.

---

## FINAL RELEASE DECISION

**`NO-GO: More work required.`**

While the **codebase, container definitions, shared Redis rate limiting, test suite (`78/78` passing), and isolated migration rehearsal (`0001 -> 0003`) are engineering-complete**, three **Critical** external/operational prerequisites remain unexecuted outside development:
1. Real production domain, DNS records, and valid TLS 1.2/1.3 certificates for active HTTPS termination (`frontend/nginx.conf` is still HTTP `:80`, and `.env` has no real HTTPS `APP_BASE_URL`).
2. Approved production maintenance window to capture a fresh pre-migration backup, run `alembic upgrade head` (`20261208_0001 -> 20261208_0003`) against `monthlybankqr_postgres_prod`, and deploy the updated images (including `redis`).
3. Host-level operational activation (`scripts/register_daily_backup_task.ps1` + off-site backup sync).

---

## 1. Overall Readiness

| Domain | Engineering / Code Readiness | Live Production Cutover Readiness | Status |
|---|---|---|---|
| Application Code & APIs | Complete (`78/78` tests passing) | Ready after image build/deploy + DB migration | Ready in Dev |
| Infrastructure & Compose | Complete (`docker-compose.prod.yml`, Redis, healthchecks) | Pending redeploy with updated images & HTTPS env | Pending Cutover |
| Database Schema | Complete & rehearsed (`20261208_0001`–`0003`) | **Prod DB still at 12-table pre-Stage 15A baseline** | **Critical Blocker** |
| Domain & HTTPS | Template prepared (`nginx.prod.ssl.conf.template`) | **No real domain / DNS / TLS certs provisioned** | **Critical Blocker** |
| Security Controls | Hardened (JWT, bcrypt, Fernet, Redis rate limits, headers) | Pending Redis container deploy + HTTPS | Hardened in Dev |
| Backup & Restore | Tooling verified (SHA-256 + isolated restore tested) | Scheduled task not registered; local-only backups | **High Blocker** |
| Financial Data & Parsers | Statement upload/validation/reconcile/QR tested synthetically | Real bank/UPI exports & AA provider unverified | **High Limitation** |

---

## 2. Infrastructure Status

Verified against `docker-compose.prod.yml`, `backend/Dockerfile`, `frontend/Dockerfile.prod`, `frontend/nginx.conf`, and live `docker ps` / `docker volume ls`:
- **Database Isolation:** Development (`monthlybankqr_postgres_dev` on `5435`, volume `monthlybankqr_postgres_dev_data`) and production (`monthlybankqr_postgres_prod`, internal `5432` only, volume `monthlybankqr_postgres_data`) remain completely isolated.
- **Persistent Volumes:** Production volumes intact (`monthlybankqr_postgres_data`, `monthlybankqr_backend_uploads`, `monthlybankqr_backend_reports`, `monthlybankqr_backend_qr`, `monthlybankqr_backend_models`).
- **Remediated Compose / Docker Definitions:**
  - `docker-compose.prod.yml` defines internal `redis` (`redis:7-alpine`), passes `DATA_ENCRYPTION_KEY`, `AA_PROVIDER`, `AA_WEBHOOK_SECRET`, and `REDIS_URL` to both `backend` and `scheduler`, configures `--proxy-headers --forwarded-allow-ips "*"` on `uvicorn`, and adds `frontend` `HEALTHCHECK` (`/nginx-health`).
  - `backend/Dockerfile` bundles `alembic.ini`, `alembic/`, and `redis>=5.2.0`.
  - **Important Note:** Currently running `monthlybankqr_*_prod` containers (started before Stage 20.1/20.2 edits) have not yet been rebuilt/restarted and therefore await the approved deployment window.

---

## 3. Database Migration Status & Production Migration Runbook

- **Current State:**
  - `monthlybankqr_postgres_prod`: **12 tables**, **no `alembic_version`**, `transactions` = **26 columns**.
  - `monthlybankqr_postgres_dev` & codebase: **`20261208_0003 (head)`**, **18 tables**, `transactions` = **29 columns**.
- **Rehearsal Outcome (`STAGE20_2_MIGRATION_REHEARSAL_REPORT.md`):**
  - Rehearsed `20261208_0001 -> 20261208_0002 -> 20261208_0003` on an isolated ephemeral restore of `monthlybankqr_20261208_161037.dump`.
  - All 12 baseline tables retained identical row counts (`users=10`, `transactions=17`, etc.), `transactions` expanded cleanly to 29 columns with `0` backfill anomalies, all FKs/indexes/constraints verified, and `downgrade base` + re-`upgrade head` succeeded without data loss.

### Production Migration Runbook (Do Not Execute Without Approval)
1. **Pre-Migration Checks:**
   - Announce maintenance window and stop/drain external traffic at the reverse proxy.
   - Verify `docker inspect` shows `monthlybankqr_postgres_prod` is healthy and confirm `alembic_version` does not exist yet (`12` baseline tables).
2. **Mandatory Pre-Migration Backup:**
   - Run `python scripts/backup_postgres.py --compose-file docker-compose.prod.yml`.
   - Verify `.dump.sha256` matches and validate the dump in an isolated ephemeral database via `python scripts/test_restore_temp_db.py`.
3. **Deploy Updated Backend & Execute Migrations:**
   - Pull/build updated production images (`docker compose -f docker-compose.prod.yml up -d --build postgres redis`) and run migrations in exact order:
     `docker compose -f docker-compose.prod.yml run --rm backend alembic upgrade head`
   - Sequential chain applied: `20261208_0001` (bank/AA/reconciliation tables + `transactions` columns) -> `20261208_0002` (auto-sync columns) -> `20261208_0003` (`savings_goals` table).
4. **Post-Migration Verification:**
   - Confirm `alembic current` prints `20261208_0003 (head)`.
   - Verify `18` tables exist, `transactions` has `29` columns, pre-existing row counts match pre-migration counts, and `GET /api/v1/health` reports `database_connected: true`.
5. **Rollback Limitations:**
   - `alembic downgrade base` removes `bank_connections`, `aa_consents`, `sync_audit_logs`, `reconciliation_matches`, `savings_goals`, and the 3 `transactions` columns. Any new data written to Stage 15A–18 tables after cutover would be lost on downgrade; restore from the pre-migration `pg_dump` if full point-in-time recovery is required.

---

## 4. Security Status

- **Authentication & Passwords:** `bcrypt` via `pwdlib`; `HS256` JWTs with `sub`, `jti`, `exp`, `iat`, and server-side revocation (`revoked_tokens`).
- **Authorization & IDOR Protection:** `ensure_resource_owner` and user-scoped SQL queries verified by Stage 1–18 IDOR tests.
- **Shared Redis Rate Limiting:** Consolidated onto `backend/app/core/rate_limit.py` across `/auth/login` (`15/60s` IP), `/auth/register` (`10/60s` IP), `/statements/upload` (`20/60s` user), `/qr/verify/{token}` (`30/60s` IP), `/bank-connections/*` (`20/60s` user, `60/60s` webhook), `/assistant/ask` (`30/60s` user), and `/reports/generate` & `/regenerate` (`15/60s` user), failing closed (`503`) in `production` if Redis is unavailable/unconfigured.
- **Encryption & Secrets:** Fernet encryption (`AES-128-CBC + HMAC-SHA256`) enforced at startup (`main.py` and `worker.py`) in `production` mode or when `AA_PROVIDER` is configured. `.env` files are gitignored; zero secrets exposed in logs or reports (`SensitiveDataFilter`).
- **File Uploads:** 10 MB size cap, extension whitelist (`.pdf`, `.csv`, `.xlsx`, `.xls`), and magic-byte header verification (`%PDF`, `PK`, `\xd0\xcf\x11\xe0`).
- **Remaining Medium Gaps:** Auth JWTs use JSON Bearer tokens rather than `HttpOnly; Secure` cookies; Docker log rotation limits (`max-size`/`max-file`) are not yet configured in `docker-compose.prod.yml`.

---

## 5. Backup Readiness

- **Script & Verification:** `scripts/backup_postgres.py` (`pg_dump -Fc --no-owner --no-privileges`, `pg_restore --list`, `.sha256` sidecar, `30`-day retention) and `scripts/test_restore_temp_db.py` (isolated `--rm --network none` restore check) verified on `backups/postgres/monthlybankqr_20261208_161037.dump`.
- **Scheduled Task Configuration (Not Yet Registered):**
  - Script: `scripts/register_daily_backup_task.ps1`
  - Task Name: `MonthlyBankQR_Daily_Postgres_Backup`, daily at `02:00`
  - Output Directory: `backups/postgres/` (outside Docker DB volume)
  - Logs & Notifications: `[SUCCESS]`/`[FAILURE]` written to `backups/logs/backup.log`; **Gap (High):** failure alerting webhook/email is not yet wired into `backup_postgres.py` (only `scripts/monitor_stack.py` supports `ALERT_WEBHOOK_URL`), and backups lack automated off-site cloud replication.

---

## 6. HTTPS Readiness

- **Current Status:** **NOT ACTIVE** (Nginx serves HTTP `:80`; `.env` lacks real HTTPS `APP_BASE_URL`).
- **Requires External Ownership / Provisioning:**
  - [ ] Real registered domain name and DNS `A`/`AAAA` records.
  - [ ] Trusted TLS 1.2/1.3 certificates (Let's Encrypt / managed cloud TLS).
  - [ ] Update `frontend/nginx.prod.ssl.conf.template` (`YOUR_DOMAIN_HERE` + cert paths), enable `443:443` + `80 -> 443` redirect, and confirm HSTS + security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`).
  - [ ] Set matching `APP_BASE_URL=https://<real-domain>` and `BACKEND_CORS_ORIGINS=https://<real-domain>` in `.env`.
  - [ ] Verify trusted proxy forwarding (`X-Real-IP`, `X-Forwarded-For`, `X-Forwarded-Proto https`) with `uvicorn --proxy-headers`, and set `HttpOnly; Secure; SameSite=Lax` if cookie auth is adopted later.

---

## 7. Financial Data Readiness

The application operates cleanly using **uploaded bank/UPI statements without requiring Account Aggregator**:
- **CSV / Excel (`.xlsx`, `.xls`) / PDF Imports:** Verified end-to-end with size/extension/magic-byte checks, scanned PDF (`ocr_required`) detection, balance continuity verification, duplicate hash prevention (`compute_dedup_hash`), bank-to-UPI reconciliation, Monthly Report Lab PDF generation, and SHA-256 QR verification (`/api/v1/qr/verify/{token}`).
- **Parser Format Labeling Status:** All 8 parser strategies (`hdfc_bank`, `sbi_bank`, `icici_bank`, `axis_bank`, `kotak_bank`, `generic_bank`, `phonepe_export`, `gpay_export`) explicitly carry `real_format_verified = False` — **synthetic-tested only; genuine official bank/UPI sample verification remains pending**.
- **Account Aggregator Integration:** Intentionally disabled (`Provider Not Configured`, HTTP `503`) until licensed AA credentials are supplied.

---

## 8. Final Regression Test Results (Observed)

| Check | Command / Scope | Observed Result |
|---|---|---|
| Full Backend Suite | `pytest backend\tests -v` (`PYTHONPATH=backend`) | **78 passed, 1 warning in 69.59s** (exit `0`) |
| Frontend Build | `npm run build` (`tsc -b && vite build`) | **Passed** (exit `0`, 2015 modules, `dist/assets/index-CVALaDrd.js 864.15 kB`) |
| Backend Docker Build | `docker build -t monthlybankqr-backend:stage20_3 ./backend` | **Passed** (exit `0`) |
| Frontend Docker Build | `docker build -f ./frontend/Dockerfile.prod -t monthlybankqr-frontend:stage20_3 ./frontend` | **Passed** (exit `0`) |
| Migration History in Image | `docker run --rm monthlybankqr-backend:stage20_3 alembic history` | **Passed** (exit `0`, `20261208_0001 -> 20261208_0002 -> 20261208_0003 (head)`) |
| Dev DB Alembic Revision | `alembic current` against `monthlybankqr_postgres_dev` | **Passed** (`20261208_0003 (head)`) |
| Docker Compose Validation | `docker compose -f docker-compose.prod.yml config --quiet` | **Passed** (exit `0`) |
| Nginx Syntax Validation | `docker run --rm --add-host=backend:127.0.0.1 monthlybankqr-frontend:stage20_3 nginx -t` | **Passed** (exit `0`) |

---

## 9. Critical Blockers (Preventing Immediate GO)

1. **Production Database Schema Migration Pending (`monthlybankqr_postgres_prod`):** Still at 12-table baseline; requires approved maintenance window backup + `alembic upgrade head`.
2. **Real Domain, DNS & TLS Certificates Not Provisioned:** HTTPS is inactive; `.env` lacks a real `https://` `APP_BASE_URL` and `BACKEND_CORS_ORIGINS`.
3. **Production Containers Not Yet Redeployed:** Live `monthlybankqr_*_prod` containers still reflect pre-Stage 20.1 build without `redis` or updated code.

## 10. High Priority Blockers & Risks

4. **Host Daily Backup Task Not Registered & Offsite Backup Missing:** `MonthlyBankQR_Daily_Postgres_Backup` awaits host registration; off-site backup sync and backup failure webhook alerting are absent.
5. **Real-World Bank & UPI Formats Unverified:** `hdfc_bank`, `sbi_bank`, `icici_bank`, `axis_bank`, `kotak_bank`, `generic_bank`, `phonepe_export`, and `gpay_export` require official real sample verification (`real_format_verified = False`).
6. **Account Aggregator Unconfigured:** Live bank auto-sync returns HTTP `503` until real AA provider keys are configured.

---

## 11. Deployment Checklist (Once Approved for Maintenance Window)

- [ ] Provision production domain, DNS records, and valid TLS 1.2/1.3 certificates.
- [ ] Populate `.env` with strong `SECRET_KEY`, `DATA_ENCRYPTION_KEY`, `POSTGRES_PASSWORD`, `APP_BASE_URL=https://<domain>`, and `BACKEND_CORS_ORIGINS=https://<domain>`.
- [ ] Activate `frontend/nginx.prod.ssl.conf.template` with real domain/certificate paths.
- [ ] Run pre-migration backup (`scripts/backup_postgres.py`) and verify isolated restore (`scripts/test_restore_temp_db.py`).
- [ ] Start updated production services (`docker compose -f docker-compose.prod.yml up -d --build`) and run `alembic upgrade head`.
- [ ] Verify `alembic current == 20261208_0003 (head)`, HTTPS `/api/v1/health`, login/upload/report/QR smoke tests, and `scripts/monitor_stack.py`.
- [ ] Register daily backup task (`scripts/register_daily_backup_task.ps1`), enable off-site backup sync, and schedule stack monitoring with `ALERT_WEBHOOK_URL`.

## 12. Rollback Plan

1. **Revert Containers:** Roll back to previous known-good backend/frontend images and compose configuration (`docker compose -f docker-compose.prod.yml up -d`).
2. **Revert Database:** Restore the verified pre-migration `pg_dump` backup (`pg_restore`) into PostgreSQL, or (only if zero post-migration Stage 15A+ data must be retained) execute `alembic downgrade base`.
3. **Verify Integrity:** Confirm `GET /api/v1/health`, baseline row counts (`users`, `transactions`, `reports`, `qr_tokens`), and error-free container logs.

---

**Stage 20.3 audit complete (`NO-GO: More work required.`). Stopped here and awaiting explicit user approval before any production changes.**

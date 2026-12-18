# MonthlyBankQR — Stage 20 Production Readiness Audit & Deployment Preparation Report

**Stage:** 20 — Production Readiness Audit and Deployment Preparation (Audit & Preparation Only)  
**Date:** 2026-12-08  
**Scope:** Infrastructure, Alembic database migrations, security controls, backup/restore verification, domain/HTTPS/reverse-proxy configuration, and monitoring.  
**Safety Compliance:** Production PostgreSQL (`monthlybankqr_postgres_prod`) was **not** modified; no migrations were applied to production; no Docker volumes were deleted; no secrets or keys are printed in this report.

---

## 1. Infrastructure Audit

### 1.1 Containers, Images, Ports, Health Checks, and Restart Policies
Inspected `docker-compose.yml`, `docker-compose.prod.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/Dockerfile.prod`, `frontend/nginx.conf`, and live `docker ps` / `docker volume ls` / `docker network ls` state:

| Component | Dev / Local | Production (`docker-compose.prod.yml`) | Health Check | Restart Policy | Notes |
|---|---|---|---|---|---|
| PostgreSQL (Dev) | `monthlybankqr_postgres_dev` (`postgres:16-alpine`), host port `5435->5432` | — | `pg_isready` | — | Isolated volume `monthlybankqr_postgres_dev_data` |
| PostgreSQL (Prod) | — | `monthlybankqr_postgres_prod` (`postgres:16-alpine`), internal `5432/tcp` only | `pg_isready` (`10s` interval, `5` retries) | `unless-stopped` | Isolated volume `monthlybankqr_postgres_data`; not exposed on host |
| Backend API | Local `uvicorn` / `docker-compose.yml` (`8000:8000`) | `monthlybankqr_backend_prod` (`uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2`), internal `8000/tcp` | `urllib.request` to `/api/v1/health` (`30s` interval) | `unless-stopped` | `SCHEDULER_ENABLED="false"`, `DEBUG="false"` |
| Scheduler Worker | — | `monthlybankqr_scheduler_prod` (`python -m app.worker`), `SCHEDULER_ENABLED="true"` | `/proc/*/cmdline` check for `app.worker` (`30s` interval) | `unless-stopped` | Shares `backend_uploads`, `backend_reports`, `backend_qr`, `backend_models` volumes |
| Frontend / Proxy | Vite dev server (`5173`) | `monthlybankqr_frontend_prod` (`nginx:1.27-alpine`), host port `80:80` | **None configured** | `unless-stopped` | Serves SPA and proxies `/api/` to `http://backend:8000` |

### 1.2 Environment Isolation
- Development (`monthlybankqr_postgres_dev`, `monthlybankqr_postgres_dev_data`, host port `5435`) and production (`monthlybankqr_postgres_prod`, `monthlybankqr_postgres_data`, internal-only `5432`) use separate containers and separate persistent Docker volumes.
- `monthlybankqr_backend_prod`, `monthlybankqr_scheduler_prod`, `monthlybankqr_postgres_prod`, and `monthlybankqr_frontend_prod` communicate over `monthlybankqr_default` bridge network.

### 1.3 Infrastructure Gaps Identified
- **Critical:** `docker-compose.prod.yml` does **not** pass `DATA_ENCRYPTION_KEY`, `AA_PROVIDER`, or `AA_WEBHOOK_SECRET` to `backend` or `scheduler`.
- **High:** `backend/Dockerfile` copies only `app ./app` and omits `alembic/` and `alembic.ini`, preventing `alembic upgrade head` from running inside the built backend container.
- **High:** `frontend/Dockerfile.prod` and `docker-compose.prod.yml` expose only plain HTTP (`80:80`) with no TLS termination (`443`) and no container `HEALTHCHECK` on `monthlybankqr_frontend_prod`.
- **Medium:** `monthlybankqr_backend_prod` runs `--workers 2`, which creates two separate in-memory sliding-window rate-limiter buckets (`qr.py`, `bank_connections.py`) and does not pass `--proxy-headers` / `--forwarded-allow-ips`.

---

## 2. Database Migration Review

### 2.1 Live Schema Comparison (Read-Only)
- **Production (`monthlybankqr_postgres_prod`):** **12 tables**, **no `alembic_version` table**, `transactions` has **26 columns** (pre-Stage 15A schema).
- **Development (`monthlybankqr_postgres_dev`):** **18 tables**, `alembic_version` at **`20261208_0003`**, `transactions` has **29 columns**.

### 2.2 Pending Production Migrations

| Revision | Down Revision | Tables Created / Modified | Columns Added | Constraints & Indexes | Data Preservation & Rollback Notes |
|---|---|---|---|---|---|
| `20261208_0001` | `None` (base) | Creates `bank_connections`, `aa_consents`, `sync_audit_logs`, `reconciliation_matches`; modifies `transactions` | `transactions`: `source_origin` (`VARCHAR(40)`, NOT NULL, default `'statement_upload'`), `external_txn_id` (`VARCHAR(120)`, nullable), `is_reconciled_duplicate` (`BOOLEAN`, NOT NULL, default `false`) | FKs to `users.id` (`CASCADE`), `payment_sources.id` (`SET NULL`), `bank_connections.id` (`CASCADE`), `transactions.id` (`CASCADE`); status/trigger `CHECK` constraints; `uq_bank_conn_user_provider_fip_acct`, `uq_aa_consents_consent_handle`, `uq_aa_consents_consent_id`, `uq_reconciliation_pair`; indexes on `user_id`, `status`, `provider`, `connection_id`, `source_origin`, `external_txn_id`, `is_reconciled_duplicate` | Additive-only and idempotent (`inspector.get_table_names()` / `get_columns()` guards). Existing `transactions` rows automatically receive `source_origin='statement_upload'` and `is_reconciled_duplicate=false`. `downgrade()` drops added indexes/columns and the 4 new tables (destructive if Stage 15A+ data exists). |
| `20261208_0002` | `20261208_0001` | Modifies `bank_connections`, `sync_audit_logs` | `bank_connections`: `next_sync_at`, `last_sync_status`, `is_sync_paused` (default `false`), `retry_count` (default `0`); `sync_audit_logs`: `failed_count` (default `0`), `error_category`, `retry_count` (default `0`) | Inherits table FKs/indexes from `20261208_0001` | Depends on `20261208_0001`. Additive-only with safe defaults. `downgrade()` drops the 7 added columns. |
| `20261208_0003` | `20261208_0002` | Creates `savings_goals` | `id`, `user_id`, `title`, `target_amount` (`NUMERIC(14,2)`), `saved_amount` (`NUMERIC(14,2)`, default `0.00`), `target_date`, `notes`, `created_at`, `updated_at` | FK `user_id -> users.id` (`CASCADE`); `ck_savings_goals_target_positive`, `ck_savings_goals_saved_non_negative`; `ix_savings_goals_user_id` | Depends on `20261208_0002`. Additive-only. `downgrade()` drops `savings_goals`. |

### 2.3 Safe Migration Execution Plan (Not Executed)
1. **Maintenance Window & Pre-Check:** Pause external traffic or place reverse proxy in maintenance mode; verify `monthlybankqr_postgres_prod` is healthy and confirm `alembic_version` is absent (pre-Stage 15A baseline).
2. **Fresh Verified Backup:** Run `python scripts/backup_postgres.py --compose-file docker-compose.prod.yml` and verify `.dump.sha256` and isolated restore via `python scripts/test_restore_temp_db.py`.
3. **Apply Migrations:** Run `alembic upgrade head` against production PostgreSQL (from an environment or updated backend image containing `backend/alembic/` and `backend/alembic.ini`).
4. **Verify Schema & Health:** Confirm `alembic current` reports `20261208_0003 (head)`, `transactions` has 29 columns, all 18 tables exist, and `GET /api/v1/health` returns `database_connected: true`.

---

## 3. Security Audit Findings

### 3.1 Verified Controls in Place
- **Password Hashing:** `bcrypt` via `pwdlib` (`BcryptHasher`) in `backend/app/core/security.py`.
- **JWT Authentication & Revocation:** `HS256` JWTs with `sub`, `jti`, `exp`, `iat`, plus server-side `revoked_tokens` table checked on logout/auth.
- **Fernet Encryption at Rest:** `DATA_ENCRYPTION_KEY` validated via `cryptography.fernet.Fernet` (`AES-128-CBC + HMAC-SHA256`) in `backend/app/core/encryption.py`; empty/missing key raises `RuntimeError`.
- **Upload Validation:** `backend/app/services/statement_parser.py` enforces `ALLOWED_EXTENSIONS` (`.pdf`, `.csv`, `.xlsx`, `.xls`), `MAX_FILE_SIZE_BYTES = 10 MB`, non-empty check, and magic-byte validation (`%PDF`, `PK`, `\xd0\xcf\x11\xe0`).
- **Log Sanitization:** `SensitiveDataFilter` + `sanitize_log_text` in `backend/app/core/logging_config.py` redacts DB URIs, JWTs, Bearer tokens, key-value secrets, UPI VPAs, and 10–19 digit numbers.
- **IDOR & Ownership Enforcement:** `ensure_resource_owner` and user-scoped SQL queries across endpoints.
- **CORS & Docs Hardening:** `validate_production_security()` rejects `SECRET_KEY < 32`, `DEBUG=True`, non-HTTPS/localhost `APP_BASE_URL`, and wildcard `*` CORS origins; `/docs` and `/redoc` are disabled when `APP_ENV == "production"` and `DEBUG == False`.

### 3.2 Missing / Incomplete Production Security Controls
- **Critical:** `DATA_ENCRYPTION_KEY` is missing from `docker-compose.prod.yml` (`backend` and `scheduler` services), and `validate_production_security()` only requires `DATA_ENCRYPTION_KEY` at startup when `AA_PROVIDER` is non-empty.
- **High:** No rate limiting on authentication endpoints (`/api/v1/auth/login`, `/api/v1/auth/register`) or statement uploads (`/api/v1/statements/upload`); rate limiting currently covers only `/api/v1/qr/verify` and `bank_connections` actions/webhooks, and uses per-worker in-memory lists rather than shared/Redis storage across `--workers 2`.
- **High:** No HTTP security headers in `frontend/nginx.conf` (`Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Content-Security-Policy`).
- **Medium:** JWTs are returned in JSON (`TokenResponse`) and stored client-side rather than `HttpOnly; Secure; SameSite=Lax` cookies; `TrustedHostMiddleware` is not configured in `backend/app/main.py`.
- **Low:** `.env` files are properly excluded in `.gitignore`, and no real bank credentials or AA provider keys are configured.

---

## 4. Backup and Restore Verification

- **Backup Script (`scripts/backup_postgres.py`):** Uses `docker compose -f docker-compose.prod.yml exec -T postgres pg_dump -U <POSTGRES_USER> -Fc --no-owner --no-privileges <POSTGRES_DB>`.
- **Storage Isolation:** Backups are stored on the host filesystem at `backups/postgres/` (outside the `monthlybankqr_postgres_data` Docker volume) with 30-day retention pruning (`RETENTION_DAYS = 30`).
- **Integrity & Restore Verification:**
  - Latest existing archive `backups/postgres/monthlybankqr_20261208_161037.dump` (`41,158` bytes) was verified against `monthlybankqr_20261208_161037.dump.sha256` (`2acdf1de2b54fd5b3dd38aeabb9193c8e32477c03b18cefbff274da4f12548e8`) with exact SHA-256 match.
  - `backups/logs/backup.log` records verified isolated restore (`scripts/test_restore_temp_db.py`) into ephemeral container `monthlybankqr_restore_test_20261208_161039` (`--network none`, removed after test): `tables=12, users=10, transactions=17`.
- **Gap Identified (High):** `scripts/register_daily_backup_task.ps1` exists, but `Get-ScheduledTask -TaskName "MonthlyBankQR*"` confirmed no daily scheduled backup task is currently registered on the host, and backups are local-only without offsite/cloud replication.

---

## 5. Domain and HTTPS Requirements

- **Current State:**
  - `frontend/nginx.conf` listens only on `listen 80; server_name _;`.
  - Root `.env` currently does **not** define `APP_BASE_URL`; `docker-compose.prod.yml` requires `APP_BASE_URL` at compose startup and `scripts/backup_postgres.py` falls back to placeholder `https://staging.monthlybankqr.example.com`.
- **Production Requirements:**
  - **Domain & DNS:** Provision a real production domain (e.g., `app.<yourdomain>`) with DNS `A`/`AAAA` records pointing to the production host/load balancer.
  - **TLS Termination:** Terminate TLS 1.2/1.3 (Let's Encrypt / managed ACM / Caddy / Nginx SSL on port `443`) and redirect HTTP `80 -> HTTPS 443` with HSTS (`Strict-Transport-Security`).
  - **Trusted Proxy Headers:** Forward `Host`, `X-Real-IP`, `X-Forwarded-For`, and `X-Forwarded-Proto` from the TLS proxy (already present in `frontend/nginx.conf`), and add `--proxy-headers` / `--forwarded-allow-ips` on `uvicorn` so rate-limit client IP extraction and HTTPS URL generation are accurate.
  - **Environment Alignment:** Set `APP_BASE_URL=https://<production-domain>` and `BACKEND_CORS_ORIGINS=https://<production-domain>` so QR verification URLs and CORS match production.
  - **Cookie Readiness:** If migrating auth tokens from client storage to cookies, set `HttpOnly`, `Secure`, and `SameSite=Lax`.

---

## 6. Monitoring and Health Checks

- **Existing Coverage:**
  - `GET /api/v1/health` checks `check_database_connection()` (`SELECT 1` via SQLAlchemy).
  - `scripts/monitor_stack.py` checks backend `/api/v1/health`, frontend SPA `200`, `monthlybankqr_postgres_prod` container health, and `monthlybankqr_scheduler_prod` container health, with optional `ALERT_WEBHOOK_URL` webhook delivery (verified live: all 4 components healthy).
- **Recommended Improvements:**
  - **High:** Add a `HEALTHCHECK` to `frontend/Dockerfile.prod` / `docker-compose.prod.yml` for `monthlybankqr_frontend_prod`.
  - **Medium:** Extend `/api/v1/health` (or add an internal readiness endpoint) to report scheduler heartbeat freshness (`scheduled_job_runs` / `sync_audit_logs` recency) and disk space for `/app/uploads`, `/app/reports`, and `/app/qr_codes`.
  - **Medium:** Configure Docker `logging` driver rotation (`max-size`, `max-file`) and central log shipping; run `scripts/monitor_stack.py` on a 1–5 minute schedule with `ALERT_WEBHOOK_URL` configured.

---

## 7. Prioritized Findings Summary

### Critical Blockers
1. **Production Database Schema Drift:** `monthlybankqr_postgres_prod` is on the pre-Stage 15A schema (12 tables, no `alembic_version`), while application code requires `20261208_0003` (18 tables, 29 `transactions` columns).
2. **`DATA_ENCRYPTION_KEY` Not Wired in `docker-compose.prod.yml`:** `backend` and `scheduler` production services do not receive `DATA_ENCRYPTION_KEY` (or `AA_PROVIDER` / `AA_WEBHOOK_SECRET`).
3. **No HTTPS / TLS Domain Configuration:** `APP_BASE_URL` is not configured with a real HTTPS production domain and `frontend/nginx.conf` serves only HTTP port 80.

### High Priority Findings
4. **Alembic Not Bundled in `backend/Dockerfile`:** `alembic/` and `alembic.ini` are excluded from the backend Docker image.
5. **Auth & Upload Rate Limiting Missing / Single-Process Only:** `/api/v1/auth/login`, `/api/v1/auth/register`, and `/api/v1/statements/upload` lack rate limiting, and existing in-memory rate limiters do not share state across `--workers 2`.
6. **Missing Nginx Security Headers & Frontend Healthcheck:** `frontend/nginx.conf` lacks `HSTS`, `X-Content-Type-Options`, `X-Frame-Options`, and `Referrer-Policy`; `frontend/Dockerfile.prod` lacks `HEALTHCHECK`.
7. **Automated Daily Backup Schedule & Offsite Copy Not Active:** `MonthlyBankQR_Daily_Postgres_Backup` scheduled task is not registered on the host and backups are local-only.
8. **External Statement Formats & AA Provider Pending:** Real Indian bank/PhonePe/GPay statement compatibility and live Account Aggregator credentials remain pending external verification.

### Medium Priority Findings
9. **Proxy Headers & Host Validation:** `uvicorn` in `docker-compose.prod.yml` lacks `--proxy-headers`; `FastAPI` lacks `TrustedHostMiddleware`.
10. **Docker Log Rotation & Scheduler Heartbeat Monitoring:** No log size limits in `docker-compose.prod.yml`; `monitor_stack.py` relies on process-presence check for `app.worker` rather than last-tick heartbeat.
11. **JWT Storage Model:** Access tokens are returned in JSON response bodies rather than `HttpOnly; Secure` cookies.

### Low Priority Findings
12. **Mobile Header Title Truncation:** Minor visual truncation of `"Overview"` subtitle/title at `375px` viewport width (observed in Stage 19.1 QA).

---

## 8. Pre-Deployment Checklist

- [ ] Provision real production domain, DNS records, and TLS 1.2/1.3 certificates (`443` + `80 -> 443` redirect).
- [ ] Set production secrets (`SECRET_KEY >= 32 chars`, `DATA_ENCRYPTION_KEY` Fernet key, strong `POSTGRES_PASSWORD`, explicit `APP_BASE_URL=https://...`, `BACKEND_CORS_ORIGINS=https://...`) in secure secret store / host `.env`.
- [ ] Wire `DATA_ENCRYPTION_KEY`, `AA_PROVIDER`, `AA_WEBHOOK_SECRET`, `--proxy-headers`, security headers, and `frontend` `HEALTHCHECK` in production compose/image definitions.
- [ ] Include `alembic/` and `alembic.ini` in `backend/Dockerfile`.
- [ ] Take a fresh `pg_dump` backup of `monthlybankqr_postgres_prod` and verify SHA-256 + isolated restore.
- [ ] Run `alembic upgrade head` (`20261208_0001` -> `20261208_0003`) against production PostgreSQL during maintenance window.
- [ ] Register automated daily backup task (`scripts/register_daily_backup_task.ps1` or Linux cron) plus offsite encrypted backup sync.
- [ ] Schedule `scripts/monitor_stack.py` with `ALERT_WEBHOOK_URL` configured.
- [ ] Add auth/upload rate limiting and verify `GET /api/v1/health` + smoke tests over HTTPS.

---

## 9. Rollback Plan

1. **Application Rollback:** Stop updated `backend`, `scheduler`, and `frontend` containers and redeploy the previous known-good image tags (`docker compose -f docker-compose.prod.yml up -d`).
2. **Database Schema Rollback (if migration `20261208_0001`–`20261208_0003` was applied and must be reverted):**
   - Prefer restoring the pre-migration verified `pg_dump` archive (`pg_restore`) into a clean/restored database instance rather than running destructive `alembic downgrade` if any new data was written.
   - If zero post-migration data needs to be kept, `alembic downgrade base` reverts `20261208_0003 -> 20261208_0002 -> 20261208_0001 -> base`.
3. **Post-Rollback Verification:** Verify `GET /api/v1/health`, check container logs for errors, and confirm row counts in `users`, `transactions`, `reports`, and `qr_tokens`.

---

## 10. Final Production Readiness Assessment

**Assessment: NOT READY FOR PRODUCTION DEPLOYMENT**

While core application functionality, automated tests (72/72 backend tests passing), UI polish (Stage 19.1), and backup/restore tooling are solid on the development baseline, **three Critical blockers** prevent immediate production deployment:
1. Production PostgreSQL (`monthlybankqr_postgres_prod`) is still on the pre-Stage 15A schema (missing migrations `20261208_0001`–`20261208_0003`).
2. `docker-compose.prod.yml` does not pass `DATA_ENCRYPTION_KEY` to `backend` or `scheduler`.
3. Production HTTPS/TLS termination and a real `APP_BASE_URL` domain are not yet configured.

**Stage 20 stopped here as instructed; no production changes or deployments were executed.**

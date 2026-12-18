# MonthlyBankQR — Stage 20.1 Remediation & Verification Report

**Stage:** 20.1 — Critical Security and Infrastructure Remediation (Development Verification Only)  
**Date:** 2026-12-09  
**Safety Compliance:** Production PostgreSQL (`monthlybankqr_postgres_prod`) was **not** modified; no production migrations were applied; no application deployment was performed; no production scheduled backup task was registered; no Docker volumes or existing backups were deleted; no secrets or keys are printed in this report.

---

## 1. Completed Changes & Files Modified/Created

### Modified Files
- `docker-compose.prod.yml`:
  - Added internal `redis` (`redis:7-alpine`) service with `redis-cli ping` healthcheck.
  - Wired `DATA_ENCRYPTION_KEY` (required), `AA_PROVIDER`, `AA_WEBHOOK_SECRET`, and `REDIS_URL` (`redis://redis:6379/0`) into both `backend` and `scheduler` services.
  - Added `--proxy-headers --forwarded-allow-ips "*"` to the production `uvicorn` command.
  - Added Docker `healthcheck` (`wget` against `http://127.0.0.1:80/nginx-health`) to the `frontend` service.
- `backend/Dockerfile`:
  - Copied `alembic.ini` and `alembic/` into `/app` so database migrations and history inspection work inside the production container image.
- `backend/requirements.txt`:
  - Added `redis>=5.2.0` (`redis==8.2.0` installed in `backend/.venv` and built container image).
- `backend/app/core/config.py`:
  - Added `REDIS_URL` setting (optional in local development) and Fernet format validation in `validate_production_security()` when `DATA_ENCRYPTION_KEY` is provided.
- `backend/app/main.py` & `backend/app/worker.py`:
  - Enforced `validate_encryption_ready(required=...)` at startup when `APP_ENV=production` or `AA_PROVIDER` is configured, ensuring compatible encryption guards across both API workers and the scheduler worker.
- `backend/app/api/v1/auth.py` & `backend/app/api/v1/statements.py`:
  - Integrated shared rate limiting on `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, and `POST /api/v1/statements/upload`.
- `frontend/nginx.conf` & `frontend/Dockerfile.prod`:
  - Added `/nginx-health` (`200 "ok\n"`), security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`), HTTP/1.1 proxy configuration, and container `HEALTHCHECK`.
- `.env.example` & `backend/.env.example`:
  - Added placeholder entries (`DATA_ENCRYPTION_KEY`, `AA_PROVIDER`, `AA_WEBHOOK_SECRET`, `REDIS_URL`) with no real values.

### Created Files
- `backend/app/core/rate_limit.py` — Shared Redis sorted-set sliding-window rate limiter with thread-safe in-memory fallback in non-production environments and fail-closed HTTP `503` protection when Redis is unavailable/unconfigured in `production`.
- `backend/tests/conftest.py` — Autouse pytest fixture resetting in-memory rate-limit buckets between independent tests.
- `backend/tests/test_stage20_1_security_and_rate_limit.py` — Automated tests for multi-worker Redis rate limiting, login/register/upload HTTP `429` enforcement, production Fernet key validation, and production fail-closed (`503`) vs development fallback behavior.
- `frontend/nginx.prod.ssl.conf.template` — HTTPS-ready reverse proxy template with HTTP `80 -> 443` redirect, TLS 1.2/1.3 directives, HSTS, security headers, and `YOUR_DOMAIN_HERE` / Let's Encrypt path placeholders only.

---

## 2. Security & Environment Configuration Verification

- **Encryption Wiring:** `DATA_ENCRYPTION_KEY`, `AA_PROVIDER`, and `AA_WEBHOOK_SECRET` are passed from environment variables (`.env`) to both `backend` and `scheduler` in `docker-compose.prod.yml` without hardcoded values. Existing Fernet ciphertext compatibility in `encryption.py` (`AES-128-CBC + HMAC-SHA256`) was preserved.
- **Fail-Safe Guard Verified:** Running the built `monthlybankqr-backend:stage20_1` container with `APP_ENV=production` and no `DATA_ENCRYPTION_KEY` exited with code `1` (`RuntimeError: DATA_ENCRYPTION_KEY is required before storing external provider tokens.`).
- **Scheduler Parity:** `backend/app/worker.py` performs the same `validate_production_security()` and `validate_encryption_ready()` startup checks as `backend/app/main.py`.

---

## 3. Rate Limiting Verification

| Endpoint | Key Scope | Limit | Backing Store | Behavior When Redis Unavailable |
|---|---|---|---|---|
| `POST /api/v1/auth/register` | Client IP (`X-Forwarded-For` / `X-Real-IP` / socket) | 10 req / 60s | Redis sorted-set (`rl:auth_register:<ip>`) | **Production:** HTTP `503` (fail closed) + `[ALERT][SECURITY]` log.<br>**Dev:** In-memory sliding window fallback. |
| `POST /api/v1/auth/login` | Client IP | 15 req / 60s | Redis sorted-set (`rl:auth_login:<ip>`) | **Production:** HTTP `503` (fail closed).<br>**Dev:** In-memory sliding window fallback. |
| `POST /api/v1/statements/upload` | Authenticated `user.id` | 20 req / 60s | Redis sorted-set (`rl:statement_upload:<user_id>`) | **Production:** HTTP `503` (fail closed).<br>**Dev:** In-memory sliding window fallback. |

- Rate-limit exceedance returns HTTP `429 Too Many Requests` with `Retry-After` header and a generic error message (`"Too many requests. Please try again shortly."`), exposing no secrets or internal counters.

---

## 4. Docker, Nginx, and HTTPS Preparation Status

- **Backend Image (`monthlybankqr-backend:stage20_1`):** Built cleanly (exit `0`). Includes `alembic.ini`, `alembic/`, `redis==8.2.0`, and updated application code. `alembic history` inside the container succeeded (exit `0`), listing `20261208_0001 -> 20261208_0002 -> 20261208_0003 (head)`.
- **Frontend Image (`monthlybankqr-frontend:stage20_1`):** Built cleanly (exit `0`). Container `/nginx-health` endpoint returned `HTTP/1.1 200 OK`, body `ok`, and security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`).
- **Nginx & Compose Validation Note:**
  - `docker compose -f docker-compose.prod.yml config --quiet` passed (exit `0`).
  - Running `nginx -t` on an isolated standalone container without Compose DNS initially failed at upstream resolution (`host not found in upstream "backend"`), and **passed** (`syntax is ok` / `test is successful`, exit `0`) when `--add-host=backend:127.0.0.1` supplied the `backend` hostname matching Compose service DNS.
- **HTTPS Status:** **NOT ACTIVE.** Only `frontend/nginx.prod.ssl.conf.template` (using `YOUR_DOMAIN_HERE` and placeholder certificate paths) was prepared. No fake certificates were generated, and no domain is assumed live.

---

## 5. Backup Scheduler & Database Migration Validation

### 5.1 Backup System Review
- Reviewed `scripts/backup_postgres.py`, `scripts/test_restore_temp_db.py`, and `scripts/register_daily_backup_task.ps1` (stored in `scripts/`).
- Existing backup archives under `backups/postgres/` (`monthlybankqr_20261208_152137.dump`, `monthlybankqr_20261208_161037.dump` + `.sha256` files and `backups/logs/backup.log`) were preserved untouched.
- Production Windows scheduled task registration (`MonthlyBankQR_Daily_Postgres_Backup` at `02:00` daily) remains **not registered**, awaiting explicit deployment approval.

### 5.2 Database Migration Execution Checklist (`20261208_0001` -> `20261208_0003`)
- Verified development database `alembic current` is **`20261208_0003 (head)`**.
- **Pre-Migration Checklist (Production Pending):**
  1. Take fresh `pg_dump` backup via `scripts/backup_postgres.py --compose-file docker-compose.prod.yml` and verify `.sha256` + isolated restore via `scripts/test_restore_temp_db.py`.
  2. Confirm `monthlybankqr_postgres_prod` has 12 baseline tables (no `alembic_version`).
  3. Apply `alembic upgrade head` in strict sequence `20261208_0001 -> 20261208_0002 -> 20261208_0003`. Existing `transactions` rows default safely to `source_origin='statement_upload'` and `is_reconciled_duplicate=false`.
  4. **Rollback Limitation:** `alembic downgrade` drops added columns and Stage 15A/18 tables (`bank_connections`, `aa_consents`, `sync_audit_logs`, `reconciliation_matches`, `savings_goals`); any newly recorded Stage 15A+ data would be lost unless restored from pre-migration backup.
  5. Post-migration validate 18 tables, 29 columns on `transactions`, `alembic current == 20261208_0003 (head)`, and `GET /api/v1/health` (`database_connected: true`).

---

## 6. Observed Test & Verification Results

| Check | Scope / Command | Observed Result |
|---|---|---|
| Full Backend Suite | `pytest backend\tests -v` (`PYTHONPATH=backend`) | **76 passed, 1 warning in 67.15s** (exit `0`) — includes all 4 new Stage 20.1 tests |
| Frontend Build | `npm run build` (`tsc -b && vite build`) | **Passed** (exit `0`, 2015 modules, `dist/assets/index-GIy8Rkcj.js` `864.15 kB`) |
| Backend Docker Build | `docker build -t monthlybankqr-backend:stage20_1 ./backend` | **Passed** (exit `0`) |
| Frontend Docker Build | `docker build -f ./frontend/Dockerfile.prod -t monthlybankqr-frontend:stage20_1 ./frontend` | **Passed** (exit `0`) |
| Alembic in Image | `docker run --rm monthlybankqr-backend:stage20_1 alembic history` | **Passed** (exit `0`, revisions `0001 -> 0002 -> 0003 (head)`) |
| Compose Config | `docker compose -f docker-compose.prod.yml config --quiet` | **Passed** (exit `0`) |
| Nginx Config Test | `docker run --rm --add-host=backend:127.0.0.1 monthlybankqr-frontend:stage20_1 nginx -t` | **Passed** (exit `0`) after resolving `backend` host (standalone run without host entry fails upstream DNS lookup as expected) |
| Frontend Healthcheck & Headers | Isolated `monthlybankqr-frontend:stage20_1` container probing `/nginx-health` | **Passed** (exit `0`, HTTP `200 ok`, security headers present) |
| Missing Prod Encryption Key Guard | Isolated `monthlybankqr-backend:stage20_1` with `APP_ENV=production` and no key | **Passed guard** (`RuntimeError` raised, exit `1`) |

- **Initial pre-fix failure during Stage 20.1 (now resolved):** `test_production_encryption_key_validation` initially failed when `config.py` validated `get_settings().DATA_ENCRYPTION_KEY` instead of `self.DATA_ENCRYPTION_KEY`; fixed in `backend/app/core/config.py`, after which all **76/76** backend tests passed.

---

## 7. Remaining Work, Security Limitations, and Production Blockers

### Critical Blockers (Must Be Completed During Approved Deployment Window)
1. **Production Schema Migration Pending:** `monthlybankqr_postgres_prod` remains at pre-Stage 15A (12 tables); migrations `20261208_0001`–`20261208_0003` are verified in dev and ready, but unapplied in production.
2. **Real Domain, DNS & TLS Certificates Pending:** A real HTTPS domain (`APP_BASE_URL`, `BACKEND_CORS_ORIGINS`), TLS 1.2/1.3 certificates, and activation of `frontend/nginx.prod.ssl.conf.template` are still required.
3. **Production Containers Not Redeployed:** Running `monthlybankqr_*_prod` containers are still on the pre-Stage 20.1 build/compose state without the new Redis service or updated images.

### High Priority Limitations & Remaining Work
4. **Daily Backup Schedule Not Yet Registered:** `scripts/register_daily_backup_task.ps1` has not been executed on the production host, and off-site/cloud backup replication is not configured.
5. **External Real Bank/UPI Samples & AA Provider Pending:** Real Indian bank/PhonePe/GPay statement format compatibility and live Account Aggregator credentials remain pending external verification/configuration.

### Medium Priority Security Limitations
6. **Remaining Endpoint Rate Limiters Still Single-Worker In-Memory:** `/api/v1/qr/verify` (`qr.py`) and bank connection actions/webhooks (`bank_connections.py`) retain their existing per-worker in-memory rate limiters for compatibility with existing test suites rather than sharing Redis state across `--workers 2`.
7. **JWT Storage & Log Rotation:** Auth tokens remain JSON `Bearer` tokens rather than `HttpOnly; Secure` cookies, and Docker log rotation (`max-size`/`max-file`) is not yet defined in `docker-compose.prod.yml`.

### Low Priority Findings
8. **Mobile Header Title Truncation:** Minor truncation of section headings at `375px` viewport width observed in Stage 19.1 UI QA.

---

## 8. Production Deployment Readiness

**Status: REMEDIATION COMPLETE IN DEVELOPMENT — AWAITING MAINTENANCE WINDOW FOR DEPLOYMENT**

Code, rate limiting, encryption wiring, Dockerfiles, Alembic image packaging, Compose validation, Nginx healthchecks, and test verification (76/76 backend tests + frontend build + container checks) are complete. Production remains intentionally untouched pending your approval for the maintenance window, real domain/TLS setup, production DB backup + `alembic upgrade head`, container redeployment, and scheduled backup registration.

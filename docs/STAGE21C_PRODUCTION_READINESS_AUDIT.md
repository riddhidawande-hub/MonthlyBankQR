# MonthlyBankQR — Stage 21C Production Security & Deployment Readiness Audit

**Stage:** 21C — Production Security & Deployment Readiness Audit (Audit-Only Stage)  
**Date:** 2026-12-18  
**Strict Safety Compliance:** No deployment was executed; production configuration (`docker-compose.prod.yml`) was not modified; production PostgreSQL (`monthlybankqr_postgres_prod`) was not modified or migrated; running production containers (`monthlybankqr_*_prod`) were not restarted or recreated; no Docker volumes or existing backups were deleted.

---

## 1. Executive Summary & Final Decision

### Final Decision: **`NO-GO`**

While application-level security, Stage 21B.1 performance optimizations (`79/79` backend tests passing, `0.0%` errors across `150` concurrent synthetic users in isolated tests), and database migration rehearsal (`20261208_0001 -> 0003`) are verified in development, **MonthlyBankQR cannot safely go live to production, a college network, or the public internet until critical operational, schema, pool-sizing, and HTTPS blockers are resolved**:

1. **Production DB Schema Drift (Critical):** `monthlybankqr_postgres_prod` remains at `12` tables (`alembic_version` absent), while application code requires revision `20261208_0003` (`18` tables).
2. **HTTPS / Domain / TLS Not Active (Critical):** `nginx.conf` serves HTTP `:80` only; no real domain, DNS records, TLS 1.2/1.3 certificates, or production `APP_BASE_URL` / `BACKEND_CORS_ORIGINS` are configured.
3. **Production Containers Stale & Redis Not Deployed (Critical):** Running `monthlybankqr_*_prod` containers are still on pre-Stage 20.1 builds (`monthlybankqr_redis_prod` is not running; `backend_prod` fails closed with HTTP `503` in production if Redis is missing).
4. **Compose Worker & Connection-Budget Drift (High):** `docker-compose.prod.yml` still specifies `--workers 2` and omits `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` / NAT rate-limit env vars; promoting `--workers 4` with default `10+10` pool settings would total `4×20 + 20 (scheduler) = 100 == PostgreSQL max_connections`, leaving zero headroom.
5. **Backups & External Formats Incomplete (High):** Daily Windows backup task (`MonthlyBankQR_Daily_Postgres_Backup`) is not registered, off-site replication and backup failure webhooks are missing, and real Indian bank / UPI export formats remain synthetic-tested only (`real_format_verified = False`).

---

## 2. Security Audit Findings

- **Authentication & Authorization (`deps.py`, `security.py`):**
  - `HS256` JWTs include `sub`, `jti`, `exp`, and `iat`; server-side revocation via `revoked_tokens` verified on every protected request; inactive users blocked.
  - Password hashing preserves **`bcrypt` `$2b$12$`** (`~432 ms` hash, `~402 ms` verify); security strength untouched.
- **Rate Limiting & Fail-Closed Redis (`rate_limit.py`, `auth.py`, `qr.py`, `bank_connections.py`, `statements.py`, `assistant.py`, `reports.py`):**
  - Consolidated on Redis sorted-set sliding windows (`rl:<scope>:<id>`); fails closed (**HTTP `503`**) in `production` when `REDIS_URL` is missing or Redis is unreachable, with safe in-memory fallback in development.
  - College shared-NAT login protection verified via dual-layer keys (`15/60s` per `IP:email` + `AUTH_LOGIN_IP_LIMIT=120/60s` per IP).
  - **Gap:** `/auth/register` (`10/60s` default via `AUTH_REGISTER_IP_LIMIT`) and `/qr/verify` (`30/60s` per IP) can still throttle large concurrent campus labs sharing a single NAT IP unless tuned via env/config.
- **Encryption & Secrets (`encryption.py`, `config.py`, `main.py`, `worker.py`):**
  - Fernet (`AES-128-CBC + HMAC-SHA256`) `DATA_ENCRYPTION_KEY` is enforced at startup in `production` and when `AA_PROVIDER` is configured; `.env` files are gitignored; zero hardcoded secrets.
- **CORS, Proxy & Headers (`main.py`, `nginx.conf`, `nginx.prod.ssl.conf.template`):**
  - `validate_production_security()` rejects `SECRET_KEY < 32`, `DEBUG=True`, non-HTTPS/localhost `APP_BASE_URL`, wildcard `*` CORS, and invalid Fernet keys; Swagger `/docs` and `/redoc` disabled in `production`.
  - Nginx sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, and `X-Real-IP` / `X-Forwarded-For` / `X-Forwarded-Proto`.
  - **Gaps (Medium):** No `TrustedHostMiddleware` in FastAPI; JSON Bearer JWTs are used instead of `HttpOnly; Secure` cookies.
- **Uploads, IDOR, QR, AA & Logs:**
  - Uploads enforce `10 MB` max size, `.pdf`/`.csv`/`.xlsx`/`.xls` extensions, and magic-byte headers (`%PDF`, `PK`, `\xd0\xcf\x11\xe0`).
  - IDOR protection enforced by `ensure_resource_owner` across resources; QR stores `token_hash` only and validates PDF SHA-256 checksums; AA uses `UnconfiguredAAAdapter` (HTTP `503`, webhook signature always `False`); `SensitiveDataFilter` redacts JWTs, Bearer tokens, DB URIs, secrets, VPAs, and 10–19 digit account numbers.

---

## 3. Performance & Connection Pool Audit Findings

- **Stage 21B.1 Verified Improvements (Isolated Test Image Only):**
  - Offloading `upload_statement` to `run_in_threadpool` and batching `confirm_statement_import` reference lookups plus `--workers 4` eliminated `150`-user timeouts (`0.0%` errors across `1,950` requests at `63.50 RPS`, `2,103 ms` avg, `9,901 ms` P99).
- **Production Compose Drift & Connection Headroom Risk:**
  - `config.py` and `session.py` set `DB_POOL_SIZE=10`, `DB_MAX_OVERFLOW=10`, `DB_POOL_TIMEOUT=30` (`20` max connections per Python worker process).
  - **Current `docker-compose.prod.yml`:** Still runs **`--workers 2`** (`2 × 20` API + `20` scheduler = `60` max connections < `100`).
  - **Risk if switching to `--workers 4` blindly:** `4 × 20` (API) `+ 20` (scheduler) = **`100` max connections**, matching PostgreSQL's `max_connections = 100` (`monthlybankqr_postgres_prod` and `dev` both confirmed `100`). Stage 21B.1 already hit **`81 / 100`** connections under 150 users without scheduler contention, leaving unsafe headroom (`0` spare slots for superuser connections, `pg_dump`, or migrations under peak burst).
- **PC Hosting Capacity:** Windows PC (`Intel Core 5 210H`, 12 threads, `23.64 GB` RAM / `11.50 GiB` Docker limit) hit `1,208%` CPU (full 12-thread saturation) at 150 concurrent `$2b$12$` auth/PDF bursts and relies on manual Windows uptime (note: host reboot caused non-restart dev container exit).

---

## 4. Database Audit Findings

- **Schema Comparison (Read-Only):**
  - `monthlybankqr_postgres_prod`: **`12` tables**, no `alembic_version`, `max_connections = 100`, `4` open connections, healthy.
  - `monthlybankqr_postgres_dev`: **`18` tables**, `alembic_version = 20261208_0003`, `max_connections = 100`, healthy.
- **Migrations (`20261208_0001` -> `20261208_0002` -> `20261208_0003`):**
  - Additive-only, preserves existing records (`transactions` backfills `source_origin='statement_upload'`, `is_reconciled_duplicate=false`), FKs/indexes/constraints verified in Stage 20.2 rehearsal (`12 -> 18` tables, `26 -> 29` `transactions` columns, `0` row loss, `downgrade base` & re-`upgrade head` passed).
  - *Constraint note:* Fresh empty databases must run `init_db()` then `alembic stamp head`; existing 12-table production DB runs `alembic upgrade head`.

---

## 5. Backup & Recovery Audit Findings

- **Verified Existing Archives (Untouched):** `backups/postgres/monthlybankqr_20261208_152137.dump`, `monthlybankqr_20261208_161037.dump`, paired `.sha256` checksums, and `backups/logs/backup.log` present outside Docker DB volume.
- **Tooling:** `scripts/backup_postgres.py` (`30`-day retention, `pg_restore --list`, `.sha256`) and `scripts/test_restore_temp_db.py` (`--network none` isolated restore) are verified.
- **Gaps:**
  - `Get-ScheduledTask -TaskName "MonthlyBankQR*"` confirms **no daily backup task is registered** on the Windows host.
  - No off-site/cloud encrypted backup replication is configured.
  - `backup_postgres.py` logs `[FAILURE]` only to `backups/logs/backup.log` with no alert webhook notification.

---

## 6. Deployment Infrastructure & College Network Readiness

- **Infrastructure:**
  - `docker-compose.prod.yml` includes `redis:7-alpine`, env wiring (`DATA_ENCRYPTION_KEY`, `AA_PROVIDER`, `AA_WEBHOOK_SECRET`, `REDIS_URL`), `--proxy-headers`, and `frontend` `/nginx-health` healthcheck (`restart: unless-stopped` on all services), **but** running `monthlybankqr_*_prod` containers remain pre-Stage 20.1 until redeployed.
  - HTTPS is **inactive** (`nginx.prod.ssl.conf.template` and `docker-compose.prod.https.override.yml.template` await real domain `YOUR_DOMAIN_HERE`, DNS `A`/`AAAA` records, and valid TLS certs).
- **College Network & Personal PC Readiness:**
  - **Shared Public IP / NAT:** Login dual-layer limits (`120/60s` IP + `15/60s` per `IP:email`) protect campus NAT logins; **however**, `AUTH_REGISTER_IP_LIMIT=10` and `qr/verify` (`30/60s` IP) will block simultaneous classroom registration or QR verification bursts behind 1 NAT IP unless tuned higher for campus deployments.
  - **Firewall & Router:** Must forward only ports `80`/`443` via TLS proxy (or reverse tunnel if college ISP uses CGNAT) and strictly block host ports `5432`, `6379`, and `8000` externally.
  - **Hosting Risk on Personal Windows PC:** Windows updates/reboots, sleep power states, residential ISP upstream limits, and `100%` CPU saturation during `bcrypt`/PDF bursts make a personal PC suitable for **controlled LAN/campus demos (~50–100 staggered users)**, NOT reliable unattended public-internet production hosting (recommend a dedicated 4–8 vCPU Linux VPS/cloud VM).

---

## 7. Prioritized Issues & Exact Remediation Steps

### Critical Issues
1. **Production DB Schema Drift (`12` vs `18` tables):** Run verified `backup_postgres.py` + `test_restore_temp_db.py`, then execute `alembic upgrade head` on `monthlybankqr_postgres_prod` during approved maintenance window.
2. **No Domain, DNS, TLS Certificates, or Active HTTPS:** Register real domain, configure DNS `A`/`AAAA`, provision TLS 1.2/1.3 certs, populate `.env` (`APP_BASE_URL=https://<domain>`, `BACKEND_CORS_ORIGINS=https://<domain>`), and activate `nginx.prod.ssl.conf` + HTTPS compose override.
3. **Production Containers Stale & Redis Absent:** Rebuild and redeploy `docker-compose.prod.yml` stack (`postgres`, `redis`, `backend`, `scheduler`, `frontend`) after migration.

### High Priority Issues
4. **Connection Pool Headroom & Worker Mismatch (`docker-compose.prod.yml`):** Update compose to `--workers 4` **alongside** `DB_POOL_SIZE=8`, `DB_MAX_OVERFLOW=8` (or increase PostgreSQL `max_connections=200`) and pass explicit `AUTH_REGISTER_IP_LIMIT` / `AUTH_LOGIN_IP_LIMIT` for campus NAT sizing.
5. **Backup Scheduler, Off-Site Copy & Failure Alerts Missing:** Register `scripts/register_daily_backup_task.ps1` (post-approval), add webhook alerting to `backup_postgres.py` on failure, and configure encrypted off-site sync.
6. **Real Bank/UPI Samples & AA Provider Pending:** Test official redacted samples for HDFC, SBI, ICICI, Axis, Kotak, PhonePe, Google Pay (`real_format_verified` currently `False`); AA remains `Provider Not Configured` (`HTTP 503`) until licensed credentials exist.

### Medium Priority Issues
7. **Proxy & Transport Hardening:** Add `TrustedHostMiddleware` in `FastAPI`; evaluate `HttpOnly; Secure` cookie auth if moving away from Bearer localStorage; configure Docker log rotation (`max-size`, `max-file`) in `docker-compose.prod.yml`.
8. **Shared-NAT Register & QR Verify Caps:** Make `/qr/verify` limit env-configurable (like `AUTH_REGISTER_IP_LIMIT`) for shared college NAT demonstrations.

### Low Priority Issues
9. **Mobile Header Title Truncation (`375px`):** Minor cosmetic truncation on mobile dashboard heading (`Overview`).
10. **Vite Large JS Chunk Notice (`864.15 kB`):** Consider route-based code splitting (`React.lazy`) in a future frontend polish pass.

---

## 8. Safe Verification Results (Stage 21C)

| Check | Target Environment | Observed Result |
|---|---|---|
| Production DB Read-Only Audit | `monthlybankqr_postgres_prod` | `12` tables, `max_connections=100`, `4` conns, untouched |
| Development DB Audit | `monthlybankqr_postgres_dev` | `18` tables, Alembic `20261208_0003`, `max_connections=100` |
| Full Backend Test Suite | `pytest backend\tests -v` (dev DB) | **79 passed, 1 warning in 110.75s** (exit `0`) |
| Frontend Production Build | `npm run build` (`tsc -b && vite build`) | **Passed** (exit `0`, `2015` modules, `dist/assets/index-CVALaDrd.js 864.15 kB`) |

**Stage 21C audit complete (`NO-GO`). Stopped here pending user approval; no production changes or Stage 22 actions performed.**

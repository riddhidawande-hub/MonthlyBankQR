# MonthlyBankQR — Stage 21A Production Environment Setup & Deployment Preparation Report

**Stage:** 21A — Production Environment Setup and Deployment Preparation (Preparation Only)  
**Date:** 2026-12-09  
**Safety Compliance:** Production containers (`monthlybankqr_*_prod`) were **not** restarted or replaced; production PostgreSQL (`monthlybankqr_postgres_prod`) was **not** modified; no migrations were executed on production; no Docker volumes were deleted; no scheduled backup tasks were registered; no secrets or fake TLS certificates were created.

---

## 1. Domain Requirements

Before external HTTPS traffic can be served cleanly (`validate_production_security()` rejects `localhost`, `127.0.0.1`, and `http://` in `production` mode):
- **Domain Ownership:** Register or allocate a dedicated FQDN (placeholder: `YOUR_DOMAIN_HERE`, e.g., `finance.<yourdomain>`).
- **Host / Ingress Reachability:** Assign a static public IPv4 (and optional IPv6) address or managed load balancer endpoint to the production host.
- **Application Environment Bindings (Placeholders Only — see `.env.production.example`):**
  - `APP_BASE_URL=https://YOUR_DOMAIN_HERE` (drives cryptographic QR verification URLs)
  - `BACKEND_CORS_ORIGINS=https://YOUR_DOMAIN_HERE` (explicit origin list; wildcards `*` are blocked at startup in `production`)

---

## 2. DNS Configuration

Configure the following records at the authoritative DNS provider once `YOUR_DOMAIN_HERE` and the public server/load-balancer IP (`<PROD_PUBLIC_IP>`) are known:

| Record Type | Host / Name | Value / Target | TTL | Purpose |
|---|---|---|---|---|
| `A` | `@` or subdomain (e.g. `app`) | `<PROD_PUBLIC_IP>` | `300s` (cutover) / `3600s` | Routes `YOUR_DOMAIN_HERE` IPv4 traffic to the Nginx edge |
| `AAAA` *(optional)* | `@` or subdomain | `<PROD_PUBLIC_IPV6>` | `300s` | Routes IPv6 traffic if enabled on host/firewall |
| `CAA` *(recommended)* | `@` | `0 issue "letsencrypt.org"` | `3600s` | Restricts certificate issuance to the authorized CA |

- **Verification Procedure (Prior to TLS Issuance):**
  - Confirm authoritative resolution matches `<PROD_PUBLIC_IP>` via DNS lookup (`Resolve-DnsName YOUR_DOMAIN_HERE` / `dig +short YOUR_DOMAIN_HERE A`).
  - Confirm TCP ports `80` (ACME HTTP-01 challenge + HTTP->HTTPS redirect) and `443` (HTTPS) are open in firewall/security groups while PostgreSQL (`5432`), Redis (`6379`), and Uvicorn (`8000`) remain blocked from public access.

---

## 3. HTTPS Readiness

**Current Status:** **NOT ACTIVE** (no live domain or certificates exist yet; no fake certificates were generated).

### Prepared Artifacts
- **TLS Proxy Template:** [nginx.prod.ssl.conf.template](../frontend/nginx.prod.ssl.conf.template)
  - Updated for `nginx:1.27-alpine` (`listen 443 ssl;` + `http2 on;`).
  - Redirects all HTTP port `80` traffic (`return 301 https://$host$request_uri;`) except `/nginx-health`.
  - Enforces TLS 1.2 / 1.3 (`ssl_protocols TLSv1.2 TLSv1.3;`, `ssl_prefer_server_ciphers on;`).
  - Uses placeholder certificate paths `/etc/letsencrypt/live/YOUR_DOMAIN_HERE/fullchain.pem` and `/etc/letsencrypt/live/YOUR_DOMAIN_HERE/privkey.pem`.
  - Adds security headers: `Strict-Transport-Security "max-age=31536000; includeSubDomains"`, `X-Content-Type-Options "nosniff"`, `X-Frame-Options "DENY"`, `Referrer-Policy "strict-origin-when-cross-origin"`, `Permissions-Policy "camera=(), microphone=(), geolocation=()"`.
  - Proxies `/api/` to `http://backend:8000` with `Host`, `X-Real-IP`, `X-Forwarded-For`, and `X-Forwarded-Proto https`, and serves SPA routes via `try_files $uri $uri/ /index.html`.
- **HTTPS Compose Override Template:** [docker-compose.prod.https.override.yml.template](../docker-compose.prod.https.override.yml.template)
  - Validated cleanly alongside `docker-compose.prod.yml` (`docker compose ... config --quiet` exit `0`).
  - Maps ports `80:80` and `443:443` and mounts `./frontend/nginx.prod.ssl.conf` + `/etc/letsencrypt:ro`.
- **Trusted Proxy & Cookie Notes:**
  - `docker-compose.prod.yml` configures `uvicorn` with `--proxy-headers --forwarded-allow-ips "*"` on the private Docker network, allowing `rate_limit.get_client_ip()` to honor `X-Forwarded-For` / `X-Real-IP`.
  - Authentication currently uses Authorization Bearer JWTs (no cookies set). If cookie-based auth is ever introduced, enforce `HttpOnly; Secure; SameSite=Lax`.

---

## 4. Backup Infrastructure

### 4.1 Local Backup & Restore System (Verified, Schedule Not Registered)
- **Backup Script:** `scripts/backup_postgres.py` runs `docker compose -f docker-compose.prod.yml exec -T postgres pg_dump -U <POSTGRES_USER> -Fc --no-owner --no-privileges <POSTGRES_DB>`.
- **Independent Host Destination:** Writes custom-format dumps to `backups/postgres/monthlybankqr_<YYYYMMDD_HHMMSS>.dump` outside the `monthlybankqr_postgres_data` Docker volume.
- **Integrity & Verification:** Verifies archive readability via `pg_restore --list` and writes a sidecar `.dump.sha256` checksum.
- **Retention & Logging:** Retains backups for `30` days (`RETENTION_DAYS = 30`), pruning paired `.dump` and `.sha256` files automatically, and logs all `[SUCCESS]`/`[FAILURE]` events to `backups/logs/backup.log`.
- **Daily Scheduler Script (`scripts/register_daily_backup_task.ps1`):** Configured to register Windows Task `MonthlyBankQR_Daily_Postgres_Backup` at `02:00` daily. **Not registered yet** pending deployment approval.
- **Restore Validation:** `scripts/test_restore_temp_db.py` verifies SHA-256 integrity and restores the archive into an isolated ephemeral `--rm --network none` `postgres:16-alpine` container (`monthlybankqr_restore_test_<ts>`), checking `information_schema.tables`, `users`, and `transactions` row counts.

### 4.2 Off-Site Backup Destination Evaluation
- **Requirement:** Storing `.dump` archives solely on the same host disk leaves data vulnerable to host drive failure or ransomware.
- **Recommended Destination Options (Not Authorized or Configured Yet):**
  1. **AWS S3 / Backblaze B2 / Cloudflare R2 (Object Storage with Object Lock):** Store encrypted `.dump` + `.sha256` copies in a private bucket with server-side encryption (SSE-KMS/AES-256), versioning enabled, 30–90 day lifecycle rules, and write-only/least-privilege upload credentials (preventing deletion of existing backups from compromised app hosts).
  2. **Secondary Encrypted Off-Site NAS / Host:** Sync via `rclone` or `restic` (client-side encrypted repository) after `backup_postgres.py` succeeds.
- **Safety Gate:** Zero financial dumps have been uploaded to any external service.

---

## 5. Production Container Plan

### 5.1 Audited Stage 20.3 Images vs Currently Running Production Containers

| Image / Service | Stage 20.3 Verified Build | Currently Running Prod Container | Rollback Image Tag / Notes |
|---|---|---|---|
| Backend API (`backend`) | `monthlybankqr-backend:stage20_3` (`fe5f969fa8f2`, `1.38GB`) | `monthlybankqr_backend_prod` (`monthlybankqr-backend:latest`, `a28dbb574bee`, healthy) | Retag `a28dbb574bee` as rollback backup before upgrading; `stage20_3` adds `alembic/`, `redis`, and Stage 20.1/20.2 security fixes |
| Scheduler Worker (`scheduler`) | Uses `monthlybankqr-backend:stage20_3` image (`python -m app.worker`) | `monthlybankqr_scheduler_prod` (`monthlybankqr-scheduler:latest`, `37539c8617bc`, healthy) | Rollback tag: `37539c8617bc`; shares DB, Redis, and storage volumes |
| Frontend / Proxy (`frontend`) | `monthlybankqr-frontend:stage20_3` (`6027b5eef258`, `74.8MB`) | `monthlybankqr_frontend_prod` (`monthlybankqr-frontend:latest`, `48564f914167`, no healthcheck) | Rollback tag: `48564f914167`; `stage20_3` adds `/nginx-health` `HEALTHCHECK` & security headers |
| PostgreSQL (`postgres`) | `postgres:16-alpine` (internal `5432` only) | `monthlybankqr_postgres_prod` (healthy, `monthlybankqr_postgres_data`) | Do **not** recreate or prune volume; keep persistent `postgres_data` intact |
| Redis (`redis`) *(new)* | `redis:7-alpine` (`monthlybankqr_redis_prod`, internal `6379` only) | Not running yet | Required in production for shared multi-worker rate limiting (`REDIS_URL=redis://redis:6379/0`) |

### 5.2 Environment Variable Checklist
Prepared in [.env.production.example](../.env.production.example) (placeholders only):
- `APP_ENV=production`, `DEBUG=false`
- `APP_BASE_URL=https://YOUR_DOMAIN_HERE`, `BACKEND_CORS_ORIGINS=https://YOUR_DOMAIN_HERE`
- `SECRET_KEY` (`>= 32` chars random), `DATA_ENCRYPTION_KEY` (valid 32-byte URL-safe base64 Fernet key)
- `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`
- `REDIS_URL=redis://redis:6379/0`
- `AA_PROVIDER` (blank unless licensed AA provider is configured), `AA_WEBHOOK_SECRET`
- `SCHEDULER_POLL_SECONDS=60`, `ALERT_WEBHOOK_URL` (for `scripts/monitor_stack.py`)

### 5.3 Service Health Checks Configured
- **PostgreSQL:** `pg_isready -U ${POSTGRES_USER} -d ${POSTGRES_DB}` (`10s` interval)
- **Redis:** `redis-cli ping` (`10s` interval)
- **Backend:** `urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health')` (`30s` interval)
- **Scheduler:** `/proc/*/cmdline` check for `app.worker` (`30s` interval)
- **Frontend:** `wget -q -O /dev/null http://127.0.0.1:80/nginx-health` (`30s` interval)

---

## 6. Production Database Migration Runbook (Do Not Execute Without Approval)

Based directly on the validated Stage 20.2 rehearsal (`12` tables -> `18` tables, `transactions` `26` -> `29` columns, `20261208_0001 -> 20261208_0002 -> 20261208_0003`):

1. **Snapshot Existing Image Tags & Capture Mandatory Pre-Migration Backup:**
   - Tag currently running images for instant rollback (`docker tag monthlybankqr-backend:latest monthlybankqr-backend:pre_stage21` etc.).
   - Run `python scripts/backup_postgres.py --compose-file docker-compose.prod.yml` and record the `.dump` filename + `.sha256`.
   - Validate restore integrity via `python scripts/test_restore_temp_db.py`.
2. **Pre-Migration Database Verification (Read-Only):**
   - Verify `monthlybankqr_postgres_prod` is healthy (`pg_isready`), record baseline row counts across all 12 existing tables (`users`, `transactions`, `statements`, `reports`, `qr_tokens`, `budgets`, `spending_insights`, `assistant_messages`, `payment_sources`, `revoked_tokens`, `scheduling_configurations`, `scheduled_job_runs`), and confirm `alembic_version` is absent.
3. **Maintenance Mode & Infrastructure Startup:**
   - Stop `backend`, `scheduler`, and `frontend` (leaving `postgres` and its volume untouched) or enable proxy maintenance page.
   - Start `postgres` and `redis`, build/tag updated backend image, and verify `.env` production secrets.
4. **Execute Migrations Step-by-Step:**
   - Run inside the backend container:
     `docker compose -f docker-compose.prod.yml run --rm backend alembic upgrade head`
   - Applies:
     - `20261208_0001`: creates `bank_connections`, `aa_consents`, `sync_audit_logs`, `reconciliation_matches`; adds `source_origin`, `external_txn_id`, `is_reconciled_duplicate` to `transactions`.
     - `20261208_0002`: adds sync scheduling/pause/retry columns to `bank_connections` and `sync_audit_logs`.
     - `20261208_0003`: creates `savings_goals`.
5. **Post-Migration Validation:**
   - Verify `docker compose -f docker-compose.prod.yml run --rm backend alembic current` outputs `20261208_0003 (head)`.
   - Verify `18` tables exist, `transactions` has `29` columns with `0` backfill anomalies, and all 12 pre-existing tables retain identical row counts.
6. **Start Application Services & Run Smoke Tests:**
   - Bring up updated `backend`, `scheduler`, `frontend` (with HTTPS override once TLS certs exist).
   - Verify `GET https://YOUR_DOMAIN_HERE/api/v1/health` returns `database_connected: true`, `scripts/monitor_stack.py` passes all checks, login/overview/statement upload preview/report/QR verification succeed, and `bank-connections` safely returns HTTP `503` if AA is unconfigured.
7. **Rollback & Recovery Procedure:**
   - If application errors occur pre-cutover: stop updated containers and restore rollback container tags.
   - If database schema must be reverted: restore the verified pre-migration `pg_dump` (`pg_restore`) into PostgreSQL (strongly preferred if any new rows exist), or execute `alembic downgrade base` (destructive to Stage 15A–18 tables/columns).

---

## 7. Remaining External Requirements

1. **Real Domain Name & DNS Propagation** (`YOUR_DOMAIN_HERE` -> `<PROD_PUBLIC_IP>`).
2. **Valid TLS 1.2/1.3 Certificates** (`fullchain.pem` and `privkey.pem` from Let's Encrypt or cloud CA).
3. **Populated Production Host `.env`** matching `.env.production.example` (never committed).
4. **Approved Maintenance Window** to execute the migration runbook, deploy Stage 20.3 containers + `redis`, register `MonthlyBankQR_Daily_Postgres_Backup`, and authorize an off-site encrypted backup target + monitoring alert webhook.
5. *(Functional/External)* Official sample files from Indian banks (`HDFC`, `SBI`, `ICICI`, `Axis`, `Kotak`), PhonePe, and Google Pay for `real_format_verified = True` testing, and licensed Account Aggregator credentials if live bank sync is desired.

---

## 8. Master Pre-Deployment & Cutover Checklist

- [ ] Obtain real domain and configure DNS `A`/`AAAA`/`CAA` records.
- [ ] Provision valid TLS certificates and generate host `frontend/nginx.prod.ssl.conf` + `docker-compose.prod.https.override.yml`.
- [ ] Populate production `.env` from `.env.production.example` with fresh secrets (`SECRET_KEY`, `DATA_ENCRYPTION_KEY`, `POSTGRES_PASSWORD`, HTTPS URLs).
- [ ] Run `docker compose -f docker-compose.prod.yml -f docker-compose.prod.https.override.yml config --quiet`.
- [ ] Run pre-migration backup (`scripts/backup_postgres.py`) + isolated restore verification (`scripts/test_restore_temp_db.py`).
- [ ] Execute database migrations (`alembic upgrade head`) and verify `20261208_0003 (head)` + row counts.
- [ ] Deploy updated containers (`postgres`, `redis`, `backend`, `scheduler`, `frontend`) and verify all 5 health checks.
- [ ] Register daily backup task (`scripts/register_daily_backup_task.ps1`), configure off-site backup sync, and enable `scripts/monitor_stack.py` alerting.
- [ ] Execute HTTPS smoke tests (`GET /api/v1/health`, auth, upload, report PDF, QR verify).

**Stage 21A preparation complete; awaiting explicit approval before any production operation.**

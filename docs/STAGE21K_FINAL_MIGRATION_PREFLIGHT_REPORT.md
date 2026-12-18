# STAGE 21K – FINAL PRODUCTION MIGRATION PREFLIGHT REPORT

**Project:** MonthlyBankQR  
**Hosting Scope:** Personal Windows PC only (strictly localhost `127.0.0.1` / `https://monthlybankqr.home.arpa`; no cloud hosting, no public ports)  
**Preflight Timestamp:** 2026-12-18 (UTC backup `20261218_161018`)  
**Stage Type:** Preparation-Only Preflight (No Migrations Executed, No Prod Containers Stopped/Restarted)

---

## 1. Executive Summary

All Stage 21K preflight checks passed without modifying production database records, stopping or restarting running production containers, modifying `.env`, deleting volumes/backups, or running Alembic migrations.

- **Fresh pre-migration backup verified:** `backups/postgres/monthlybankqr_20261218_161018.dump` (`41,158` bytes), SHA-256 verified, `pg_restore --list` verified, and isolated restore test (`scripts/test_restore_temp_db.py`) succeeded (`12` tables, `10` users, `17` transactions).
- **Updated backend image built safely:** `docker compose -f docker-compose.prod.yml build backend` built `monthlybankqr-backend:latest` (`sha256:11f63f1a2a08...`) with `alembic.ini`, migrations `20261208_0001`–`20261208_0003`, and all `17` SQLAlchemy ORM models, while leaving running `monthlybankqr_backend_prod` (`a28dbb574bee`) and all other prod containers untouched.
- **Database isolation, Redis, and HTTPS mounts verified.**

---

## 2. Task 1–4: Production Row Counts, Fresh Backup & Isolated Restore

### Current Production Database Row Counts (`monthlybankqr_postgres_prod` / `monthlybankqr`)
| Table Name | Current Row Count | Expected Post-Migration |
|---|---:|---:|
| `users` | `10` | `10` (preserved) |
| `transactions` | `17` | `17` (preserved + 3 additive columns) |
| `statements` | `1` | `1` (preserved) |
| `reports` | `2` | `2` (preserved) |
| `qr_tokens` | `3` | `3` (preserved) |
| `budgets` | `1` | `1` (preserved) |
| `spending_insights` | `1` | `1` (preserved) |
| `assistant_messages` | `4` | `4` (preserved) |
| `payment_sources` | `0` | `0` |
| `revoked_tokens` | `0` | `0` |
| `scheduled_job_runs` | `0` | `0` |
| `scheduling_configurations` | `0` | `0` |
| **Total (`12` tables)** | **`39`** | **`39` across 12 tables + 5 new tables + `alembic_version` (`18` tables total)** |

### Fresh Preflight Backup & Verification Results
| Check | Result | Observed Details |
|---|---|---|
| Fresh Backup File | **PASS** | `<PROJECT_ROOT>\backups\postgres\monthlybankqr_20261218_161018.dump` (`41,158` bytes) |
| Sidecar Checksum File | **PASS** | `backups\postgres\monthlybankqr_20261218_161018.dump.sha256` |
| SHA-256 Digest Match | **PASS** | `670a1a217a29e426b70e04a599660442eb0d730f452c2964f34ee2d44080e2f9` (`scripts/backup_postgres.py` and `Get-FileHash` match identically; `pruned=0`) |
| `pg_restore --list` | **PASS** | Exit `0`, `92` output lines (`81` TOC entries, all 12 tables and data present) |
| Isolated Restore Test | **PASS** | `backend\.venv\Scripts\python.exe scripts\test_restore_temp_db.py --file backups\postgres\monthlybankqr_20261218_161018.dump` -> `RESTORE_TEST_SUCCESS` (`tables=12, users=10, transactions=17`) |

---

## 3. Task 5–10: Compose Isolation, Updated Image, Redis & Local HTTPS Verification

### Production vs. Development Database Separation
| Environment | Container | Host Port Exposure | Docker Volume | Compose `DATABASE_URL` Target |
|---|---|---|---|---|
| **Development** ([`docker-compose.yml`](../docker-compose.yml) / dev stack) | `monthlybankqr_postgres_dev` | `5435->5432/tcp` | `monthlybankqr_postgres_dev_data` | `localhost:5435` (`.env`) |
| **Production** ([`docker-compose.prod.yml`](../docker-compose.prod.yml)) | `monthlybankqr_postgres_prod` | **None (`PortBindings={}`)** — internal Docker network only | `monthlybankqr_postgres_data` | `postgres:5432/monthlybankqr` (explicitly overridden in `docker-compose.prod.yml` lines 80 & 132) |

### Updated Backend Docker Image Verification (`monthlybankqr-backend:latest`)
- Built safely via `docker compose -f docker-compose.prod.yml build backend` (`BUILD_EXIT=0`, `sha256:11f63f1a2a08...`).
- Verified inside `monthlybankqr-backend:latest`:
  - `/app/alembic.ini` present.
  - `/app/alembic/versions/` contains `0001_stage15a_bank_upi_foundation.py`, `0002_stage15d_auto_bank_sync.py`, `0003_stage18_savings_goals.py`.
  - `alembic history` prints `<base> -> 20261208_0001 -> 20261208_0002 -> 20261208_0003 (head)`.
  - All `17` ORM models imported cleanly (`AAConsent`, `AssistantMessage`, `BankConnection`, `Budget`, `PaymentSource`, `QRToken`, `ReconciliationMatch`, `Report`, `RevokedToken`, `SavingsGoal`, `ScheduleConfig`, `ScheduledJobRun`, `SpendingInsight`, `Statement`, `SyncAuditLog`, `Transaction`, `User`).
- Running production containers verified untouched (`monthlybankqr_backend_prod` on `a28dbb574bee`, `monthlybankqr_scheduler_prod`, `monthlybankqr_frontend_prod`, `monthlybankqr_postgres_prod` all still `Up About an hour`).

### Redis & Local HTTPS Mount Verification
- **Redis ([`docker-compose.prod.yml`](../docker-compose.prod.yml#L32-L45)):** `redis:7-alpine`, internal-only network (no host ports), `--appendonly no --save "" --maxmemory 128mb --maxmemory-policy allkeys-lru`, `healthcheck: redis-cli ping`, required healthy (`condition: service_healthy`) before `backend` and `scheduler` start. [`backend/app/core/rate_limit.py`](../backend/app/core/rate_limit.py#L126-L148) fails closed (`HTTP 503`) in production if Redis is unreachable.
- **Local HTTPS & Nginx Mounts ([`docker-compose.prod.local-https.override.yml`](../docker-compose.prod.local-https.override.yml), [`frontend/nginx.local.ssl.conf`](../frontend/nginx.local.ssl.conf)):**
  - `certs\fullchain.pem` (`True`), `certs\privkey.pem` (`True`), `frontend\nginx.local.ssl.conf` (`True`).
  - `docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml config --quiet` exited `0` (ports strictly `127.0.0.1:80` and `127.0.0.1:443`).

---

## 4. Task 11: Exact Approved Production Migration & Cutover Commands (DO NOT RUN WITHOUT APPROVAL)

### Step A – Safely Stop Legacy Writers (`postgres` stays running)
```powershell
docker compose -f docker-compose.prod.yml stop backend scheduler frontend
```
*Expected result:* `monthlybankqr_backend_prod`, `monthlybankqr_scheduler_prod`, and `monthlybankqr_frontend_prod` stop cleanly; zero writes occur to `monthlybankqr_postgres_prod`.

*(Optional final check if production received traffic between preflight and cutover: verify row counts or re-run `backend\.venv\Scripts\python.exe scripts\backup_postgres.py`.)*

### Step B – Build Remaining Cutover Images & Start Database + Redis
```powershell
docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml build scheduler frontend
docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml up -d postgres redis
docker ps --filter name=monthlybankqr_ --format "table {{.Names}}\t{{.Status}}"
```
*Expected result:* `monthlybankqr_postgres_prod` is `(healthy)` and `monthlybankqr_redis_prod` is `(healthy)`.

### Step C – Run `alembic upgrade head` Exactly Once
```powershell
docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml run --rm --no-deps backend alembic upgrade head
docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml run --rm --no-deps backend alembic current
```
*Expected result:* Runs `20261208_0001` -> `20261208_0002` -> `20261208_0003` cleanly; `alembic current` prints `20261208_0003 (head)`.

### Step D – Verify `18` Tables & All `39` Existing Production Rows Preserved
```powershell
docker exec monthlybankqr_postgres_prod psql -U monthlybankqr_user -d monthlybankqr -t -A -c "SELECT count(*) FROM information_schema.tables WHERE table_schema='public';"
docker exec monthlybankqr_postgres_prod psql -U monthlybankqr_user -d monthlybankqr -t -A -c "SELECT version_num FROM alembic_version;"
docker exec monthlybankqr_postgres_prod psql -U monthlybankqr_user -d monthlybankqr -c "SELECT 'users' AS tbl, COUNT(*) FROM users UNION ALL SELECT 'transactions', COUNT(*) FROM transactions UNION ALL SELECT 'statements', COUNT(*) FROM statements UNION ALL SELECT 'reports', COUNT(*) FROM reports UNION ALL SELECT 'qr_tokens', COUNT(*) FROM qr_tokens UNION ALL SELECT 'budgets', COUNT(*) FROM budgets UNION ALL SELECT 'spending_insights', COUNT(*) FROM spending_insights UNION ALL SELECT 'assistant_messages', COUNT(*) FROM assistant_messages UNION ALL SELECT 'bank_connections', COUNT(*) FROM bank_connections UNION ALL SELECT 'aa_consents', COUNT(*) FROM aa_consents UNION ALL SELECT 'sync_audit_logs', COUNT(*) FROM sync_audit_logs UNION ALL SELECT 'reconciliation_matches', COUNT(*) FROM reconciliation_matches UNION ALL SELECT 'savings_goals', COUNT(*) FROM savings_goals ORDER BY tbl;"
```
*Expected result:* `18` public tables, `version_num = 20261208_0003`, `users=10`, `transactions=17`, `statements=1`, `reports=2`, `qr_tokens=3`, `budgets=1`, `spending_insights=1`, `assistant_messages=4`, and `0` rows in the `5` new tables.

### Step E – Start Updated HTTPS Application Stack
```powershell
docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml up -d
docker ps --filter name=monthlybankqr_ --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
```
*Expected result:* All 5 containers (`postgres`, `redis`, `backend`, `scheduler`, `frontend`) are `Up (healthy)`; only `frontend` exposes `127.0.0.1:80->80/tcp` and `127.0.0.1:443->443/tcp`.

### Step F – Post-Cutover Smoke Tests (Health, Login, Dashboard, Statement, PDF, QR)
Run strictly against `https://monthlybankqr.home.arpa` after Step E:
1. **Health & HTTP->HTTPS Redirect:**
   ```powershell
   Invoke-WebRequest -Uri "https://monthlybankqr.home.arpa/nginx-health" -UseBasicParsing
   (Invoke-WebRequest -Uri "https://monthlybankqr.home.arpa/api/v1/health" -UseBasicParsing).Content
   & curl.exe --noproxy "*" -sS -o NUL -w "HTTP_CODE=%{http_code} REDIRECT=%{redirect_url}`n" "http://monthlybankqr.home.arpa/api/v1/health"
   ```
   *Expected:* `/nginx-health` `200 ok`; `/api/v1/health` `{"status":"ok","app_name":"MonthlyBankQR","environment":"production","database_connected":true}`; HTTP `301` -> `https://monthlybankqr.home.arpa/api/v1/health`.
2. **Login & Authenticated Dashboard / Statements / Reports / QR Smoke Test (existing account or disposable synthetic test user cleaned up or isolated):**
   - `POST https://monthlybankqr.home.arpa/api/v1/auth/login` -> `200` with `access_token`, then `GET /api/v1/auth/me` (`200`).
   - `GET https://monthlybankqr.home.arpa/api/v1/analytics/overview` and `GET /api/v1/transactions/summary` -> `200`.
   - `GET https://monthlybankqr.home.arpa/api/v1/statements` (and optional `POST /api/v1/statements/upload` on synthetic test account) -> `200` / `201`.
   - `GET https://monthlybankqr.home.arpa/api/v1/reports`, `POST /api/v1/reports/generate`, and `GET /api/v1/reports/{report_id}/download` -> `200` PDF bytes (`%PDF-`).
   - `POST https://monthlybankqr.home.arpa/api/v1/qr/generate` -> `201`, verify QR URL starts with `https://monthlybankqr.home.arpa`, and verify `GET https://monthlybankqr.home.arpa/api/v1/qr/verify/{token}` -> `200`.

---

## 5. Task 12: Exact Recovery Commands Using Fresh Backup (`monthlybankqr_20261218_161018.dump`)

If cutover or post-migration verification fails, restore the pre-migration backup (`monthlybankqr_20261218_161018.dump`) instead of running `alembic downgrade`:

```powershell
# 1. Stop writers & frontend immediately (keep postgres running)
docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml stop backend scheduler frontend

# 2. Verify fresh backup checksum and TOC
Get-FileHash backups\postgres\monthlybankqr_20261218_161018.dump -Algorithm SHA256
Get-Content backups\postgres\monthlybankqr_20261218_161018.dump.sha256
cmd /c "docker exec -i monthlybankqr_postgres_prod pg_restore --list < backups\postgres\monthlybankqr_20261218_161018.dump"

# 3. Restore into a staging recovery DB inside monthlybankqr_postgres_prod and validate counts
docker exec monthlybankqr_postgres_prod psql -U monthlybankqr_user -d postgres -c "CREATE DATABASE monthlybankqr_recovery;"
cmd /c "docker exec -i monthlybankqr_postgres_prod pg_restore -U monthlybankqr_user -d monthlybankqr_recovery --no-owner --no-privileges --exit-on-error < backups\postgres\monthlybankqr_20261218_161018.dump"
docker exec monthlybankqr_postgres_prod psql -U monthlybankqr_user -d monthlybankqr_recovery -c "SELECT count(*) AS tables FROM information_schema.tables WHERE table_schema='public';"
docker exec monthlybankqr_postgres_prod psql -U monthlybankqr_user -d monthlybankqr_recovery -c "SELECT (SELECT count(*) FROM users) AS users, (SELECT count(*) FROM transactions) AS txns;"

# 4. Terminate active clients and atomically swap databases
docker exec monthlybankqr_postgres_prod psql -U monthlybankqr_user -d postgres -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname IN ('monthlybankqr','monthlybankqr_recovery') AND pid <> pg_backend_pid();"
docker exec monthlybankqr_postgres_prod psql -U monthlybankqr_user -d postgres -c "ALTER DATABASE monthlybankqr RENAME TO monthlybankqr_failed_cutover;"
docker exec monthlybankqr_postgres_prod psql -U monthlybankqr_user -d postgres -c "ALTER DATABASE monthlybankqr_recovery RENAME TO monthlybankqr;"

# 5. If rolling back application containers too, start prior image IDs (a28dbb574bee / 37539c8617bc / 48564f914167)
```

---

## 6. Risks & Safety Confirmation

- **Risks:** Brief ~1–2 minute application downtime between Step A (`stop`) and Step E (`up -d`); if any new production rows are written between `16:10:18 UTC` and Step A, re-run `scripts\backup_postgres.py` right after Step A before Step C.
- **Safety Confirmation:** No Alembic upgrade/downgrade was executed, no production containers were stopped/restarted, no production DB schema/rows were modified, no Docker volumes/backups were deleted, no secrets were regenerated, and no ports were exposed publicly.

**Stopped after Stage 21K preflight. Waiting for your explicit approval before executing the production migration and service cutover.**

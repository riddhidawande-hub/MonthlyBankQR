# MonthlyBankQR — Stage 21D Personal Windows PC Deployment Preparation Report

**Stage:** 21D — Personal Windows PC Deployment Preparation (Preparation Only)  
**Date:** 2026-12-18  
**Target Hosting Platform:** Owner's Personal Windows 11 PC (`Intel Core 5 210H`, 8 cores / 12 threads, 23.64 GB RAM, 89.57 GB free SSD on `C:`).  
**Safety Compliance:** Production PostgreSQL (`monthlybankqr_postgres_prod`), running production containers (`monthlybankqr_*_prod`), persistent Docker volumes, and existing backup archives were **not** modified or deleted. Production migrations were **not** run, and scheduled Windows tasks were **not** registered pending explicit approval.

---

## 1. Completed Preparation Work

### 1.1 Personal PC Hardware-Tuned Docker Compose (`docker-compose.prod.yml`)
Updated [docker-compose.prod.yml](../docker-compose.prod.yml) (definition prepared cleanly; running containers not replaced yet) and [.env.production.example](../.env.production.example):
- **Uvicorn Worker Count (`--workers 3`):** Tuned to `3` API workers instead of `2` (under-utilized) or `4` (which saturated 100% of host threads and reached `81/100` DB connections in Stage 21B.1), preserving ~25%–50% Windows host CPU responsiveness alongside database, Redis, and desktop tasks.
- **Explicit PostgreSQL Connection Pool Budget (`max_connections = 100`):**
  - `backend` (`3` workers × (`DB_POOL_SIZE=8` + `DB_MAX_OVERFLOW=8`)): maximum **`48`** connections.
  - `scheduler` (`1` worker × (`DB_POOL_SIZE=4` + `DB_MAX_OVERFLOW=4`)): maximum **`8`** connections.
  - **Total Maximum App Connections:** **`56 / 100`**, preserving **`44` connections (44% headroom)** for PostgreSQL superuser slots, `pg_dump` backups, Alembic migrations, and diagnostics.
- **Container Resource Guardrails & Log Rotation:**
  - Memory limits totaling `5.5 GiB` inside Docker Desktop's `11.50 GiB` allocation (`postgres: 1g`, `redis: 256m`, `backend: 3g`, `scheduler: 1g`, `frontend: 256m`) and CPU caps (`postgres: 2.0`, `redis: 0.5`, `backend: 6.0`, `scheduler: 2.0`, `frontend: 1.0`).
  - Added `json-file` log rotation (`max-size: 10m`, `max-file: 5`) across all 5 containers.
  - Configured Redis memory ceiling (`--maxmemory 128mb --maxmemory-policy allkeys-lru`), `restart: unless-stopped`, and health checks across all 5 services.
- **Default Localhost Network Binding:**
  - Bound frontend edge strictly to `${BIND_HOST:-127.0.0.1}:${FRONTEND_PORT:-80}:80` (localhost-only by default); PostgreSQL (`5432`), Redis (`6379`), and Uvicorn (`8000`) remain internal to Docker network with zero host/LAN exposure.

### 1.2 Windows Boot Recovery & Health Monitoring Script Prepared
- Created [register_pc_recovery_tasks.ps1](../scripts/register_pc_recovery_tasks.ps1) (unregistered preparation script; syntax validated `0` errors) to configure:
  1. `MonthlyBankQR_Stack_Health_Monitor`: runs `scripts/monitor_stack.py` every 5 minutes.
  2. `MonthlyBankQR_PC_Boot_Recovery`: verifies Compose stack readiness 90 seconds after Windows startup once Docker Desktop initializes `restart: unless-stopped` containers.

---

## 2. Personal PC Benchmark Results (`--workers 3`, `DB_POOL_SIZE=8`, `DB_MAX_OVERFLOW=8`)

Executed in an isolated temporary container stack (`monthlybankqr_lt_*_21d` on `127.0.0.1:8090`, 13 full-workflow API calls per user, `$2b$12$` `bcrypt` + Redis rate limiting enabled):

| Concurrent Users | Total Requests | Throughput (RPS) | Avg Latency (ms) | P95 (ms) | P99 (ms) | Error Rate | Backend CPU (mid) | Backend Mem | PG Conns (peak / max) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **10** | 130 | 21.97 | 439.0 | 2,462.50 | 2,623.23 | **0.0%** | 1.07% | 664.0 MiB | 21 / 100 |
| **25** | 325 | 35.43 | 670.4 | 4,017.52 | 4,045.95 | **0.0%** | 584.04% | 703.0 MiB | 25 / 100 |
| **50** | 650 | 39.45 | 1,175.7 | 4,316.63 | 6,542.71 | **0.0%** | 596.19% | 772.7 MiB | 47 / 100 |
| **100** | 1,300 | 34.91 | 2,689.2 | 9,073.79 | 14,925.68 | **0.0%** | **604.88%** *(6-CPU cap)* | **861.7 MiB** | **49 / 100** |

*(At 100 concurrent simultaneous full-workflow users, `--workers 3` bounded CPU safely at ~50% of the host PC and kept PostgreSQL connections at `49/100`; tail latency reaches `P95=9.07s` during simultaneous auth+PDF bursts, making ~50–75 staggered college users comfortable and 100 simultaneous full-burst users the upper limit without async auth/PDF queueing.)*

---

## 3. Database Migration Plan (`20261208_0001` -> `20261208_0003`)

- **Current Read-Only Comparison:**
  - Production (`monthlybankqr_postgres_prod`): **`12` tables**, no `alembic_version`, `max_connections = 100` (untouched).
  - Development (`monthlybankqr_postgres_dev`): **`18` tables**, `alembic_version = 20261208_0003`, `max_connections = 100`.
- **Approved Execution Sequence (Do Not Execute Without Approval):**
  1. Run `python scripts/backup_postgres.py --compose-file docker-compose.prod.yml` and confirm `.dump.sha256`.
  2. Run `python scripts/test_restore_temp_db.py` to validate isolated recovery before altering schema.
  3. Stop app containers (`backend`, `scheduler`, `frontend`), leaving `postgres` and `postgres_data` running.
  4. Bring up `redis` and run `docker compose -f docker-compose.prod.yml run --rm backend alembic upgrade head` (`20261208_0001` -> `20261208_0002` -> `20261208_0003`).
  5. Verify `alembic current == 20261208_0003 (head)`, `18` tables, `29` `transactions` columns, and zero row loss across all `12` pre-existing tables.
  6. **Rollback Procedure:** If issues arise, stop updated app containers and restore the verified pre-migration `pg_dump` via `pg_restore` (or `alembic downgrade base` only if no new Stage 15A–18 data needs retention).

---

## 4. Backup, Checksum & Recovery Status

- **Isolated Restore Validation Executed (Stage 21D):**
  - Command: `python scripts/test_restore_temp_db.py --file backups\postgres\monthlybankqr_20261208_161037.dump`
  - Result: **`2026-12-18T13:24:56Z [RESTORE_TEST_SUCCESS]`** (`tables=12, users=10, transactions=17`, SHA-256 checksum verified inside isolated `--network none` temporary container).
- **Backup Location & Retention:** Stored outside Docker volumes at `backups/postgres/` with `.sha256` sidecars, 30-day pruning, and `backups/logs/backup.log`.
- **Scheduled Task Status:** `scripts/register_daily_backup_task.ps1` and `scripts/register_pc_recovery_tasks.ps1` are syntax-validated (`ps_errs:0,0`) and ready to register **immediately upon your approval** (`MonthlyBankQR_Daily_Postgres_Backup` daily `02:00`, plus 5-min health monitor & boot check).

---

## 5. Local Access, Windows Startup & Controlled College LAN Security

### 5.1 Windows PC Startup & Uptime Prerequisites
- Enable **Docker Desktop -> Settings -> General -> Start Docker Desktop when you sign in to your computer** so `restart: unless-stopped` brings up all 5 containers automatically after reboots.
- Set Windows Power Plan on AC power to **Never sleep / Never hibernate** during active hosting hours.
- **Keep `monthlybankqr_postgres_prod` untouched** during updates (never run `docker compose down -v`).

### 5.2 Localhost vs Controlled College LAN Access
- **Default (`BIND_HOST=127.0.0.1`):** Accessible exclusively on the owner's PC (`http://127.0.0.1`).
- **Controlled College LAN Access (Optional, Requires Explicit Setup):**
  - Only bind `BIND_HOST=<PC_STATIC_LAN_IP>` (or use a trusted local reverse proxy / Tailscale / internal CA TLS).
  - Add a **Windows Defender Firewall** inbound rule on TCP `443` (or `80` for local-only HTTP testing) restricted strictly to the trusted college LAN subnet (e.g. `RemoteAddress = 10.x.x.0/16` or `192.168.x.0/24`), blocking all other profiles (`Public`) and keeping ports `5432`, `6379`, and `8000` closed.
  - Tune `AUTH_REGISTER_IP_LIMIT` (e.g. `60`) in `.env` if an entire classroom registers behind one campus Wi-Fi NAT gateway.
- **Critical `APP_ENV=production` Guard Note:** `config.py` (`validate_production_security()`) and `qr_service.py` strictly reject `http://` and `localhost` / `127.0.0.1` in `APP_BASE_URL` when `APP_ENV=production`. For **true `APP_ENV=production` mode on a personal PC**, you must provide a real or internal HTTPS hostname (e.g., via local TLS/reverse proxy + trusted root/CA cert on the PC or college LAN). Plain `http://localhost` requires `APP_ENV=development` (or staging) until HTTPS is active.

---

## 6. Security Risks & Remaining Blockers

### Critical Blockers (Must Be Executed/Resolved With Approval Before Live Cutover)
1. **Production Database Migration (`12 -> 18` tables):** Unapplied on `monthlybankqr_postgres_prod`.
2. **TLS / HTTPS `APP_BASE_URL` Requirement for `APP_ENV=production`:** No TLS certificate or `https://` `APP_BASE_URL` is configured yet (`docker-compose.prod.yml` requires HTTPS `APP_BASE_URL` and `DATA_ENCRYPTION_KEY` in `.env`).
3. **Production Containers Not Yet Redeployed With Updated Compose (`--workers 3` + `redis`):** Live `monthlybankqr_*_prod` still run pre-Stage 20.1 builds.

### High Priority Operational Risks
4. **Windows Scheduled Tasks Not Registered Yet:** `register_daily_backup_task.ps1` and `register_pc_recovery_tasks.ps1` await execution approval; backups also remain on local PC disk (periodic copy to an external USB drive or owner-approved encrypted backup medium is recommended).
5. **Unverified Real Bank/UPI Export Formats & Unconfigured AA:** Synthetic fixtures pass, while official Indian bank/UPI formats (`real_format_verified = False`) and Account Aggregator credentials (`HTTP 503`) remain pending.

---

## 7. Regression Checks & Final GO / NO-GO Decision

- **Compose Config Validation:** `docker compose -f docker-compose.prod.yml config --quiet` exited **`0`**; HTTPS override template syntax exited **`0`**.
- **PowerShell Syntax Validation:** `0` parser errors on both `register_daily_backup_task.ps1` and `register_pc_recovery_tasks.ps1`.
- **Isolated Restore Verification:** `[RESTORE_TEST_SUCCESS]` on `monthlybankqr_20261208_161037.dump` (`tables=12, users=10, transactions=17`).
- **Backend Test Suite (`monthlybankqr_postgres_dev`):** **79 passed, 1 warning in 73.26s** (exit `0`).
- **Frontend Production Build:** `tsc -b && vite build` exited **`0`**.

### Final Decision: **`NO-GO` (Preparation Complete — Ready for Approved Controlled Cutover)**

The personal Windows PC deployment configuration, 3-worker / 56-connection pool budget, backup restore verification, and recovery scripts are **validated and ready**, **but live cutover remains `NO-GO`** until you explicitly approve:
1. Pre-migration backup + `alembic upgrade head` on `monthlybankqr_postgres_prod`,
2. `.env` TLS/HTTPS hostname configuration (`APP_BASE_URL`, `BACKEND_CORS_ORIGINS`, `DATA_ENCRYPTION_KEY`),
3. Rebuilding & starting the updated `docker-compose.prod.yml` stack (`postgres`, `redis`, `backend` 3 workers, `scheduler`, `frontend` localhost-bound), and
4. Registering the Windows backup & health-monitoring scheduled tasks.

Stopped here as instructed and awaiting your explicit approval.

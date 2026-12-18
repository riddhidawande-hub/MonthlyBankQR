# MonthlyBankQR — Stage 21E Final Pre-Cutover Safety Verification Report

**Stage:** 21E — Final Pre-Cutover Safety Verification (Read-Only & Preparation Only)  
**Date:** 2026-12-18  
**Hosting Target:** Owner's Personal Windows 11 PC (`BIND_HOST=127.0.0.1` default; optional controlled college LAN only).  
**Safety Compliance:** Production PostgreSQL (`monthlybankqr_postgres_prod`), running production containers (`monthlybankqr_*_prod`), `.env` files, Docker volumes, existing backup archives, and Windows Task Scheduler were **not** modified. Zero secrets are printed below.

---

## 1. Database Migration Safety Verification

### 1.1 Read-Only Production vs Development Inspection
- **Production (`monthlybankqr_postgres_prod`):** **`12` tables**, `alembic_version` absent, `max_connections = 100`. Preserved records verified: `users=10`, `transactions=17`, `statements=1`, `reports=2`, `qr_tokens=3`, `budgets=1`, `spending_insights=1`, `assistant_messages=4`.
- **Development (`monthlybankqr_postgres_dev`):** **`18` tables**, Alembic head **`20261208_0003`**, `0` encrypted `aa_consents` rows.
- **Compatibility & Irreversibility Analysis (`20261208_0001` -> `20261208_0002` -> `20261208_0003`):**
  - All three migrations are **additive-only** (`create_table` + `add_column` with non-destructive defaults `source_origin='statement_upload'`, `is_reconciled_duplicate=false`). Zero existing rows are modified or deleted (verified in Stage 20.2 rehearsal).
  - **Irreversible Risk Notice:** `alembic downgrade` drops the 5 Stage 15A/18 tables (`bank_connections`, `aa_consents`, `sync_audit_logs`, `reconciliation_matches`, `savings_goals`) and 3 `transactions` columns (`source_origin`, `external_txn_id`, `is_reconciled_duplicate`). Any new data saved into those tables/columns post-cutover would be lost on downgrade; full recovery relies on the pre-migration `pg_dump`.

### 1.2 Exact Production Migration Commands (Execute Only After Approval)
```powershell
# 1. Verify production DB health before backup/migration
docker exec monthlybankqr_postgres_prod pg_isready -U monthlybankqr_user -d monthlybankqr

# 2. Take mandatory pre-migration backup & test-restore in isolated temporary DB (see Section 5)

# 3. Stop app workers while leaving postgres container & postgres_data volume running
docker compose -f docker-compose.prod.yml stop frontend backend scheduler

# 4. Build updated backend image (contains alembic.ini & alembic/) and start postgres + redis
docker compose -f docker-compose.prod.yml up -d --build postgres redis

# 5. Apply sequential migrations 20261208_0001 -> 20261208_0002 -> 20261208_0003
docker compose -f docker-compose.prod.yml run --rm backend alembic upgrade head

# 6. Verify revision == 20261208_0003 (head), 18 tables, and 29 transactions columns
docker compose -f docker-compose.prod.yml run --rm backend alembic current
```

---

## 2. Encryption & Secrets Safety Check (Read-Only)

Verified against `.env` (no values exposed, existing key untouched):
- **`DATA_ENCRYPTION_KEY`:** Present (`True`), length = `44` ASCII characters (valid URL-safe base64 Fernet format), in-memory Fernet encrypt/decrypt roundtrip = **`True`**. **CRITICAL SAFETY RULE:** Never overwrite or regenerate `DATA_ENCRYPTION_KEY` over the existing key once any provider tokens or encrypted blobs are stored.
- **`SECRET_KEY`:** Present and satisfies `>= 32` characters (`secret_len_ok = True`).
- **`APP_BASE_URL`:** **`False` (NOT YET DEFINED IN `.env`)** — pre-cutover blocker for `APP_ENV=production`.
- **`BACKEND_CORS_ORIGINS`:** Present (`True`; must match the HTTPS origin before production launch).
- **`REDIS_URL`:** Absent in `.env`, safely defaulted inside Docker Compose to `redis://redis:6379/0`.
- **`AA_PROVIDER`:** Unset (`False`), keeping `UnconfiguredAAAdapter` safely returning HTTP `503`.

---

## 3. Docker Deployment & Rollback Verification

### 3.1 Five Production Services (`docker-compose.prod.yml`, validated exit `0`)
| Service | Workers / Role | Pool / Memory / CPU Limits | Binding | Restart & Healthcheck |
|---|---|---|---|---|
| `postgres` (`postgres:16-alpine`) | Primary DB (`max_connections=100`) | `1g` / `2.0` CPUs | Internal `5432` only | `unless-stopped`, `pg_isready` |
| `redis` (`redis:7-alpine`) | Rate-limit store (`allkeys-lru`) | `256m` (`128mb` max) / `0.5` CPU | Internal `6379` only | `unless-stopped`, `redis-cli ping` |
| `backend` | `uvicorn --workers 3` (`--proxy-headers`) | `DB_POOL_SIZE=8`, `DB_MAX_OVERFLOW=8` (`48` max conns), `3g` / `6.0` CPUs | Internal `8000` only | `unless-stopped`, `/api/v1/health` |
| `scheduler` | `python -m app.worker` | `DB_POOL_SIZE=4`, `DB_MAX_OVERFLOW=4` (`8` max conns), `1g` / `2.0` CPUs | Internal only | `unless-stopped`, `/proc/*/cmdline` |
| `frontend` (`nginx:1.27-alpine`) | Reverse proxy + SPA | `256m` / `1.0` CPU | `${BIND_HOST:-127.0.0.1}:80:80` | `unless-stopped`, `/nginx-health` |
- **Total Maximum Connections:** `48` (API) `+ 8` (scheduler) = **`56 / 100`** (`44%` spare headroom). All 5 services enforce `json-file` log rotation (`10m × 5`).

### 3.2 Exact Deployment & Rollback Commands (Execute Only After Approval)
```powershell
# PRE-CUTOVER TAG SNAPSHOT (save currently running image IDs for rollback)
docker tag monthlybankqr-backend:latest monthlybankqr-backend:pre_cutover
docker tag monthlybankqr-frontend:latest monthlybankqr-frontend:pre_cutover
docker tag monthlybankqr-scheduler:latest monthlybankqr-scheduler:pre_cutover

# DEPLOYMENT (after .env HTTPS/APP_BASE_URL + DB migration step 1.2)
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml ps
backend\.venv\Scripts\python.exe scripts\monitor_stack.py --base-url https://YOUR_LOCAL_OR_LAN_HOST

# EMERGENCY ROLLBACK (never use docker compose down -v!)
docker compose -f docker-compose.prod.yml stop frontend backend scheduler
# If reverting schema & full DB snapshot from pre-migration backup:
Get-Content backups\postgres\<PRE_CUTOVER_DUMP>.dump -Encoding Byte -ReadCount 0 | Out-Null # verify file present
docker exec -i monthlybankqr_postgres_prod pg_restore -U monthlybankqr_user -d monthlybankqr --clean --if-exists --no-owner --no-privileges < backups\postgres\<PRE_CUTOVER_DUMP>.dump
# Restore prior container tags if reverting image build
docker tag monthlybankqr-backend:pre_cutover monthlybankqr-backend:latest
docker tag monthlybankqr-frontend:pre_cutover monthlybankqr-frontend:latest
docker tag monthlybankqr-scheduler:pre_cutover monthlybankqr-scheduler:latest
docker compose -f docker-compose.prod.yml up -d
```

---

## 4. HTTPS & Local / Controlled LAN Determination

- **Is HTTPS necessary?**
  - **Strict localhost (`127.0.0.1`):** Cryptographically low sniffing risk on loopback alone, **but `APP_ENV=production` in `config.py` and `qr_service.py` hard-blocks `http://` and `localhost`/`127.0.0.1`**, refusing startup/QR generation unless `https://` and a non-localhost `APP_BASE_URL` are provided.
  - **Controlled College LAN:** **YES — mandatory for security.** Plain HTTP over shared Wi-Fi/LAN exposes JWTs, login passwords, and financial PDFs/CSVs.
- **Safe Personal-PC LAN Setup (Without Public Internet / Fake Domain):**
  1. Generate a locally trusted internal TLS certificate (e.g., internal CA / `mkcert` for the PC's LAN hostname or static LAN IP) mounted via `nginx.prod.ssl.conf` + `docker-compose.prod.https.override.yml` on port `443`.
  2. Set `BIND_HOST=<PC_LAN_IP>`, `APP_BASE_URL=https://<LAN_HOSTNAME>`, and `BACKEND_CORS_ORIGINS=https://<LAN_HOSTNAME>` in `.env`.
  3. Restrict Windows Defender Firewall port `443` strictly to the trusted LAN subnet; keep `5432`, `6379`, `8000` closed and zero router port-forwarding.

---

## 5. Backup & Recovery Verification

- **Verified Existing Checksum:** `backups/postgres/monthlybankqr_20261208_161037.dump` SHA-256 matches `2acdf1de2b54fd5b3dd38aeabb9193c8e32477c03b18cefbff274da4f12548e8`.
- **Scheduled Task State:** `Get-ScheduledTask -TaskName "MonthlyBankQR*"` count = **`0`** (not registered yet).
- **Exact Backup, Verification & Task Registration Commands (Execute Upon Approval):**
```powershell
# 1. Create fresh backup + SHA-256 sidecar + pg_restore --list validation
backend\.venv\Scripts\python.exe scripts\backup_postgres.py --compose-file docker-compose.prod.yml

# 2. Verify SHA-256 and restore into isolated temporary DB (--network none)
backend\.venv\Scripts\python.exe scripts\test_restore_temp_db.py

# 3. Register daily backup task (02:00) & 5-min stack monitor + boot recovery (run elevated once approved)
powershell -ExecutionPolicy Bypass -File scripts\register_daily_backup_task.ps1
powershell -ExecutionPolicy Bypass -File scripts\register_pc_recovery_tasks.ps1
```

---

## 6. Remaining Risks & Final GO / NO-GO Decision

### Critical Remaining Cutover Blockers
1. **`.env` Missing `APP_BASE_URL` (HTTPS):** Required by `docker-compose.prod.yml` and `validate_production_security()` (`APP_ENV=production`) before Compose startup can succeed.
2. **Production DB Still at `12`-Table Pre-Stage 15A Baseline:** Pending approved backup + `alembic upgrade head`.
3. **Production Containers Still Pre-Stage 20.1 Without `redis`:** Must rebuild/start updated stack after `.env` + migration.

### High / Medium Operational Risks
4. **Windows Scheduled Backup & Recovery Tasks Unregistered (`0` active):** Run registration scripts immediately at cutover + periodically copy `.dump` + `.sha256` to an offline USB/external backup drive.
5. **Unverified Real Bank/UPI Export Formats (`real_format_verified=False`) & Unconfigured AA (`HTTP 503`):** Use CSV/XLSX/text-PDF imports as primary workflow until real user samples validate each parser.
6. **PC Power & Windows Updates:** Host sleep or automatic Windows reboots interrupt availability until Sleep=Never on AC and Docker Desktop auto-start are enabled.

### Final Decision: **`NO-GO`**

Safety verification is complete and all pre-cutover commands, encryption keys (`fernet_roundtrip=True`), container resource/connection budgets (`56/100`), and backup/restore tooling are **verified ready**, **but production cutover remains `NO-GO`** until `.env` has a valid `https://` `APP_BASE_URL` / matching TLS setup for `APP_ENV=production` and you explicitly authorize running the pre-migration backup, `alembic upgrade head`, container deployment, and scheduled task registration.

**Stopped here per Stage 21E rules; awaiting explicit approval before any production operations.**

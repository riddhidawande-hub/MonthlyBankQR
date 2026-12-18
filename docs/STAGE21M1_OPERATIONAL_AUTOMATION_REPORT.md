# STAGE 21M.1 – OPERATIONAL AUTOMATION & RECOVERY REPORT

**Project:** MonthlyBankQR  
**Hosting Scope:** Personal Windows PC only (`https://monthlybankqr.home.arpa`, strictly `127.0.0.1`)  
**Completion Date:** 2026-12-18  
**Status:** **COMPLETED — Operational Automation, Strict HTTPS Monitoring, Windows Logon Recovery, Daily Backups, and Periodic Isolated Restore Verification Active & Verified**

---

## 1. Files Created or Modified

| File | Change Summary |
|---|---|
| [`scripts/monitor_stack.py`](../scripts/monitor_stack.py) | Switched default `--base-url` to `https://monthlybankqr.home.arpa`; added strict TLS verification using `mkcert -CAROOT\rootCA.pem` (`CERT_REQUIRED`, `check_hostname=True`, no proxy interception); added `monthlybankqr_redis_prod` health check alongside `postgres`, `backend`, `scheduler`, and `frontend` (`5/5` services) |
| [`scripts/pc_boot_recovery.ps1`](../scripts/pc_boot_recovery.ps1) | *(New)* Waits up to `120s` for Docker Desktop daemon readiness, starts/reconciles the stack using both `docker-compose.prod.yml` and `docker-compose.prod.local-https.override.yml` (`up -d --no-build`), waits up to `90s` for all `5/5` containers healthy, verifies single-instance scheduler (`scheduler_workers=1`), and logs to `logs/recovery.log` |
| [`scripts/register_pc_recovery_tasks.ps1`](../scripts/register_pc_recovery_tasks.ps1) | Updated `MonthlyBankQR_Stack_Health_Monitor` (`--base-url https://monthlybankqr.home.arpa`, every 5m, `MultipleInstances IgnoreNew`) and `MonthlyBankQR_PC_Boot_Recovery` (`-AtLogOn -User $env:USERNAME`, executing `scripts/pc_boot_recovery.ps1`) |
| [`scripts/backup_postgres.py`](../scripts/backup_postgres.py) | Added overwrite protection (`Refusing to overwrite existing backup archive`), updated `APP_BASE_URL` fallback to `https://monthlybankqr.home.arpa`, and added optional `--verify-restore` chaining |
| [`scripts/test_restore_temp_db.py`](../scripts/test_restore_temp_db.py) | Upgraded restore isolation to explicitly create and remove a dedicated temporary Docker volume (`monthlybankqr_restore_test_vol_<stamp>`) alongside the `--network none` temporary `postgres:16-alpine` container (`monthlybankqr_restore_test_<stamp>`) |
| [`scripts/register_daily_backup_task.ps1`](../scripts/register_daily_backup_task.ps1) | Registers `MonthlyBankQR_Daily_Postgres_Backup` (`02:00` daily) and `MonthlyBankQR_Weekly_Restore_Verify` (Sundays `02:30` weekly) |

---

## 2. Windows Scheduled Task Registration & Verification

All 4 scheduled tasks registered cleanly under the current Windows user without requiring Administrator elevation:

| Task Name | State | Trigger / Schedule | Action | Last Result | Next Scheduled Run |
|---|---|---|---|---:|---|
| `MonthlyBankQR_Daily_Postgres_Backup` | `Ready` | Daily at `02:00` (`-StartWhenAvailable`) | `backend\.venv\Scripts\python.exe scripts\backup_postgres.py` | `267011` *(not yet triggered by 02:00 schedule; script tested directly)* | `2026-12-19 02:00:00` |
| `MonthlyBankQR_Weekly_Restore_Verify` | `Ready` | Weekly Sunday at `02:30` (`-StartWhenAvailable`) | `backend\.venv\Scripts\python.exe scripts\test_restore_temp_db.py` | `267011` *(tested directly via `--verify-restore`)* | `2026-12-20 02:30:00` |
| `MonthlyBankQR_Stack_Health_Monitor` | `Ready` | Every `5` minutes | `backend\.venv\Scripts\python.exe scripts\monitor_stack.py --base-url https://monthlybankqr.home.arpa` | **`0`** | `2026-12-18 22:03:55` |
| `MonthlyBankQR_PC_Boot_Recovery` | `Ready` | `AtLogOn` for `<LOCAL_USER>` | `powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File scripts\pc_boot_recovery.ps1` | **`0`** | On user logon |

---

## 3. Safe Verification Execution Results

### A. HTTPS & 5-Service Stack Monitoring (`monitor_stack.py`)
- Direct run (`MONITOR_EXIT=0`) and Task Scheduler runs (`LastResult=0` at `21:58:55`) logged in [`logs/monitor.log`](../logs/monitor.log):
  - `[OK] Backend API healthy over verified HTTPS and database_connected=true`
  - `[OK] Frontend Nginx serving SPA over verified HTTPS (200)`
  - `[OK] PostgreSQL container healthy (state=running,health=healthy)`
  - `[OK] Redis container healthy (state=running,health=healthy)`
  - `[OK] Backend container healthy (state=running,health=healthy)`
  - `[OK] Scheduler container healthy (state=running,health=healthy)`
  - `[OK] Frontend container healthy (state=running,health=healthy)`

### B. Post-Migration Backup & Isolated Restore Verification (`backup_postgres.py --verify-restore`)
- **Backup Created:** `backups/postgres/monthlybankqr_20261218_162822.dump` (`63,832` bytes), stored outside Docker volumes.
- **SHA-256 Verified:** `10716066fee5a76fc53f89dc01c5021e3bd1f257187d26271f012831f5e0a80e` (`.dump.sha256` sidecar and `Get-FileHash` match identically; `pruned=0`, all 4 prior backups preserved).
- **Isolated Restore Result (`backups/logs/backup.log`):**
  `[RESTORE_TEST_SUCCESS] Verified restore of monthlybankqr_20261218_162822.dump into isolated temporary DB monthlybankqr_restore_test_20261218_162823: tables=18, users=10, transactions=17`
- **Temporary Resource Cleanup:** Verified via `docker ps -a` and `docker volume ls` that temporary container `monthlybankqr_restore_test_20261218_162823` and temporary volume `monthlybankqr_restore_test_vol_20261218_162823` were removed cleanly while all production volumes (`monthlybankqr_postgres_data`, `monthlybankqr_backend_*`) and `monthlybankqr_postgres_dev_data` remained untouched.

### C. Windows Logon Recovery (`pc_boot_recovery.ps1`)
- First dry run surfaced a PowerShell `$ErrorActionPreference = "Stop"` stderr handling issue when `docker compose up -d` printed progress to stderr (`RECOVERY_EXIT=1`); fixed by using `$ErrorActionPreference = "Continue"` and explicit `$LASTEXITCODE` checks.
- Re-tested both directly (`RECOVERY_DIRECT_EXIT=0`) and via `Start-ScheduledTask -TaskName MonthlyBankQR_PC_Boot_Recovery` (`LastTaskResult=0`):
  `[SUCCESS] All 5 MonthlyBankQR HTTPS production containers healthy (scheduler_workers=1).`

---

## 4. Safety Verification & Remaining Notes

- **Production DB & Services Untouched:** `18` tables, `10` users, `17` transactions intact; all `5` production containers `Up (healthy)` with `frontend` strictly on `127.0.0.1:80/443`.
- **No Forbidden Actions:** No migrations run, no secrets regenerated, no `docker compose down -v`, no existing backups overwritten/deleted, no public ports or cloud services configured.
- **Remaining Operational Notes:**
  1. Because `Docker Desktop.exe` runs on user sign-in (`HKCU\...\Run`) and `MonthlyBankQR_PC_Boot_Recovery` triggers `AtLogOn`, the stack auto-recovers after Windows reboot once user `<LOCAL_USER>` signs in (intentional for personal Windows PC without headless SYSTEM service).
  2. Backups reside on `C:` alongside Docker Desktop's virtual disk; periodically copying `backups/postgres/` + `.sha256` files to an encrypted external USB/drive is recommended for hardware-failure resilience.
  3. Account Aggregator remains safely `Provider Not Configured` and real bank/UPI sample verification remains pending external redacted statements.

Stopped after Stage 21M.1 completion and waiting for review.

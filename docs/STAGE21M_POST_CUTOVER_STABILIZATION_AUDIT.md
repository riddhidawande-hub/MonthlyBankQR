# STAGE 21M – POST-CUTOVER STABILIZATION & OPERATIONAL READINESS AUDIT

**Project:** MonthlyBankQR  
**Hosting Scope:** Personal Windows PC only (`https://monthlybankqr.home.arpa`, `127.0.0.1` only)  
**Audit Type:** Read-Only Post-Cutover Audit (No configuration changes or task registrations executed)  
**Audit Date:** 2026-12-18

---

## 1. Overall Readiness Status

**STATUS: LIVE & FUNCTIONALLY OPERATIONAL — STABILIZATION CONFIGURATIONS PENDING APPROVAL**

The migrated production stack (`20261208_0003`, `18` tables, all `5` services healthy on `https://monthlybankqr.home.arpa`) is running cleanly with zero errors in container logs and all 9 personal-use workflows verified. However, **everyday unattended operational reliability** (automated daily backups, post-reboot/post-logon recovery, and HTTPS-aware stack monitoring) is **not yet active** because Windows Scheduled Tasks are unregistered and the existing monitoring/recovery scripts target pre-cutover HTTP (`http://127.0.0.1`) rather than `https://monthlybankqr.home.arpa` + Redis.

---

## 2. Successful Checks (Phase 1 & Phase 4 Read-Only Verification)

| Check | Result | Observed Details |
|---|---|---|
| Production Containers & Health | **PASS** | `monthlybankqr_postgres_prod`, `monthlybankqr_redis_prod`, `monthlybankqr_backend_prod`, `monthlybankqr_scheduler_prod`, `monthlybankqr_frontend_prod` all `Up` and `(healthy)` |
| Restart Policies | **PASS** | All `5` production containers configured with `RestartPolicy=unless-stopped` |
| Host Port Binding | **PASS** | Only `monthlybankqr_frontend_prod` binds host ports: `127.0.0.1:80->80/tcp, 127.0.0.1:443->443/tcp`; `postgres`, `redis`, `backend`, `scheduler` internal only |
| HTTPS Certificate & DNS | **PASS** | `certs/fullchain.pem` valid `Dec 18 14:56:52 2026 GMT` – `Mar 18 14:56:52 2029 GMT`, SAN `DNS:monthlybankqr.home.arpa`; `Resolve-DnsName` -> `A 127.0.0.1` |
| Live HTTPS Endpoints | **PASS** | `GET https://monthlybankqr.home.arpa/` -> `200`; `GET /api/v1/health` -> `200` (`environment=production`, `database_connected=true`) |
| Alembic & Production Row Counts | **PASS** | `alembic_version = 20261208_0003`; `18` tables; preserved counts (`users=10`, `transactions=17`, `statements=1`, `reports=2`, `qr_tokens=3`, `budgets=1`, `spending_insights=1`, `assistant_messages=4`, `bank_connections=0`, `savings_goals=0`) |
| Dev vs Prod DB Isolation | **PASS** | `monthlybankqr_postgres_dev` (`Exited (255)`, port `5435`, volume `monthlybankqr_postgres_dev_data`) completely separate from `monthlybankqr_postgres_prod` (`monthlybankqr_postgres_data`) |
| Disk Space & Resource Usage | **PASS** | `C:` drive `83.59 GB` free (`188.04 GB` used); container memory well under limits (`frontend 12.38MiB/256MiB`, `backend 599MiB/3GiB`, `scheduler 148.7MiB/1GiB`, `postgres 45.42MiB/1GiB`, `redis 6.293MiB/256MiB`) |
| Docker Desktop User Auto-Start | **PASS** | `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` contains `"Docker Desktop": C:\Program Files\Docker\Docker\Docker Desktop.exe` |
| Scheduler Single-Instance Protection | **PASS** | `backend` has `SCHEDULER_ENABLED="false"`; dedicated `monthlybankqr_scheduler_prod` runs single `python -m app.worker` (`poll=60s`); [`worker.py`](../backend/app/worker.py) handles `SIGINT`/`SIGTERM` cleanly |
| Container Logs | **PASS** | Zero errors, tracebacks, or `[ALERT]` messages across all `5` production container logs |
| Personal-Use Workflows (Stage 21L) | **PASS** | Login/logout, CSV upload & validation, transactions, spending analytics, savings goals, monthly PDFs, QR generate/verify, AI Model Lab, and Auto Scheduling all verified in Stage 21L (`0` console errors, `0` failed requests) |

---

## 3. Failed Checks & Missing Configurations (Phases 1–3)

### Missing Configurations
1. **No Windows Scheduled Tasks Registered (`REGISTERED_TASKS=NONE`):**
   - `MonthlyBankQR_Daily_Postgres_Backup` ([`scripts/register_daily_backup_task.ps1`](../scripts/register_daily_backup_task.ps1)) is **not registered**.
   - `MonthlyBankQR_Stack_Health_Monitor` and `MonthlyBankQR_PC_Boot_Recovery` ([`scripts/register_pc_recovery_tasks.ps1`](../scripts/register_pc_recovery_tasks.ps1)) are **not registered**.
2. **Docker Desktop Windows Service Mode:**
   - `com.docker.service` shows `Status=Stopped, StartType=Manual`; Docker Desktop launches at Windows user sign-in (`HKCU\...\Run`), not pre-login at boot.

### Script / Config Mismatches Found Against Post-Cutover Local HTTPS Stack
1. **[`scripts/monitor_stack.py`](../scripts/monitor_stack.py) & [`scripts/register_pc_recovery_tasks.ps1`](../scripts/register_pc_recovery_tasks.ps1) Use Pre-Cutover HTTP:**
   - `register_pc_recovery_tasks.ps1` passes `--base-url http://127.0.0.1` (and `monitor_stack.py` defaults to `http://localhost`).
   - After Stage 21L HTTPS cutover, port `80` redirects (`301`) to `https://$host$request_uri` (`https://127.0.0.1/...`), which does not match `fullchain.pem`'s SAN (`DNS:monthlybankqr.home.arpa`), and Python `urllib.request.urlopen()` does not use Windows `CurrentUser\Root` unless configured with `mkcert -CAROOT\rootCA.pem`. Consequently, `monitor_stack.py` will fail certificate validation against the live HTTPS stack as currently written.
2. **`monitor_stack.py` Omits Redis Health Verification:**
   - Checks `backend`, `frontend`, `postgres`, and `scheduler`, but does **not** check `monthlybankqr_redis_prod`, even though production rate limiting fails closed (`HTTP 503`) if Redis is down.
3. **`register_pc_recovery_tasks.ps1` Boot Task Gaps:**
   - Uses `AtStartup` (`Start-Sleep -Seconds 90; docker compose -f docker-compose.prod.yml ps`), which:
     - Runs at OS boot before user sign-in starts `Docker Desktop.exe` (`HKCU\...\Run`).
     - Omits `-f docker-compose.prod.local-https.override.yml`.
     - Only checks `ps` without executing `up -d` if containers were stopped prior to shutdown.

---

## 4. Backup & Recovery Risks (Phase 2 & Phase 3 Evaluation)

| Area | Current State | Risk Assessment |
|---|---|---|
| **Daily Automated Backups** | Script exists ([`scripts/backup_postgres.py`](../scripts/backup_postgres.py)) with `pg_dump -Fc`, `pg_restore --list`, SHA-256 `.sha256` sidecar, 30-day retention, and `backups/logs/backup.log`; **task unregistered** | **Medium:** Backups currently only happen manually until the scheduled task is registered |
| **Isolated Restore Testing** | [`scripts/test_restore_temp_db.py`](../scripts/test_restore_temp_db.py) works cleanly (`RESTORE_TEST_SUCCESS` verified in Stage 21I & 21K), **not scheduled periodically** | **Low–Medium:** Automated daily backups are not periodically restore-tested without manual runs |
| **Backup Storage & Single-Drive Exposure** | Stored outside Docker volumes under `backups/postgres/` on `C:` (same drive as Docker Desktop virtual disk and inside a `OneDrive` path) | **Medium:** A drive failure affects both Docker volumes and backups unless an external/secondary encrypted copy is kept offline |
| **Backup Failure Alerting** | `backup_postgres.py` logs `FAILURE` to `backups/logs/backup.log`, but has no desktop/webhook alert if Docker is off at `02:00` | **Low–Medium:** Silent failures unless `backup.log` is checked |
| **Docker Disk / Reclaimable Objects** | `docker system df`: `3.109GB` build cache (`1.769GB` reclaimable) and `35` local volumes (`28` inactive, `863.2MB` reclaimable) | **Low:** `83.59 GB` free right now; any future pruning must avoid `docker volume prune` indiscriminately |
| **CA Trust Scope & Cert Renewal** | `mkcert` CA is in `Cert:\CurrentUser\Root` (valid until `2036`); leaf cert `certs/fullchain.pem` valid until `2029-03-18` | **Low:** Works across reboots for user `<LOCAL_USER>`; other Windows logins on the same PC would require `mkcert -install` |
| **External Bank/UPI Limitations** | Account Aggregator is `Provider Not Configured`; real redacted Indian bank/UPI samples pending verification | **Known Limitation (Non-Blocking for Personal CSV/XLSX/PDF Use)** |

---

## 5. Recommended Implementation Plan (Pending User Approval)

Do **not** modify configs or register tasks until approved. Upon approval, implement in this exact order:

1. **Upgrade `scripts/monitor_stack.py` for Local HTTPS + Redis:**
   - Default `--base-url` to `https://monthlybankqr.home.arpa`.
   - Load `mkcert -CAROOT\rootCA.pem` cleanly into an `ssl.SSLContext` when `base_url` is `https://` (strict verification preserved, never disabled).
   - Add a `monthlybankqr_redis_prod` container health check (`5/5` services monitored).
2. **Upgrade `scripts/register_pc_recovery_tasks.ps1` for Windows Desktop Lifecycle:**
   - Change `--base-url` default to `https://monthlybankqr.home.arpa`.
   - Switch recovery trigger to `AtLogOn` (matching `Docker Desktop.exe` in `HKCU\...\Run`), wait up to ~120s for `docker info` to succeed, and run `docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml up -d` (ensuring all 5 HTTPS services come up cleanly after restart without touching volumes or running migrations).
3. **Enhance Daily Backup Automation (`scripts/register_daily_backup_task.ps1` / `scripts/backup_postgres.py`):**
   - Keep `02:00` daily schedule with `-StartWhenAvailable` so missed runs execute after wake/login once Docker is up, and optionally chain or schedule `scripts/test_restore_temp_db.py` (weekly or post-backup) to automatically validate restorability.
4. **Register & Verify Windows Tasks (With Approval):**
   - Register `MonthlyBankQR_Daily_Postgres_Backup`, `MonthlyBankQR_Stack_Health_Monitor`, and `MonthlyBankQR_PC_Boot_Recovery`.
   - Execute one dry/safe verification pass of `monitor_stack.py`, `backup_postgres.py`, and `test_restore_temp_db.py` and confirm clean logs.
5. **Re-Verify Personal Use Readiness & Optional Secondary Backup Destination:**
   - Confirm `https://monthlybankqr.home.arpa` stays green and document an optional external-drive backup copy workflow.

---

## 6. Exact Next Steps

1. Review this audit report ([`docs/STAGE21M_POST_CUTOVER_STABILIZATION_AUDIT.md`](./STAGE21M_POST_CUTOVER_STABILIZATION_AUDIT.md)).
2. Reply with approval (e.g., *"Approve implementing the Stage 21M stabilization plan and registering the Windows backup/monitoring/recovery tasks"*) if you want me to apply the script updates, register the scheduled tasks, and run stabilization verification.

**Stopped after Stage 21M read-only audit. Waiting for user review and approval before making any changes.**

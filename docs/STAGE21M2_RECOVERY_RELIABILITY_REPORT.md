# STAGE 21M.2 – REAL-WORLD RECOVERY & RELIABILITY VALIDATION REPORT

**Project:** MonthlyBankQR  
**Hosting Scope:** Personal Windows PC only (`https://monthlybankqr.home.arpa`, `127.0.0.1` only)  
**Validation Date:** 2026-12-18  
**Overall Validation Result:** **PASS (All Live Automation, Backup, Restore, Monitoring & Data Integrity Checks Passed; Physical OS Reboot Marked `NOT TESTED` for Manual User Execution)**

---

## 1. Test Matrix Summary (`PASS` / `FAIL` / `NOT TESTED`)

| Phase / Test Case | Status | Observed Evidence |
|---|---|---|
| **Phase 1: Trigger `MonthlyBankQR_Daily_Postgres_Backup`** | **PASS** | `State=Ready`, `LastRun=12/18/2026 22:02:09`, `LastResult=0`, `NextRun=12/19/2026 02:00:00`; created `monthlybankqr_20261218_163211.dump` |
| **Phase 1: Trigger `MonthlyBankQR_Weekly_Restore_Verify`** | **PASS** | `State=Ready`, `LastRun=12/18/2026 22:02:19`, `LastResult=0`, `NextRun=12/20/2026 02:30:00`; logged `RESTORE_TEST_SUCCESS` (`tables=18, users=10, transactions=17`) |
| **Phase 1: Trigger `MonthlyBankQR_Stack_Health_Monitor`** | **PASS** | `State=Ready`, `LastRun=12/18/2026 22:02:31`, `LastResult=0`, `NextRun=12/18/2026 22:03:55`; logged all 5 containers + HTTPS endpoints `[OK]` |
| **Phase 1: Trigger `MonthlyBankQR_PC_Boot_Recovery`** | **PASS** | `State=Ready`, `LastRun=12/18/2026 22:02:41`, `LastResult=0`; logged `All 5 MonthlyBankQR HTTPS production containers healthy (scheduler_workers=1)` |
| **Phase 2: Latest Backup Exists & Non-Empty** | **PASS** | `backups/postgres/monthlybankqr_20261218_163211.dump` (`63,832` bytes) |
| **Phase 2: SHA-256 Recalculation Match** | **PASS** | `b0f8de5502b1c6a47ad38d2d134dd1b5b8627bca0f265ad164f57d283e1af59e` matches `.dump.sha256` sidecar identically (`SHA_MATCH=True`) |
| **Phase 2: `pg_restore --list` & 18-Table TOC** | **PASS** | `PG_RESTORE_LIST_EXIT=0`, `TOC_LINES=143`, `TOC_TABLE_COUNT=18` (all 18 tables verified in archive TOC) |
| **Phase 2: Isolated Restore & Cleanup** | **PASS** | Restored to isolated temp container + temp volume (`tables=18, users=10, transactions=17`); temporary resources removed cleanly; production volumes untouched |
| **Phase 2: Existing Backups & 30-Day Retention** | **PASS** | All `6` backup archives (`20261208_152137` through `20261218_163211`) preserved (`pruned=0`, none deleted during test) |
| **Phase 3: Logon Recovery Task Configuration** | **PASS** | `MSFT_TaskLogonTrigger` (`User: <WINDOWS_PC>\<LOCAL_USER>`), runs [`scripts/pc_boot_recovery.ps1`](../scripts/pc_boot_recovery.ps1) (waits for Docker daemon, uses both `docker-compose.prod.yml` and `docker-compose.prod.local-https.override.yml`) |
| **Phase 3: All 5 Services Healthy & Single Scheduler** | **PASS** | `postgres`, `redis`, `backend`, `scheduler`, `frontend` all `healthy`; `docker top monthlybankqr_scheduler_prod` confirmed `1` `python -m app.worker` process |
| **Phase 3: Actual Physical Windows PC Reboot** | **NOT TESTED** | Not automated per safety policy; manual PC restart checklist provided in Section 5 |
| **Phase 4: Production Schema & Data Integrity** | **PASS** | `alembic_version=20261208_0003`, `18` tables, `users=10`, `transactions=17`, `statements=1`, `reports=2`, `qr_tokens=3`, `budgets=1`, `spending_insights=1`, `assistant_messages=4` |
| **Phase 5: HTTPS Cert, DNS, Health & Monitor Logs** | **PASS** | Cert valid `Dec 18 2026` – `Mar 18 2029` (SAN `monthlybankqr.home.arpa`), `Resolve-DnsName` -> `127.0.0.1`, `/api/v1/health` -> `200`, `logs/monitor.log` `[OK]` |
| **Phase 6: External Drive Inspection (Read-Only)** | **PASS** | Observed `C:` (`Fixed`, `83.52 GB` free) and `D:` (`Fixed`, `200 GB` free); no removable USB drive connected; no backups copied externally |

---

## 2. Phase 1 & Phase 2 Evidence Logs

### Scheduled Task Execution Logs Observed
- **`backups/logs/backup.log`:**
  - `2026-12-18T16:32:12Z [SUCCESS] Backup created: monthlybankqr_20261218_163211.dump (63832 bytes, sha256=b0f8de5502b1...), pruned=0`
  - `2026-12-18T16:32:26Z [RESTORE_TEST_SUCCESS] Verified restore of monthlybankqr_20261218_163211.dump into isolated temporary DB monthlybankqr_restore_test_20261218_163220: tables=18, users=10, transactions=17`
- **`logs/monitor.log`:**
  - `2026-12-18T16:32:33Z [OK] All 5 production services (postgres, redis, backend, scheduler, frontend) and HTTPS endpoints healthy.`
- **`logs/recovery.log`:**
  - `2026-12-18T16:32:48Z [SUCCESS] All 5 MonthlyBankQR HTTPS production containers healthy (scheduler_workers=1).`

### All 18 Tables Confirmed in `monthlybankqr_20261218_163211.dump` TOC (`pg_restore --list`)
`aa_consents`, `alembic_version`, `assistant_messages`, `bank_connections`, `budgets`, `payment_sources`, `qr_tokens`, `reconciliation_matches`, `reports`, `revoked_tokens`, `savings_goals`, `scheduled_job_runs`, `scheduling_configurations`, `spending_insights`, `statements`, `sync_audit_logs`, `transactions`, `users`.

---

## 3. Phase 3–5 Production State Verification

- **Containers & Bindings:**
  - `monthlybankqr_frontend_prod`: `Up 16 minutes (healthy)` — `127.0.0.1:80->80/tcp, 127.0.0.1:443->443/tcp`
  - `monthlybankqr_backend_prod`: `Up 16 minutes (healthy)` — `8000/tcp`
  - `monthlybankqr_scheduler_prod`: `Up 16 minutes (healthy)` — `8000/tcp` (`1` `python -m app.worker` PID `17838`)
  - `monthlybankqr_postgres_prod`: `Up 18 minutes (healthy)` — `5432/tcp`
  - `monthlybankqr_redis_prod`: `Up 18 minutes (healthy)` — `6379/tcp`
- **Production Row Integrity:** `users=10`, `transactions=17`, `statements=1`, `reports=2`, `qr_tokens=3`, `budgets=1`, `spending_insights=1`, `assistant_messages=4`, `bank_connections=0`, `savings_goals=0`, `alembic_version=20261208_0003`.

---

## 4. Phase 6 – External Backup Recommendation

`Get-Volume` detected only internal fixed partitions (`C:` with `83.52 GB` free and `D:` with `200.00 GB` free) and **no removable USB/external drive** connected. No backup files were copied externally.

**Recommended Safe Off-PC Backup Practice (When Approved by You):**
1. **Secondary Partition Copy (Immediate Hardware/OS Reinstall Protection):** Periodically copy verified `.dump` + `.dump.sha256` pairs into an access-restricted folder on `D:\MonthlyBankQR_Backups_Secure\` (separate NTFS partition from `C:` OS/Docker disk), or better yet onto a **BitLocker-encrypted removable USB drive** kept offline.
2. **Protect Encryption Key & Secrets Separately:** Keep an encrypted/password-protected offline copy of `DATA_ENCRYPTION_KEY` and `SECRET_KEY` (never stored plaintext alongside public cloud sync) — without `DATA_ENCRYPTION_KEY`, encrypted AA tokens in backups cannot be decrypted on a replacement PC.
3. **Never Upload Unencrypted Financial Backups to Unencrypted Cloud Drives:** Note the repository itself currently sits under `<PROJECT_ROOT>`; consider either encrypting backups or keeping offline archival copies on a BitLocker USB drive rather than relying on plain filesystem copies.

---

## 5. Manual Windows PC Restart Checklist (Pre- & Post-Restart)

Because an automatic reboot was safely withheld, follow this checklist when you choose to test a real PC restart:

### Before Restarting
1. Confirm no active manual uploads/imports are running in `https://monthlybankqr.home.arpa`.
2. Confirm latest verified backup exists (`backups/postgres/monthlybankqr_20261218_163211.dump`).

### After Restarting Windows & Signing In as `<LOCAL_USER>`
1. Wait **~60–120 seconds** after desktop sign-in for `Docker Desktop.exe` (`HKCU\...\Run`) and `MonthlyBankQR_PC_Boot_Recovery` (`AtLogOn`) to start the 5 containers.
2. Run in PowerShell to verify automatic recovery succeeded:
   ```powershell
   Get-Content logs\recovery.log -Tail 5
   Get-ScheduledTaskInfo -TaskName MonthlyBankQR_PC_Boot_Recovery | Select-Object LastRunTime,LastTaskResult
   docker ps --filter name=monthlybankqr_ --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
   ```
   *Expected:* `LastTaskResult = 0`, all 5 containers `Up (healthy)`, `frontend` bound only to `127.0.0.1:80/443`.
3. Verify `https://monthlybankqr.home.arpa/` loads cleanly in your browser with the trusted green lock icon and `GET https://monthlybankqr.home.arpa/api/v1/health` returns `database_connected: true`.

Stopped after Stage 21M.2 report.

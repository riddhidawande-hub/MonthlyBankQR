# STAGE 21I – PRODUCTION DATABASE BACKUP AND ISOLATED RESTORE REHEARSAL REPORT

**Project:** MonthlyBankQR  
**Target Database:** Production PostgreSQL (`monthlybankqr_postgres_prod` / `monthlybankqr`)  
**Verification Date:** 2026-12-18  
**Stage Status:** **PASS — Fresh Production Backup Created, Verified, and Restored Cleanly into an Isolated Temporary Database**

---

## 1. Phase 1 – Read-Only Production Inspection

### Infrastructure & Storage
| Item | Observed Value |
|---|---|
| Production Container | `monthlybankqr_postgres_prod` (`postgres:16-alpine`, `PostgreSQL 16.16`, `Up` & healthy) |
| Production Database / User | `monthlybankqr` / `monthlybankqr_user` (passwords not printed) |
| Production Docker Volume | `monthlybankqr_postgres_data` (`/var/lib/postgresql/data`) |
| Alembic Schema State | `alembic_version` table does not exist yet (expected pre-migration 12-table baseline) |
| Backup Scripts | [`scripts/backup_postgres.py`](../scripts/backup_postgres.py), [`scripts/test_restore_temp_db.py`](../scripts/test_restore_temp_db.py), [`scripts/register_daily_backup_task.ps1`](../scripts/register_daily_backup_task.ps1) |
| Backup Directory & Log | `backups/postgres/` (outside container & Docker volume), `backups/logs/backup.log` |
| Host Disk Space (`C:`) | `189.39 GB` used / `82.23 GB` free |
| Prior Backups Preserved | `monthlybankqr_20261208_152137.dump` (`39,538` bytes), `monthlybankqr_20261208_161037.dump` (`41,158` bytes) + `.sha256` files |

---

## 2. Phase 2 – Fresh Production Backup & Verification

Executed `backend\.venv\Scripts\python.exe scripts\backup_postgres.py` (`pg_dump -Fc --no-owner --no-privileges` over `docker compose -f docker-compose.prod.yml exec -T postgres`).

| Field | Observed Result |
|---|---|
| Backup File Path | `<PROJECT_ROOT>\backups\postgres\monthlybankqr_20261218_152848.dump` |
| Sidecar Checksum File | `<PROJECT_ROOT>\backups\postgres\monthlybankqr_20261218_152848.dump.sha256` |
| Archive Size | `41,158` bytes |
| SHA-256 Checksum | `484a4b4c361ac1469cd07354ac2b4f85bc51d53e3fcb54b0eb0f8c3996397b47` (verified via both `scripts/backup_postgres.py` and PowerShell `Get-FileHash`) |
| `pg_restore --list` Verification | **PASS** — `Format: CUSTOM`, `Compression: gzip`, `Dumped from database version: 16.16`, `TOC Entries: 81` (`92` output lines), all 12 tables and `TABLE DATA` sections present |
| Retention / Pruning | `pruned=0` (both `20261208` archives and checksums preserved) |

---

## 3. Phase 3 – Isolated Restore Rehearsal & Integrity Verification

Created an isolated temporary Docker volume (`stage21i_restore_test_vol`) and an isolated temporary container (`stage21i_restore_test_pg`, `postgres:16-alpine`, `--network none`, completely disconnected from production services), restored `monthlybankqr_20261218_152848.dump` into database `monthlybankqr_restore_test` with `pg_restore --no-owner --no-privileges --exit-on-error` (exit code `0`), and also verified via `scripts/test_restore_temp_db.py --file backups\postgres\monthlybankqr_20261218_152848.dump` (`RESTORE_TEST_SUCCESS`).

### Before / After Schema Object Comparison
| Metric | Production (`monthlybankqr`) | Isolated Restored DB (`monthlybankqr_restore_test`) | Match |
|---|---:|---:|:---:|
| Public Tables | `12` | `12` | **Exact Match** |
| Table Constraints (`information_schema.table_constraints`) | `150` | `150` | **Exact Match** |
| Public Indexes (`pg_indexes`) | `36` | `36` | **Exact Match** |

### Table-by-Table Row Count Comparison (All 12 Tables)
| Table Name | Production Rows | Restored Rows | Match |
|---|---:|---:|:---:|
| `users` | `10` | `10` | **Exact Match** |
| `transactions` | `17` | `17` | **Exact Match** |
| `statements` | `1` | `1` | **Exact Match** |
| `reports` | `2` | `2` | **Exact Match** |
| `qr_tokens` | `3` | `3` | **Exact Match** |
| `budgets` | `1` | `1` | **Exact Match** |
| `spending_insights` | `1` | `1` | **Exact Match** |
| `assistant_messages` | `4` | `4` | **Exact Match** |
| `payment_sources` | `0` | `0` | **Exact Match** |
| `revoked_tokens` | `0` | `0` | **Exact Match** |
| `scheduled_job_runs` | `0` | `0` | **Exact Match** |
| `scheduling_configurations` | `0` | `0` | **Exact Match** |
| **Total Rows** | **`39`** | **`39`** | **Exact Match** |

### Referential Integrity Verification (Restored Database)
| Integrity Check | Orphan Count | Status |
|---|---:|:---:|
| `transactions.user_id` -> `users.id` | `0` | **PASS** |
| `statements.user_id` -> `users.id` | `0` | **PASS** |
| `reports.user_id` -> `users.id` | `0` | **PASS** |
| `qr_tokens.report_id` -> `reports.id` | `0` | **PASS** |
| `budgets.user_id` -> `users.id` | `0` | **PASS** |
| `spending_insights.user_id` -> `users.id` | `0` | **PASS** |
| `assistant_messages.user_id` -> `users.id` | `0` | **PASS** |

---

## 4. Warnings, Limitations & Safety Confirmation

### Warnings / Observations
1. **Same-Drive Backup Storage:** `backups/postgres/` currently resides on `C:` alongside Docker Desktop's virtual disk. Copying `.dump` + `.dump.sha256` files periodically to an encrypted offline/external drive protects against physical drive failure without exposing data to unauthorized cloud services.
2. **Pre-Migration Baseline:** Production PostgreSQL still has the original 12-table baseline with no `alembic_version` table (`20261208_0001`–`20261208_0003` remain unapplied). Keep `monthlybankqr_20261218_152848.dump` as the pre-migration rollback snapshot.
3. **Daily Task Scheduler Pending:** [`scripts/register_daily_backup_task.ps1`](../scripts/register_daily_backup_task.ps1) has not been registered yet pending deployment approval.

### Safety Confirmation
- Temporary test container (`stage21i_restore_test_pg`) and temporary volume (`stage21i_restore_test_vol`) were removed after verification.
- All 3 backup archives (`20261208_152137`, `20261208_161037`, `20261218_152848`) and their `.sha256` files remain intact.
- Production containers (`monthlybankqr_postgres_prod`, `monthlybankqr_backend_prod`, `monthlybankqr_scheduler_prod`, `monthlybankqr_frontend_prod`) and Docker volumes (`monthlybankqr_postgres_data`, `monthlybankqr_postgres_dev_data`, backend volumes) were never stopped, restarted, modified, or deleted.
- No Alembic migrations were run, no production data/schema was altered, and no secrets or passwords were printed or regenerated.

---

## 5. Recommended Backup & Recovery Procedure

### Pre-Migration & Daily Backup Verification
```powershell
# 1. Create custom-format pg_dump backup, verify TOC (pg_restore --list), and write .sha256
backend\.venv\Scripts\python.exe scripts\backup_postgres.py

# 2. Validate SHA-256 checksum and test restore into an isolated temporary container
backend\.venv\Scripts\python.exe scripts\test_restore_temp_db.py
```

### Emergency Production Recovery Procedure (Only When Approved)
1. **Verify checksum** before touching production:
   ```powershell
   Get-FileHash backups\postgres\<backup_file>.dump -Algorithm SHA256
   Get-Content backups\postgres\<backup_file>.dump.sha256
   ```
2. **Stop writers (`backend`, `scheduler`)** while leaving `postgres` running, or restore into a clean target database inside `monthlybankqr_postgres_prod` first for verification before swapping:
   ```powershell
   docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml stop backend scheduler
   ```
3. **Restore into a staging recovery DB** inside `monthlybankqr_postgres_prod`, verify row counts/schema, then atomically swap or restore with `--clean --if-exists --no-owner --no-privileges --exit-on-error` after verifying the archive passes `pg_restore --list`.
4. **Restart `backend` and `scheduler`** and verify `/api/v1/health` (`database_connected: true`).

# STAGE 21J – PRODUCTION MIGRATION READINESS AUDIT

**Project:** MonthlyBankQR  
**Audit Type:** Read-Only Pre-Migration & Cutover Readiness Audit  
**Audit Date:** 2026-12-18  
**Current Production State:** `PostgreSQL 16.16`, `12` tables, `39` rows, no `alembic_version` table  
**Target State:** Alembic `20261208_0003 (head)`, `18` tables (`17` application tables + `alembic_version`)  
**Final Decision:** **GO — Ready for Controlled Production Migration & Cutover Sequence**

---

## 1. Phase 1 – Alembic Migration Audit (Read-Only)

Inspected [`backend/alembic.ini`](../backend/alembic.ini), [`backend/alembic/env.py`](../backend/alembic/env.py), and all three migration files in full.

### Migration Chain & Execution Order
`None` -> **`20261208_0001`** -> **`20261208_0002`** -> **`20261208_0003` (head)**

All migrations must run sequentially in this exact revision order via `alembic upgrade head`. Because `alembic_version` does not yet exist in production PostgreSQL, Alembic will automatically create `alembic_version`, run `0001`, `0002`, and `0003` in order, and record `20261208_0003`.

### Detailed Change Inventory

#### 1. [`0001_stage15a_bank_upi_foundation.py`](../backend/alembic/versions/0001_stage15a_bank_upi_foundation.py) (`20261208_0001`, `down_revision=None`)
- **Upgrade (`upgrade()`):**
  - Uses SQLAlchemy inspector checks (`existing_tables`, `txn_cols`, `txn_indexes`) for idempotency.
  - **Creates `bank_connections`:** `id` (UUID PK), `user_id` (UUID FK -> `users.id`, `ON DELETE CASCADE`), `payment_source_id` (UUID nullable FK -> `payment_sources.id`, `ON DELETE SET NULL`), `provider` (`VARCHAR(40)`), `fip_id` (`VARCHAR(80)` nullable), `institution_name` (`VARCHAR(120)`), `masked_account` (`VARCHAR(32)` nullable), `status` (`VARCHAR(30)`, `server_default="pending_consent"`), `last_synced_at` (`TIMESTAMPTZ` nullable), `last_sync_error` (`TEXT` nullable), `created_at` / `updated_at` (`TIMESTAMPTZ`, `server_default=now()`).
    - Constraints: `ck_bank_connections_status`, `uq_bank_conn_user_provider_fip_acct` (`user_id`, `provider`, `fip_id`, `masked_account`).
    - Indexes: `ix_bank_connections_user_id`, `ix_bank_connections_provider`, `ix_bank_connections_status`.
  - **Creates `aa_consents`:** `id` (UUID PK), `user_id` (FK -> `users.id` CASCADE), `connection_id` (FK -> `bank_connections.id` CASCADE), `consent_handle` (`VARCHAR(120)`), `consent_id` (`VARCHAR(120)` nullable), `purpose_code` (`VARCHAR(60)`), `status` (`VARCHAR(30)`, `server_default="pending"`), `valid_from` / `valid_until` / `revoked_at` (`TIMESTAMPTZ` nullable), `encrypted_token_blob` (`TEXT` nullable), `created_at` / `updated_at`.
    - Constraints: `ck_aa_consents_status`, `uq_aa_consents_consent_handle`, `uq_aa_consents_consent_id`.
    - Indexes: `ix_aa_consents_user_id`, `ix_aa_consents_connection_id`, `ix_aa_consents_consent_handle` (unique), `ix_aa_consents_consent_id` (unique), `ix_aa_consents_status`. *(Note: unique constraints + unique indexes create redundant unique B-tree indexes on empty table; functionally harmless.)*
  - **Creates `sync_audit_logs`:** `id` (UUID PK), `user_id` (FK -> `users.id` CASCADE), `connection_id` (FK -> `bank_connections.id` CASCADE), `trigger_type` (`VARCHAR(30)`), `status` (`VARCHAR(30)`), `fetched_count` / `imported_count` / `duplicate_count` (`INTEGER`, `server_default="0"`), `error_summary` (`TEXT` nullable), `created_at` / `updated_at`.
    - Constraints: `ck_sync_audit_trigger`, `ck_sync_audit_status`.
    - Indexes: `ix_sync_audit_logs_user_id`, `ix_sync_audit_logs_connection_id`, `ix_sync_audit_logs_status`.
  - **Creates `reconciliation_matches`:** `id` (UUID PK), `user_id` (FK -> `users.id` CASCADE), `bank_transaction_id` (FK -> `transactions.id` CASCADE), `upi_transaction_id` (FK -> `transactions.id` CASCADE), `match_confidence` (`FLOAT`), `match_reason` (`VARCHAR(120)`), `status` (`VARCHAR(30)`, `server_default="pending_review"`), `resolved_at` (`TIMESTAMPTZ` nullable), `created_at` / `updated_at`.
    - Constraints: `ck_reconciliation_status`, `ck_reconciliation_distinct_txns`, `uq_reconciliation_pair`.
    - Indexes: `ix_reconciliation_matches_user_id`, `ix_reconciliation_matches_bank_transaction_id`, `ix_reconciliation_matches_upi_transaction_id`, `ix_reconciliation_matches_status`.
  - **Alters `transactions` (additive only):**
    - Adds `source_origin` (`VARCHAR(40)`, `NOT NULL`, `server_default="statement_upload"`) + `ix_transactions_source_origin`.
    - Adds `external_txn_id` (`VARCHAR(120)`, nullable) + `ix_transactions_external_txn_id`.
    - Adds `is_reconciled_duplicate` (`BOOLEAN`, `NOT NULL`, `server_default=false`) + `ix_transactions_is_reconciled_duplicate`.
- **Downgrade (`downgrade()`):** Drops the 3 `transactions` indexes and 3 `transactions` columns, then drops `reconciliation_matches`, `sync_audit_logs`, `aa_consents`, `bank_connections`.

#### 2. [`0002_stage15d_auto_bank_sync.py`](../backend/alembic/versions/0002_stage15d_auto_bank_sync.py) (`20261208_0002`, `down_revision="20261208_0001"`)
- **Upgrade (`upgrade()`):**
  - **Alters `bank_connections`:** Adds `next_sync_at` (`TIMESTAMPTZ` nullable), `last_sync_status` (`VARCHAR(30)` nullable), `is_sync_paused` (`BOOLEAN NOT NULL`, `server_default=false`), `retry_count` (`INTEGER NOT NULL`, `server_default="0"`).
  - **Alters `sync_audit_logs`:** Adds `failed_count` (`INTEGER NOT NULL`, `server_default="0"`), `error_category` (`VARCHAR(60)` nullable), `retry_count` (`INTEGER NOT NULL`, `server_default="0"`).
- **Downgrade (`downgrade()`):** Drops `retry_count`, `error_category`, `failed_count` from `sync_audit_logs`, then drops `retry_count`, `is_sync_paused`, `last_sync_status`, `next_sync_at` from `bank_connections`.

#### 3. [`0003_stage18_savings_goals.py`](../backend/alembic/versions/0003_stage18_savings_goals.py) (`20261208_0003`, `down_revision="20261208_0002"`)
- **Upgrade (`upgrade()`):**
  - **Creates `savings_goals`:** `id` (UUID PK), `user_id` (FK -> `users.id` CASCADE), `title` (`VARCHAR(120)`), `target_amount` (`NUMERIC(14,2)`), `saved_amount` (`NUMERIC(14,2) NOT NULL`, `server_default="0.00"`), `target_date` (`DATE` nullable), `notes` (`VARCHAR(255)` nullable), `created_at` / `updated_at`.
    - Constraints: `ck_savings_goals_target_positive` (`target_amount > 0`), `ck_savings_goals_saved_non_negative` (`saved_amount >= 0`).
    - Index: `ix_savings_goals_user_id`.
- **Downgrade (`downgrade()`):** Drops `savings_goals`.

### Schema Compatibility & Data-Loss Risk Assessment
- **Primary Key & FK Type Alignment:** Verified in `monthlybankqr_postgres_prod` (`\d users`, `\d payment_sources`, `\d transactions`) that `users.id`, `payment_sources.id`, and `transactions.id` are all `uuid` columns, matching every `sa.Uuid(as_uuid=True)` foreign key in `0001` and `0003`.
- **Column Collision Check:** Production `transactions` currently has 26 columns; none conflict with `source_origin`, `external_txn_id`, or `is_reconciled_duplicate`.
- **Data-Loss / Transformation Risk:** **None during `upgrade()`.** All operations are strictly additive (`CREATE TABLE`, `ADD COLUMN`, `CREATE INDEX`). Adding `source_origin` (`NOT NULL DEFAULT 'statement_upload'`) and `is_reconciled_duplicate` (`NOT NULL DEFAULT false`) on the 17-row `transactions` table executes atomically with default backfill on PostgreSQL 16 and preserves every existing row.
- **Sequential Safety:** **Safe** to run sequentially (`0001` -> `0002` -> `0003`), provided legacy production `backend` and `scheduler` containers are stopped during migration and replaced immediately afterward.

---

## 2. Phase 2 – Backup Safety Verification

| Check | Result | Observed Output |
|---|---|---|
| Backup File Exists | **PASS** | `backups\postgres\monthlybankqr_20261218_152848.dump` (`41,158` bytes) |
| Recalculated SHA-256 | **PASS** | `484a4b4c361ac1469cd07354ac2b4f85bc51d53e3fcb54b0eb0f8c3996397b47` |
| Sidecar `.dump.sha256` Match | **PASS** | Exact match (`484a4b4c361ac1469cd07354ac2b4f85bc51d53e3fcb54b0eb0f8c3996397b47`) |
| `pg_restore --list` | **PASS** | Exit `0`, `92` lines (`81` TOC entries, all 12 tables and data sections verified) |
| Isolated Restore Report | **PASS** | [STAGE21I_DATABASE_BACKUP_RESTORE_REPORT.md](./STAGE21I_DATABASE_BACKUP_RESTORE_REPORT.md) confirmed `12` tables, `150` constraints, `36` indexes, `39` rows, `0` FK orphans |

All prior backups (`20261208_152137`, `20261208_161037`, `20261218_152848`) remain untouched.

---

## 3. Phase 3 – Application Compatibility & Infrastructure Audit

### Current Running Production Containers vs Target Codebase
| Component | Currently Running in Prod | Target Cutover State (`docker-compose.prod.yml` + override) |
|---|---|---|
| `monthlybankqr_backend_prod` | `monthlybankqr-backend:latest` (`a28dbb574bee`, 2026-12-08) — **lacks `/app/alembic` and `alembic.ini`**, lacks `DATA_ENCRYPTION_KEY`, `REDIS_URL`, `DB_POOL_*` | Rebuilt from [`backend/Dockerfile`](../backend/Dockerfile) (`stage21b_1` `2a75b0c41e88` / fresh `build`), includes `alembic.ini` + `0001`–`0003` + all 17 ORM models, `--workers 3` |
| `monthlybankqr_scheduler_prod` | `monthlybankqr-scheduler:latest` (`37539c8617bc`, 2026-12-08) — pre-Stage 15D | Rebuilt backend image running `python -m app.worker` with `DATA_ENCRYPTION_KEY` and `REDIS_URL` |
| `monthlybankqr_redis_prod` | **Not running yet** | `redis:7-alpine` (`--appendonly no --maxmemory 128mb`, internal network only) |
| `monthlybankqr_frontend_prod` | `monthlybankqr-frontend:latest` (`48564f914167`, 2026-12-08) bound to `0.0.0.0:80` | Rebuilt frontend + [`frontend/nginx.local.ssl.conf`](../frontend/nginx.local.ssl.conf) + `./certs` mounted, bound strictly to `127.0.0.1:80` & `127.0.0.1:443` |

### Critical Compatibility Findings
1. **Mutual Schema/Code Coupling (Maintenance Window Order Required):**
   - [`backend/app/models/transaction.py`](../backend/app/models/transaction.py#L90-L106) maps `source_origin`, `external_txn_id`, and `is_reconciled_duplicate`, and [`backend/app/models/__init__.py`](../backend/app/models/__init__.py) registers all `17` models. New backend/scheduler containers **will fail with `UndefinedColumn`/`UndefinedTable`** if started before `alembic upgrade head`.
   - Running `monthlybankqr_backend_prod` (`a28dbb574bee`) lacks `/app/alembic` and must be stopped before running migrations and replaced immediately after `alembic upgrade head`.
2. **Redis Fail-Closed Requirement:**
   - Verified in [`backend/app/core/rate_limit.py`](../backend/app/core/rate_limit.py#L126-L148): when `APP_ENV=production`, missing or unreachable `REDIS_URL` returns **`HTTP 503`** (fail-closed) on rate-limited endpoints (`/api/v1/auth/login`, `/api/v1/auth/register`, `/api/v1/statements/upload`, `/api/v1/qr/verify`, bank connections). Therefore `redis` **must** be started and healthy before starting `backend`.
3. **Environment Variable & `DATABASE_URL` Safety:**
   - Verified in [`backend/app/core/config.py`](../backend/app/core/config.py#L81-L105): `validate_production_security()` requires `SECRET_KEY >= 32` chars, `DEBUG=false`, `APP_BASE_URL` starting with `https://` and non-localhost (`https://monthlybankqr.home.arpa` passes), no `*` in `BACKEND_CORS_ORIGINS` (`https://monthlybankqr.home.arpa` passes), and valid Fernet `DATA_ENCRYPTION_KEY` (verified `FERNET_ROUNDTRIP=True` in Stage 21H).
   - Root `.env` defines `DATABASE_URL` with `localhost:5435` for host dev tools, whereas [`docker-compose.prod.yml`](../docker-compose.prod.yml#L80) explicitly overrides `DATABASE_URL` inside `backend` and `scheduler` containers to `@postgres:5432/${POSTGRES_DB:-monthlybankqr}`. Thus Alembic executed via `docker compose -f docker-compose.prod.yml ... run --rm backend alembic upgrade head` connects strictly to `monthlybankqr_postgres_prod` (`postgres:5432`), **never** to dev DB `localhost:5435`.
4. **PostgreSQL Connection Pool Budget:**
   - Observed `monthlybankqr_postgres_prod` `max_connections = 100` (currently `4` connections).
   - Target pool budget: `backend` (`3` Uvicorn workers × (`DB_POOL_SIZE=8 + DB_MAX_OVERFLOW=8`) = `48` max) + `scheduler` (`1` process × (`DB_POOL_SIZE=4 + DB_MAX_OVERFLOW=4`) = `8` max) = **`56` max application connections** (plus `1–4` migration/admin connections), leaving `>= 40` connections headroom.

---

## 4. Phase 4 – Rollback Plan (Do NOT Execute During Audit)

### Why `alembic downgrade` Is NOT an Acceptable Rollback Substitute
1. **Destructive DDL Loss:** `downgrade()` executes `DROP TABLE` (`savings_goals`, `reconciliation_matches`, `sync_audit_logs`, `aa_consents`, `bank_connections`) and `DROP COLUMN` (`source_origin`, `external_txn_id`, `is_reconciled_duplicate`, etc.). Any data written post-migration or partial state is lost permanently rather than restored consistently.
2. **Non-Transactional / Partial State Recovery Gap:** If an outage, failed container startup, or application-level data issue occurs after migration, `alembic downgrade` cannot repair mutated row values, restore pre-migration clean state, or remove `alembic_version` back to the exact pre-cutover 12-table baseline.
3. **Proven Point-in-Time Snapshot Available:** `backups/postgres/monthlybankqr_20261218_152848.dump` is checksum-verified and Stage 21I restore-proven (`12` tables, `150` constraints, `36` indexes, `39` rows, `0` orphans).

### Exact Emergency Recovery Procedure (Only If Approved Cutover Fails)
```powershell
# 1. Stop application writers immediately (keep postgres running)
docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml stop backend scheduler frontend

# 2. Verify backup archive integrity and TOC before restoring
Get-FileHash backups\postgres\monthlybankqr_20261218_152848.dump -Algorithm SHA256
Get-Content backups\postgres\monthlybankqr_20261218_152848.dump.sha256
cmd /c "docker exec -i monthlybankqr_postgres_prod pg_restore --list < backups\postgres\monthlybankqr_20261218_152848.dump"

# 3. Restore into a fresh recovery database inside monthlybankqr_postgres_prod and verify counts first
docker exec monthlybankqr_postgres_prod psql -U monthlybankqr_user -d postgres -c "CREATE DATABASE monthlybankqr_recovery;"
cmd /c "docker exec -i monthlybankqr_postgres_prod pg_restore -U monthlybankqr_user -d monthlybankqr_recovery --no-owner --no-privileges --exit-on-error < backups\postgres\monthlybankqr_20261218_152848.dump"
docker exec monthlybankqr_postgres_prod psql -U monthlybankqr_user -d monthlybankqr_recovery -c "SELECT count(*) AS tables FROM information_schema.tables WHERE table_schema='public';"
docker exec monthlybankqr_postgres_prod psql -U monthlybankqr_user -d monthlybankqr_recovery -c "SELECT (SELECT count(*) FROM users) AS users, (SELECT count(*) FROM transactions) AS txns;"

# 4. Terminate active DB clients and swap monthlybankqr -> monthlybankqr_pre_rollback, monthlybankqr_recovery -> monthlybankqr
docker exec monthlybankqr_postgres_prod psql -U monthlybankqr_user -d postgres -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname IN ('monthlybankqr','monthlybankqr_recovery') AND pid <> pg_backend_pid();"
docker exec monthlybankqr_postgres_prod psql -U monthlybankqr_user -d postgres -c "ALTER DATABASE monthlybankqr RENAME TO monthlybankqr_pre_rollback;"
docker exec monthlybankqr_postgres_prod psql -U monthlybankqr_user -d postgres -c "ALTER DATABASE monthlybankqr_recovery RENAME TO monthlybankqr;"

# 5. Restart the legacy pre-migration backend/scheduler/frontend images (a28dbb574bee / 37539c8617bc / 48564f914167) if rolling back code too
```

---

## 5. Phase 5 – Summary, Risks, Expected Post-Migration Schema & Sequence

### Required Pre-Migration Checklist
- [x] `monthlybankqr.home.arpa` local HTTPS certificate, key, Windows trust, and isolated HTTPS test verified (Stage 21H).
- [x] Fresh production backup `backups/postgres/monthlybankqr_20261218_152848.dump` created, SHA-256 matched, TOC verified, and isolated restore passed (`39` rows, `0` orphans) (Stage 21I).
- [x] Root `.env` contains `APP_BASE_URL=https://monthlybankqr.home.arpa`, `BACKEND_CORS_ORIGINS=https://monthlybankqr.home.arpa`, `BIND_HOST=127.0.0.1`, and preserved `DATA_ENCRYPTION_KEY`, `SECRET_KEY`, `POSTGRES_PASSWORD`.
- [ ] **During Approved Cutover Only:** Check if any production writes occurred since `20261218_152848` (`SELECT count(*)`) after stopping writers; take a final pre-migration dump if row counts changed.

### Expected Post-Migration Schema (`18` Tables)
- **Existing 12 tables preserved (`39` rows untouched):** `assistant_messages` (`4`), `budgets` (`1`), `payment_sources` (`0`), `qr_tokens` (`3`), `reports` (`2`), `revoked_tokens` (`0`), `scheduled_job_runs` (`0`), `scheduling_configurations` (`0`), `spending_insights` (`1`), `statements` (`1`), `transactions` (`17`, with `source_origin='statement_upload'`, `external_txn_id=NULL`, `is_reconciled_duplicate=false`), `users` (`10`).
- **New 5 application tables (`0` rows initially):** `bank_connections`, `aa_consents`, `sync_audit_logs`, `reconciliation_matches`, `savings_goals`.
- **Alembic tracking table (`1` row):** `alembic_version` (`version_num = '20261208_0003'`).

### Recommended Production Migration & Deployment Sequence (Pending Explicit Approval)
1. **Stop legacy writers & HTTP frontend** (keep `postgres` running):
   `docker compose -f docker-compose.prod.yml stop backend scheduler frontend`
2. **Confirm zero-delta or fresh final backup** (`scripts\backup_postgres.py`).
3. **Build updated images & start `redis` first:**
   `docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml build`
   `docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml up -d postgres redis`
4. **Run sequential migrations (`0001` -> `0002` -> `0003`) against production `postgres:5432`:**
   `docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml run --rm --no-deps backend alembic upgrade head`
5. **Verify `alembic current` (`20261208_0003 (head)`), `18` tables, and `39` preserved rows.**
6. **Start cutover stack (`backend`, `scheduler`, `frontend`) bound to `127.0.0.1`:**
   `docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml up -d`
7. **Run post-cutover health, HTTPS (`https://monthlybankqr.home.arpa`), auth, and backup-task verification.**

### Risks & Non-Blocking Caveats
- **Downtime during cutover (Low):** Brief maintenance window (~1–2 minutes) while legacy `backend`/`scheduler`/`frontend` are stopped for migration and cutover so mixed schema/ORM writes cannot occur.
- **Unverified External Bank/UPI Real Samples & Unconfigured AA Provider (Operational Limitation):** Bank/UPI format support beyond tested synthetic fixtures and real Account Aggregator sync remain disabled/labeled as pending external inputs.
- **Local-Only Hostname (`monthlybankqr.home.arpa`):** Intended strictly for local Windows PC `127.0.0.1` access unless LAN access is explicitly configured and approved later.

### Final Decision: **GO**
All technical, backup, schema, encryption, connection-pool, and HTTPS prerequisites are satisfied. Approved to proceed to the controlled production migration and deployment stage upon explicit user authorization.

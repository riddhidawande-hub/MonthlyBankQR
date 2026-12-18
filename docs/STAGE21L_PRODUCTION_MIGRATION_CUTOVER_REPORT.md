# STAGE 21L – CONTROLLED PRODUCTION DATABASE MIGRATION AND LOCAL HTTPS CUTOVER REPORT

**Project:** MonthlyBankQR  
**Host Scope:** Personal Windows PC only (`https://monthlybankqr.home.arpa`, bound strictly to `127.0.0.1`)  
**Cutover Date:** 2026-12-18  
**Final Status:** **COMPLETED — Production Database Migrated to `20261208_0003 (head)` (`18` Tables, All Existing Records Preserved) and Local HTTPS Stack Live & Verified**

---

## 1. Phase 1 – Final Pre-Cutover Safety Verification

| Check | Result | Observed Details |
|---|---|---|
| Production Container & Volume | **PASS** | `/monthlybankqr_postgres_prod` (`Status=running`, `Ports={}`, volume `monthlybankqr_postgres_data`) |
| Development DB Separation | **PASS** | `/monthlybankqr_postgres_dev` (`Ports=5435->5432/tcp`), never targeted; Compose overrides `DATABASE_URL` to `@postgres:5432/monthlybankqr` |
| Pre-Migration Backup & SHA-256 | **PASS** | `backups/postgres/monthlybankqr_20261218_161018.dump` (`41,158` bytes), SHA-256 `670a1a217a29e426b70e04a599660442eb0d730f452c2964f34ee2d44080e2f9` (`SHA_MATCH=True`) |
| `pg_restore --list` | **PASS** | Exit `0`, `92` TOC lines |
| Pre-Migration Row Counts | **PASS** | `12` tables (`users=10`, `transactions=17`, `statements=1`, `reports=2`, `qr_tokens=3`, `budgets=1`, `spending_insights=1`, `assistant_messages=4`, `0` in remaining 4 tables) |
| Host Disk Space | **PASS** | `C:` drive `83.81 GB` free |
| Secrets Preserved | **PASS** | `SECRET_KEY` (len `64`), `DATA_ENCRYPTION_KEY` (len `44`, `FERNET_OK=True`), `POSTGRES_PASSWORD` (len `32`) untouched |
| Compose & Backend Image | **PASS** | `docker compose ... config --quiet` exit `0`; `monthlybankqr-backend:latest` (`sha256:e4648ffb62cc...`) |

---

## 2. Phase 2 – Controlled Database Migration

### Exact Commands Executed
```powershell
docker compose -f docker-compose.prod.yml stop backend scheduler frontend
docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml build scheduler frontend
docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml up -d postgres redis
# Confirmed PG_HEALTH=healthy, REDIS_HEALTH=healthy, and TARGET_HOST_DB=postgres:5432/monthlybankqr -> ('monthlybankqr', 'monthlybankqr_user', 5432, 10)
docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml run --rm --no-deps backend alembic upgrade head
docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml run --rm --no-deps backend alembic current
```

### Migration Revision & Schema Verification
- **Alembic Upgrade Output:**
  - `Running upgrade  -> 20261208_0001, Stage 15A additive foundation for bank connections, AA consents, sync logs, and UPI reconciliation.`
  - `Running upgrade 20261208_0001 -> 20261208_0002, Stage 15D additive columns for automatic bank sync scheduling, pause/resume, and retries.`
  - `Running upgrade 20261208_0002 -> 20261208_0003, Stage 18 additive savings_goals table.`
- **Current Revision:** `20261208_0003 (head)`
- **Total Tables:** `18` (`aa_consents`, `alembic_version`, `assistant_messages`, `bank_connections`, `budgets`, `payment_sources`, `qr_tokens`, `reconciliation_matches`, `reports`, `revoked_tokens`, `savings_goals`, `scheduled_job_runs`, `scheduling_configurations`, `spending_insights`, `statements`, `sync_audit_logs`, `transactions`, `users`)
- **Constraints & Indexes:** `226` table constraints (up from `150`), `65` public indexes (up from `36`)
- **`transactions` New Additive Columns Verified (`\d transactions`):**
  - `source_origin VARCHAR(40) NOT NULL DEFAULT 'statement_upload'` (`ix_transactions_source_origin`)
  - `external_txn_id VARCHAR(120)` (`ix_transactions_external_txn_id`)
  - `is_reconciled_duplicate BOOLEAN NOT NULL DEFAULT false` (`ix_transactions_is_reconciled_duplicate`)

### Post-Migration & Post-Cleanup Production Row Counts
| Table | Pre-Migration | Post-Migration & Post-Smoke-Cleanup |
|---|---:|---:|
| `users` | `10` | `10` |
| `transactions` | `17` | `17` |
| `statements` | `1` | `1` |
| `reports` | `2` | `2` |
| `qr_tokens` | `3` | `3` |
| `budgets` | `1` | `1` |
| `spending_insights` | `1` | `1` |
| `assistant_messages` | `4` | `4` |
| `bank_connections` | *(new)* | `0` |
| `aa_consents` | *(new)* | `0` |
| `sync_audit_logs` | *(new)* | `0` |
| `reconciliation_matches` | *(new)* | `0` |
| `savings_goals` | *(new)* | `0` |
| `alembic_version` | *(new)* | `1` (`20261208_0003`) |

---

## 3. Phase 3 – Local HTTPS Application Cutover

Executed:
```powershell
docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml up -d
```

| Service | Container Name | Health Status | Host Ports | Verification Notes |
|---|---|---|---|---|
| `postgres` | `monthlybankqr_postgres_prod` | `healthy` | Internal only (`5432/tcp`) | Volume `monthlybankqr_postgres_data` preserved |
| `redis` | `monthlybankqr_redis_prod` | `healthy` | Internal only (`6379/tcp`) | Healthy prior to `backend` & `scheduler` startup |
| `backend` | `monthlybankqr_backend_prod` | `healthy` | Internal only (`8000/tcp`) | Connected to `postgres:5432` and `redis:6379` |
| `scheduler` | `monthlybankqr_scheduler_prod` | `healthy` | Internal only (`8000/tcp`) | `docker top` confirmed **1** `python -m app.worker` process (`poll=60s`) |
| `frontend` | `monthlybankqr_frontend_prod` | `healthy` | `127.0.0.1:80->80/tcp, 127.0.0.1:443->443/tcp` | Read-only mounts verified: `./certs` -> `/etc/nginx/certs` (`fullchain.pem`, `privkey.pem`), [`frontend/nginx.local.ssl.conf`](../frontend/nginx.local.ssl.conf) -> `/etc/nginx/conf.d/default.conf` |

---

## 4. Phase 4 – Post-Cutover Testing Results

### Automated HTTPS API & Redis Rate-Limit Smoke Suite (Verified with `mkcert rootCA.pem`, No TLS Bypass)
Executed against `https://monthlybankqr.home.arpa` using a temporary synthetic smoke account (`stage21l_smoke_*@example.com`, subsequently deleted after tests):

| Test Case | Result | Observed Details |
|---|---|---|
| HTTPS Homepage | **PASS** | `GET https://monthlybankqr.home.arpa/` -> `200`, `Strict-Transport-Security: max-age=31536000; includeSubDomains` |
| HTTP -> HTTPS Redirect | **PASS** | `GET http://monthlybankqr.home.arpa/api/v1/health` -> `301` -> `https://monthlybankqr.home.arpa/api/v1/health` |
| Backend Health | **PASS** | `GET /api/v1/health` -> `200` (`status=ok`, `environment=production`, `database_connected=true`) |
| Login & Logout | **PASS** | `register=201`, `login=200`, `/auth/me=200`, `logout=200`, revoked JWT `/auth/me=401`, `relogin=200` |
| Statement Upload & Validation | **PASS** | Invalid `.txt` upload rejected (`400`); synthetic CSV uploaded (`201`, `4` preview rows) and confirmed (`200`) |
| Transaction Management | **PASS** | List (`200`), manual create (`201`), soft-delete (`200`), restore (`200`) |
| Dashboard & Spending Analytics | **PASS** | `/analytics/overview=200`, `/transactions/summary=200`, `/insights/observations=200`, `/forecasts/spending=200` |
| Savings Goals CRUD | **PASS** | `POST /api/v1/goals=201`, `GET=200`, `PATCH=200`, `DELETE=204` |
| PDF Report Generation & Download | **PASS** | `POST /api/v1/reports/generate=201`, `GET /download=200` (`16,383` bytes `%PDF-`) |
| QR Generation/Regeneration & Verify | **PASS** | `GET /api/v1/qr=200`, `POST /api/v1/qr/{id}/regenerate=200` (`is_development_only=false`, `url=https://monthlybankqr.home.arpa/verify/...`), `GET /api/v1/qr/verify/{token}=200` |
| Redis-Backed Rate Limiting | **PASS** | Account-scoped login probe: attempts `1..15` returned `401`, attempt `16` returned `429 Too Many Requests`; `rl:auth_login:172.18.0.1:stage21l_rl_probe_1797610736@example.com` verified in `monthlybankqr_redis_prod` |

### Browser UI, Console & Network Smoke Check (`browser` subagent)
Host-verified visited origin: `https://monthlybankqr.home.arpa` (`blocked_origins: none`).
- Logged in with `stage21l_smoke_1797610736@example.com` and verified `Overview` (`2026-11` metrics + Savings Goals), `Upload Statement` (CSV history, `Provider Not Configured` AA card, Reconciliation Review), `Spending Insights`, `Monthly Report`, `QR` + public verification link (`VALID`, `SHA-256 Integrity: Passed`), `Auto Scheduling` (`Enabled`, `Asia/Kolkata`), `AI Model Lab`, and `Logout`.
- **Console errors:** `0`
- **Failed HTTP requests (`>= 400` or network errors):** `0` across `49` main-session requests and `4` public `/verify/...` requests.

---

## 5. Safety, Cleanup & Remaining Operational Notes

- **Synthetic Test Cleanup:** Deleted only the 4 temporary synthetic smoke users (`stage21l_smoke_*@example.com`) via `DELETE FROM users WHERE email LIKE 'stage21l_smoke_%@example.com'`, restoring exact pre-cutover counts (`10` real users, `17` transactions, `39` total rows in legacy tables).
- **Backup Preservation:** `backups/postgres/monthlybankqr_20261218_161018.dump` and all earlier backups remain intact.
- **No Forbidden Actions Taken:** Never ran `docker compose down -v`, never deleted volumes/backups, never ran `alembic downgrade`, never regenerated secrets, never targeted dev DB (`5435`), and never exposed public ports.

### Remaining Operational / Non-Blocking Notes
1. **Windows Scheduled Daily Backup Task:** [`scripts/register_daily_backup_task.ps1`](../scripts/register_daily_backup_task.ps1) and [`scripts/register_pc_recovery_tasks.ps1`](../scripts/register_pc_recovery_tasks.ps1) have not yet been registered in Windows Task Scheduler (kept unscheduled unless separately approved).
2. **External Integrations / Sample Verification:** Real redacted bank/UPI sample format verification and RBI Account Aggregator provider credentials remain pending external inputs (`Provider Not Configured` remains safely displayed).
3. **Host Scope:** Local-only HTTPS via `https://monthlybankqr.home.arpa` on `127.0.0.1` (Windows `hosts` + `mkcert` CA); not exposed to public internet.

Stopped after Stage 21L report and awaiting your review.

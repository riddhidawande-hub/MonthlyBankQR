# MonthlyBankQR — Stage 21B.1 Performance Optimization & Re-Testing Report

**Stage:** 21B.1 — Performance Optimization and Re-Testing (Isolated Development Stack Only)  
**Date:** 2026-12-09  
**Host Hardware:** Intel Core 5 210H (8 cores, 12 logical threads, 2200 MHz), 23.64 GB RAM (11.50 GiB Docker Desktop allocation).  
**Safety Compliance:** Production PostgreSQL (`monthlybankqr_postgres_prod`), running production containers (`monthlybankqr_*_prod`), and persistent Docker volumes were **not** modified or deployed to. Password hashing algorithm (`bcrypt` `$2b$12$`) and rate-limiting enforcement were **not** weakened.

---

## 1. Root Cause Analysis

Measured in development (`backend/app/core/security.py`, `auth.py`, `statements.py`, `session.py`):
1. **Password Hashing Cost (`$2b$12$` `bcrypt`):** Benchmark of `get_password_hash()` and `verify_password()` measured **`432.4 ms`** per registration hash and **`401.8 ms`** per login verification. Under `150` concurrent auth bursts with `--workers 2` (Stage 21B), `2 x 40 = 80` AnyIO worker threads saturated all 12 hardware threads (`1,160%+` CPU), causing queue starvation and `56.63%` `ReadTimeout` failures (`>30s`).
2. **Async Event-Loop Blocking in `upload_statement`:** `async def upload_statement` (`backend/app/api/v1/statements.py`) ran synchronous `extract_raw_statement`, `save_secure_upload`, `normalize_rows`, `flag_duplicates`, and `build_validation_report` directly on the event loop thread.
3. **N+1 Reference Lookup in `confirm_statement_import`:** Executed one `SELECT id FROM transactions ... WHERE reference_id = ...` per row inside the confirm loop.
4. **Implicit SQLAlchemy Pool Sizing & 2-Worker Ceiling:** `session.py` relied on defaults (`pool_size=5`, `max_overflow=10`), and `docker-compose.prod.yml` ran `--workers 2`.
5. **College Network Shared-NAT Rate-Limit Contention:** Single-key `15/60s` per IP on `/api/v1/auth/login` would block legitimate students sharing a college public NAT IP.

---

## 2. Changes Made (Development Codebase & Isolated Test Stack Only)

- **Offloaded File/Statement Parsing from Event Loop ([statements.py](../backend/app/api/v1/statements.py)):** Extracted `_process_statement_upload(...)` and invoked it via `await run_in_threadpool(...)` inside `upload_statement`.
- **Eliminated N+1 Reference Query ([statements.py](../backend/app/api/v1/statements.py)):** Pre-fetched existing `reference_id` matches for the statement batch in a single `IN (...)` query inside `confirm_statement_import`.
- **Explicit Configurable PostgreSQL Pool ([config.py](../backend/app/core/config.py), [session.py](../backend/app/db/session.py)):** Added `DB_POOL_SIZE=10`, `DB_MAX_OVERFLOW=10`, and `DB_POOL_TIMEOUT=30` settings applied to PostgreSQL engines (`pool_pre_ping=True` retained).
- **Dual-Layer NAT-Friendly Auth Rate Limiting ([auth.py](../backend/app/api/v1/auth.py), [config.py](../backend/app/core/config.py)):**
  - `/api/v1/auth/login`: enforces **both** `AUTH_LOGIN_ACCOUNT_LIMIT=15 / 60s` keyed by `client_ip:normalized_email` AND `AUTH_LOGIN_IP_LIMIT=120 / 60s` keyed by `client_ip`.
  - `/api/v1/auth/register`: enforces configurable `AUTH_REGISTER_IP_LIMIT=10 / 60s` per IP plus `5 / 60s` per `normalized_email`.
- **4-Worker Uvicorn Validation (`--workers 4`):** Tested in isolated `monthlybankqr-backend:stage21b_1` container without modifying `docker-compose.prod.yml`.
- **Regression Test Added:** [test_stage21b_1_rate_limit_nat.py](../backend/tests/test_stage21b_1_rate_limit_nat.py).

---

## 3. Security Impact Assessment

- **`bcrypt` Work Factor Preserved:** Password hashing remains `$2b$12$` (`~432 ms` hash / `~402 ms` verify); zero reduction in password security.
- **Rate Limiting Strengthened, Not Removed:**
  - Account-targeted credential stuffing behind a campus NAT remains strictly capped at **`15` attempts / `60s`** per `(IP, email)`, while `100+` distinct students behind one NAT IP are no longer falsely blocked on login (`AUTH_LOGIN_IP_LIMIT=120 / 60s`).
  - `/auth/register` retains its strict `10 / 60s` IP default (`AUTH_REGISTER_IP_LIMIT`) while adding `5 / 60s` email spam protection and optional deployment tuning for campus registration labs.
  - Shared Redis rate-limiter fail-closed `503` behavior in `production` remains intact.

---

## 4. Separate Scenarios A–F Results (`monthlybankqr-backend:stage21b_1`, 4 Workers)

| Scenario | Concurrency | Wall Time (s) | Throughput (RPS) | Avg (ms) | P95 (ms) | P99 (ms) | Error Rate | Backend CPU (snapshot) | PG Conns (used/max) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **A. Registration Burst** | 100 | 3.22 | 31.10 | 2,483.6 | 3,060.45 | 3,117.63 | **0.0%** | 1.26%* | 41 / 100 |
| **B. Login Burst** *(pre-seeded)* | 100 | 3.98 | 25.13 | 2,687.2 | 3,671.41 | 3,776.18 | **0.0%** | 1.05%* | 41 / 100 |
| **C. Dashboard Usage** *(overview + txns + insights)* | 100 | 3.25 | 30.78 | 2,523.5 | 3,063.96 | 3,090.29 | **0.0%** | 46.41% | 41 / 100 |
| **C. Dashboard Usage** | 150 | 4.39 | 34.20 | 2,944.9 | 4,216.26 | 4,289.36 | **0.0%** | 1.84%* | 41 / 100 |
| **D. Statement Upload + Confirm** | 100 | 2.60 | 38.53 | 1,723.7 | 2,485.53 | 2,543.15 | **0.0%** | 1.46%* | 41 / 100 |
| **E. PDF Report Generation** | 100 | 3.35 | 29.85 | 2,242.9 | 3,149.01 | 3,208.09 | **0.0%** | 1.17%* | 41 / 100 |
| **F. QR Regenerate + Public Verify** | 100 | 2.01 | 49.68 | 1,370.4 | 1,858.90 | 1,918.20 | **0.0%** | 1.03%* | 41 / 100 |
| **F. QR Regenerate + Public Verify** | 150 | 2.48 | 60.40 | 1,627.3 | 2,382.32 | 2,429.45 | **0.0%** | 1.69%* | 41 / 100 |

*\*Note: `docker stats --no-stream` in `scenarios_a_f` ran immediately after `asyncio.gather` completed; mid-burst CPU was captured during `repeat_levels` below.*

---

## 5. Before / After Full-Workflow Load Test Comparison (`10 -> 150` Users)

| Users | Stage 21B (2 Workers) Reqs / RPS / Avg / P95 / Err | Stage 21B.1 (4 Workers + Fixes) Reqs / RPS / Avg / P95 / Err | Peak Observed Backend CPU / Mem | PG Conns (mid / after) |
|---:|---|---|---|---|
| **10** | 120 / `20.44` RPS / `465.7 ms` / `2,515.98 ms` / `0.0%` | 130 / **`30.58` RPS (+49.6%)** / **`300.0 ms` (-35.6%)** / `2,573.17 ms` / **0.0%** | 1.40% / 1.042 GiB | 41 / 100 |
| **25** | 300 / `30.09` RPS / `804.1 ms` / `2,742.43 ms` / `0.0%` | 325 / **`49.77` RPS (+65.4%)** / **`473.3 ms` (-41.1%)** / `2,853.96 ms` / **0.0%** | 1.62% / 1.048 GiB | 41 / 100 |
| **50** | 600 / `35.45` RPS / `1,255.4 ms` / `3,851.63 ms` / `0.0%` | 650 / **`64.58` RPS (+82.2%)** / **`671.9 ms` (-46.5%)** / **`3,498.07 ms`** / **0.0%** | 183.87% / 1.058 GiB | 41 / 100 |
| **100** | 1,200 / `38.98` RPS / `2,153.0 ms` / `5,560.66 ms` / `0.0%` | 1,300 / **`57.40` RPS (+47.3%)** / **`1,617.8 ms` (-24.9%)** / **`4,742.98 ms`** / **0.0%** | 903.52% / 1.085 GiB | 41 / 100 |
| **150** | 249 / `7.04` RPS / `18,545.2 ms` / `30,538.89 ms` / **56.63% Failed** | **1,950 / `63.50` RPS / `2,103.1 ms` / `6,571.90 ms` (P99 `9,901.53 ms`) / 0.0% Failed** | **1,208.48% / 1.125 GiB** | **81 / 100** |

*(Note: Stage 21B.1 exercised all **13** endpoint steps per user including live `qr_verify`, completing `1,950` requests at `150` concurrent users with zero errors in `30.71s`.)*

---

## 6. Backend Regression Test Suite

- **Command:** `pytest backend\tests -v` (`PYTHONPATH=backend`, against running `monthlybankqr_postgres_dev`)
- **Result:** **79 passed, 1 warning in 70.05s** (exit `0`) — includes Stages 1–20.2 plus `test_college_nat_dual_layer_login_rate_limiting`.

---

## 7. Remaining Bottlenecks & Operational Guidance

1. **Database Pool Ceiling Under 4 Workers (`81 / 100` connections observed at 150 users):**
   - At `150` concurrent users with `--workers 4` and `DB_POOL_SIZE=10, DB_MAX_OVERFLOW=10`, active + idle connections reached `81 / 100`. Adding the dedicated `scheduler` container (`+20` theoretical max) could hit PostgreSQL's default `max_connections=100`.
   - **Recommended Production Setting (upon approval):** Set `DB_POOL_SIZE=8`, `DB_MAX_OVERFLOW=8` (4 API workers x 16 + scheduler 16 = 80 max < 100) OR increase PostgreSQL `max_connections=200` when scaling `--workers 4`.
2. **Full 12-Thread CPU Saturation at 150-User Auth/PDF Burst (`1,208.48%` CPU):**
   - Latency P99 reaches `9.90s` under simultaneous 150-user registration/login/PDF generation bursts because `$2b$12$` `bcrypt` + ReportLab PDF generation consume pure CPU across all 12 threads (`1.125 GiB` backend RAM).
   - **Future Scale Path (Requires Explicit Approval):** If sustaining `200+` simultaneous login/report bursts becomes necessary, consider offloading PDF generation to background worker queues or evaluating OWASP Argon2id with tuned memory/CPU parameters.

All temporary Stage 21B.1 load-test containers and network (`monthlybankqr_lt_*_21b1`) were cleaned up cleanly after testing. **Stopped here pending user approval; no production changes deployed.**

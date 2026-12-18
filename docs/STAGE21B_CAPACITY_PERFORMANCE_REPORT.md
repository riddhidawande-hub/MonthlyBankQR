# MonthlyBankQR — Stage 21B Capacity & Performance Testing Report

**Stage:** 21B — Capacity and Performance Testing (Isolated Synthetic Load Test Only)  
**Date:** 2026-12-09  
**Safety Compliance:** Production PostgreSQL (`monthlybankqr_postgres_prod`), production containers (`monthlybankqr_*_prod`), and persistent Docker volumes were **not** modified or used. All load tests ran locally (`127.0.0.1:8088`) against isolated ephemeral containers with synthetic users and transactions only.

---

## 1. Environment & Hardware Audit (Windows Host + Docker Desktop)

| Resource | Specification / Configuration |
|---|---|
| Operating System | Microsoft Windows 11 Home Single Language |
| CPU | Intel Core 5 210H (8 cores, 12 logical processors, 2200 MHz) |
| Host Memory | 23.64 GB total (9.78 GB free pre-test) |
| Disk (`C:`) | 182.06 GB used / 89.57 GB free |
| Docker Desktop (`29.10.1`) | 12 CPUs allocated, 12,350,926,848 bytes (~11.50 GiB) RAM allocated |
| Stack Under Test | `nginx:1.27-alpine` (`monthlybankqr-frontend:stage20_3`) -> `uvicorn --workers 2` (`monthlybankqr-backend:stage20_3`) -> `postgres:16-alpine` + `redis:7-alpine` |
| DB Connection Pool | SQLAlchemy `QueuePool` defaults in `backend/app/db/session.py` (`pool_size=5`, `max_overflow=10` per worker; `pool_pre_ping=True`) |

**Suitability for Testing:** Suitable for isolated concurrency benchmarking on localhost; **insufficient headroom as a long-term unattended public host** when CPU-intensive tasks (`bcrypt`, PDF generation) coincide with background Windows host workloads.

---

## 2. Isolated Test Environment Setup

- Created dedicated bridge network `monthlybankqr_lt_net_21b` and 4 ephemeral `--rm` containers (zero shared volumes with `prod` or `dev`, Postgres/Redis internal only, Nginx bound exclusively to `127.0.0.1:8088:80`).
- Schema initialized cleanly on empty DB (`init_db()` + `alembic stamp head` at `20261208_0003`) — *(note: executing raw `alembic upgrade head` against a completely blank DB fails on `relation "users" does not exist` because the 12 baseline tables are created by `init_db()`; documented for fresh installs)*.
- Each simulated virtual user executed a 12-step full-lifecycle flow (`auth/register`, `auth/login`, `statements/upload`, `statements/confirm`, `analytics/overview`, `transactions`, `insights/observations`, `goals` create + list, `reports/generate`, `qr` list + regenerate) with a distinct `X-Forwarded-For` IP and synthetic 6-row CSV statement.

---

## 3. Concurrency Benchmark Summary (10 -> 150 Users)

| Concurrency | Requests | Wall Time (s) | Throughput (RPS) | Avg Latency (ms) | P95 (ms) | P99 (ms) | Error Rate | Backend CPU % (mid) | Backend Mem |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **10 users** | 120 | 5.87 | 20.44 | 465.7 | 2,515.98 | 2,651.97 | **0.0%** | 0.76% | 403.4 MiB |
| **25 users** | 300 | 9.97 | 30.09 | 804.1 | 2,742.43 | 3,844.27 | **0.0%** | 0.85% | 441.0 MiB |
| **50 users** | 600 | 16.93 | 35.45 | 1,255.4 | 3,851.63 | 3,901.98 | **0.0%** | 14.79% | 493.0 MiB |
| **100 users** | 1,200 | 30.79 | 38.98 | 2,153.0 | 5,560.66 | 8,014.03 | **0.0%** | **1,160.32%** | 568.3 MiB |
| **150 users** | 249 | 35.37 | 7.04 | 18,545.2 | 30,538.89 | 30,543.44 | **56.63%** | *(stalled)* | 650.2 MiB |

- **Stop Condition Triggered at 150 Users:** Stopped immediately upon hitting **56.63% errors** (`141` out of `150` `POST /api/v1/auth/register` requests timed out at the `30.0s` `ReadTimeout`).

### 3.1 Per-Endpoint Latency Highlights (At 100 Concurrent Users)

| Endpoint | Avg (ms) | P95 (ms) | P99 (ms) | Notes |
|---|---|---|---|---|
| `auth_register` (`bcrypt` hash) | 3,701.8 | 4,841.03 | 5,724.28 | Primary CPU bottleneck at >=100 bursts |
| `auth_login` (`bcrypt` verify) | 4,004.3 | 8,172.21 | 9,067.93 | Severe CPU queuing above 50 users |
| `statement_upload` (CSV parse) | 2,284.8 | 7,106.45 | 8,701.15 | File I/O + pandas parsing |
| `report_generate` (ReportLab PDF) | 2,635.0 | 4,831.88 | 5,560.66 | CPU-bound PDF rendering |
| `dashboard_overview` | 1,703.5 | 4,995.15 | 6,769.18 | Competes for worker threads under auth burst |
| `transactions_list` | 1,939.0 | 5,822.20 | 7,279.93 | DB fast; queued on Uvicorn worker threads |
| `spending_insights` | 1,635.6 | 4,629.75 | 6,044.22 | Competes for worker threads under auth burst |
| `goals_create` / `goals_list` | 1,954.9 / 1,784.0 | 4,134.29 / 4,418.38 | 5,837.54 / 5,366.04 | Fast SQL when CPU uncontended |

---

## 4. Database & Redis Telemetry

### 4.1 PostgreSQL (`monthlybankqr_lt_postgres`)
- **CPU & Memory:** Peaked at **9.62% CPU** (100 users) and **101.4 MiB RAM** (`0.86%` of container limit).
- **Connections:** Total DB connections stayed flat at **11** (`1` active, `10` idle) vs `max_connections = 100` (2 workers x default SQLAlchemy `pool_size=5` = 10 idle + 1 psql). No connection exhaustion occurred.
- **Buffer Cache Hit Ratio:** `410,068` hits vs `398` disk reads (**99.90%** cache hit ratio).
- **`EXPLAIN (ANALYZE, BUFFERS)` on `transactions` (`1,164` rows, `194` users):**
  - Used `Index Scan Backward using ix_transactions_transaction_date on transactions`
  - **Execution Time:** **`0.203 ms`** (`shared hit=10`, zero sequential scan bottleneck).

### 4.2 Redis (`monthlybankqr_lt_redis`)
- **CPU & Memory:** CPU stayed **`<= 1.06%`** across all stages; memory stayed **`<= 6.01 MiB`** (`1.37M` used data).
- **Throughput & Connections:** Processed **`7,395`** rate-limiter commands cumulatively (`16` connected clients peak, **`0` rejected connections**).

### 4.3 Frontend Nginx (`monthlybankqr_lt_frontend`)
- **CPU & Memory:** Stayed **`<= 6.77%` CPU** and **`<= 14.79 MiB` RAM**.

---

## 5. Bottlenecks Identified

1. **CRITICAL Scalability Bottleneck — Synchronous `bcrypt` CPU Exhaustion During Burst Logins/Registrations:**
   - With `100` simultaneous users, `monthlybankqr_lt_backend` hit **`1,160.32%` CPU** (full 12-thread saturation), pushing `auth_login` avg latency to `4.00s`. At **`150` simultaneous users**, `141/150` registrations hit the `30s` `ReadTimeout`.
2. **HIGH Institutional Risk — College Network Shared-NAT IP Rate Limits:**
   - Because campuses/colleges commonly place 100+ students behind 1–4 shared public NAT IPs, current per-IP limits (`10/60s` on `/auth/register`, `15/60s` on `/auth/login`, `30/60s` on `/qr/verify`) will block legitimate simultaneous students behind campus NAT with HTTP `429`.
3. **MEDIUM Worker Concurrency Cap (`--workers 2` + Blocking Work):**
   - Running only `2` Uvicorn workers causes CPU-bound endpoints (`bcrypt`, `reportlab` PDF generation, `pandas` upload parsing) to queue dashboard/analytics GET requests behind auth/PDF threads.
4. **MEDIUM Default SQLAlchemy Pool Sizing (`pool_size=5, max_overflow=10`):**
   - Adequate at 2–4 workers (`<= 60` max conns < Postgres `100`), but scaling to 6–8 workers or multiple nodes without adjusting `pool_size` / Postgres `max_connections` (or PgBouncer) will risk connection limits.

---

## 6. Capacity Verdict & Recommendations

### Honest Capacity Assessment
- **50 Concurrent Users (Full Auth + Upload + PDF Workflow):** **Supported reliably** (`0.0%` errors, `1.25s` avg, `3.85s` P95, `14.79%` backend CPU).
- **100 Concurrent Users (Simultaneous Auth + Heavy Workflow on Single Windows PC):** **Borderline / CPU-saturated** (`0.0%` errors in this run, **but** `1,160%` CPU saturation and `5.56s` P95 / `8.01s` P99).
- **150 Concurrent Users:** **NOT SUPPORTED** on current single-PC configuration (`56.63%` request timeouts).
- **Overall Statement:** **Cannot claim robust 100+ concurrent user burst capacity on the current personal Windows PC configuration**—especially for a college network burst where students log in together or share a public NAT IP.

### Hardware & Architectural Recommendations
1. **For Immediate College Demo / 50–100 Staggered Users:**
   - Tune `/auth/login` and `/auth/register` rate limiting to combine client IP + account email (or allow institutional NAT CIDR/higher burst threshold like `60/60s` IP + `10/60s` per normalized email) so campus NAT users aren't blocked while brute-force per account stays strict.
   - Increase `uvicorn --workers 4` (with `worker` process count matched to non-hyperthreaded cores, e.g. 4–6) and make explicit `pool_size=10, max_overflow=10` in `session.py`.
2. **To Truly Support 100–250+ Concurrent Users & Public Access:**
   - Offload `reports/generate` and heavy ML training/statement parsing to background jobs (Redis/Celery/arq queue) instead of blocking HTTP request workers.
   - Run `pwdlib` hashing in a bounded executor/semaphore or calibrate bcrypt work factor safely (`rounds=10` vs default `12`) so 100+ simultaneous logins don't exhaust 12 threads for 30s.
   - Deploy to a dedicated Linux VPS / Cloud VM (minimum **4–8 dedicated vCPUs, 8–16 GB RAM, SSD**) behind managed HTTPS reverse proxy rather than a shared personal Windows PC.

All temporary Stage 21B load-test containers (`monthlybankqr_lt_*`) and network (`monthlybankqr_lt_net_21b`) were torn down cleanly on completion.

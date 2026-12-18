# STAGE 21H – WINDOWS LOCAL HTTPS INSTALLATION REPORT

**Project:** MonthlyBankQR  
**Host Scope:** Personal Windows PC only (no cloud hosting, no public ports)  
**Target Hostname:** `https://monthlybankqr.home.arpa`  
**Stage Status:** Partial Completion — `.env` and Compose/Nginx configurations verified; **Administrator-approved host actions pending (`mkcert` install, CA trust, certificate issuance, and Windows `hosts` entry)**

---

## 1. Executive Summary

Stage 21H executed all non-elevated environment updates and configuration validations safely without modifying production containers, production PostgreSQL data, encryption keys, or scheduled tasks.

- **Completed in this stage:**
  - Verified host prerequisites (`is_admin=False`, `mkcert` absent, `CAROOT=False`, `./certs/` absent, `hosts` entry absent).
  - Updated root `.env` with `APP_BASE_URL=https://monthlybankqr.home.arpa`, `BACKEND_CORS_ORIGINS=https://monthlybankqr.home.arpa`, and `BIND_HOST=127.0.0.1` while preserving `DATA_ENCRYPTION_KEY`, `SECRET_KEY`, and `POSTGRES_PASSWORD` bit-for-bit (`secrets_preserved_exact: True`).
  - Verified `DATA_ENCRYPTION_KEY` Fernet encrypt/decrypt roundtrip (`FERNET_ROUNDTRIP=True`).
  - Validated `docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml config --quiet` (exit code `0`) and verified `127.0.0.1` port binding on ports `80` and `443`.
  - Validated `frontend/nginx.local.ssl.conf` syntax via `nginx -t` inside an ephemeral `nginx:1.27-alpine` container (`syntax is ok`, `test is successful`).
  - Confirmed `.gitignore` excludes `.env`, `.env.*` (except templates), `certs/`, `*.pem`, and `*.key`.
  - Verified targeted security, database foundation, and rate-limit regression suite (`9 passed`).
- **Pending Administrator-approved actions:**
  - Installing `mkcert` and running `mkcert -install` to trust the local Root CA in Windows.
  - Generating `./certs/fullchain.pem` and `./certs/privkey.pem` for `monthlybankqr.home.arpa`.
  - Adding `127.0.0.1 monthlybankqr.home.arpa` to `C:\Windows\System32\drivers\etc\hosts`.

---

## 2. Phase 1 – Certificate Installation Status

### Observed Pre-Check
| Check | Observed Result | Notes |
|---|---|---|
| Elevated Admin Shell | `is_admin=False` | Non-elevated session; cannot install system-wide tools or trust root CAs |
| `mkcert` Binary & CA | Missing (`CAROOT=False`) | No existing `mkcert` CA found; nothing overwritten |
| `./certs/` Directory | `CERTS_EXISTS=False` | Certificate/key pair not yet generated |
| `.gitignore` Protection | Verified (lines 23–29) | `.env`, `.env.*`, `certs/`, `*.pem`, `*.key` ignored |

### Exact Administrator Commands (Requires User Approval & Admin PowerShell)
Run these commands in an **elevated PowerShell (Run as Administrator)** from the repository root (`<PROJECT_ROOT>`):

```powershell
# 1. Install mkcert
winget install --id FiloSottile.mkcert -e

# 2. Create and trust local Root CA (after closing/reopening Admin PowerShell if PATH refreshes)
mkcert -install

# 3. Create ignored certs directory and issue leaf certificate with SAN monthlybankqr.home.arpa
mkdir certs
mkcert -cert-file certs\fullchain.pem -key-file certs\privkey.pem monthlybankqr.home.arpa

# 4. Verify certificate subject, issuer, validity dates, and SAN (without printing privkey.pem)
& "C:\Program Files\Git\usr\bin\openssl.exe" x509 -in certs\fullchain.pem -noout -subject -issuer -dates -ext subjectAltName
```

> **Security note:** Never print, commit, or share `certs\privkey.pem` or the `mkcert` Root CA private key (`rootCA-key.pem`).

---

## 3. Phase 2 – Windows `hosts` Configuration Status

### Observed Pre-Check
- Inspected `C:\Windows\System32\drivers\etc\hosts`: no entry for `monthlybankqr.home.arpa`.
- `Resolve-DnsName monthlybankqr.home.arpa -ErrorAction SilentlyContinue` returned `DNS_RESOLVED=NOT_FOUND`.

### Exact Administrator Command (Requires User Approval & Admin PowerShell)
Append the local loopback mapping without overwriting existing entries:

```powershell
Add-Content -Path "$env:SystemRoot\System32\drivers\etc\hosts" -Value "`r`n127.0.0.1 monthlybankqr.home.arpa"
```

Verify immediately afterward:

```powershell
Resolve-DnsName monthlybankqr.home.arpa
```

---

## 4. Phase 3 – Environment Configuration (`.env`)

### Changes Applied
Updated root `.env` (no secrets printed or regenerated):
- `APP_BASE_URL=https://monthlybankqr.home.arpa`
- `BACKEND_CORS_ORIGINS=https://monthlybankqr.home.arpa`
- `BIND_HOST=127.0.0.1`
- `APP_ENV=development` (retained as-is until cutover stage; unchanged)
- `backend/.env` left unchanged (`http://localhost:5173,http://127.0.0.1:5173` preserved for local non-Docker dev workflows).

### Secret Preservation Verification
| Check | Result | Method |
|---|---|---|
| `DATA_ENCRYPTION_KEY`, `SECRET_KEY`, `POSTGRES_PASSWORD` | `secrets_preserved_exact: True` | SHA-256 digest comparison before/after edit |
| `DATA_ENCRYPTION_KEY` Fernet compatibility | `FERNET_ROUNDTRIP=True` | In-memory `Fernet.encrypt`/`decrypt` roundtrip via `backend\.venv\Scripts\python.exe` without printing key |

---

## 5. Phase 4 – Validation Results

| Validation Check | Result | Observed Details |
|---|---|---|
| Docker Compose + HTTPS override validation | **PASS** | `docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml config --quiet` exited `0` |
| Compose resolved environment & mounts | **PASS** | `APP_BASE_URL: https://monthlybankqr.home.arpa`, `BACKEND_CORS_ORIGINS: https://monthlybankqr.home.arpa`, `frontend/nginx.local.ssl.conf` mounted, `/etc/nginx/certs` volume mapped, ports `80` & `443` bound to `host_ip: 127.0.0.1` |
| Ephemeral Nginx TLS syntax test | **PASS** | `nginx -t` with `frontend/nginx.local.ssl.conf`, `--add-host=backend:127.0.0.1`, and ephemeral in-container cert returned `syntax is ok` / `test is successful` |
| `.env` Fernet key roundtrip | **PASS** | `FERNET_ROUNDTRIP=True` |
| Targeted backend security & DB tests | **PASS** | `backend\.venv\Scripts\python.exe -m pytest tests/test_stage11_e2e_and_security.py tests/test_stage15a_db_foundation.py tests/test_stage20_1_security_and_rate_limit.py -q` -> `9 passed, 1 warning in 17.23s` |
| Windows certificate trust check | **PENDING** | Blocked until Admin runs `mkcert -install` and issues `certs\fullchain.pem` (`CERTS_EXISTS=False`) |
| `monthlybankqr.home.arpa` DNS resolution | **PENDING** | `DNS_RESOLVED=NOT_FOUND` until Admin adds `127.0.0.1 monthlybankqr.home.arpa` to Windows `hosts` |
| Live `https://monthlybankqr.home.arpa` probe | **PENDING** | Blocked on cert generation, `hosts` entry, and later approved container deployment |

---

## 6. Safety & Isolation Verification

Observed `docker ps` state confirms all existing containers remained running and untouched during Stage 21H:
- `monthlybankqr_postgres_prod` (`Up`, healthy) — no migrations executed, no records modified.
- `monthlybankqr_backend_prod` (`Up`, healthy) — not restarted or replaced.
- `monthlybankqr_scheduler_prod` (`Up`, healthy) — not restarted or replaced.
- `monthlybankqr_frontend_prod` (`Up`) — not restarted or replaced.
- `monthlybankqr_postgres_dev` (`Up`) — isolated development database intact.

Confirmed NOT performed in Stage 21H:
- No production database migrations (`20261208_0001`–`20261208_0003` remain unapplied in prod).
- No production container redeployment or restart.
- No Docker volume deletions or `docker compose down -v`.
- No secret regeneration or secret printing.
- No Windows scheduled backup task registration.
- No public port exposure (`BIND_HOST=127.0.0.1` enforced).

---

## 7. Remaining Blockers Before Production Local-HTTPS Cutover

1. **Administrator Host Setup (Stage 21H completion):**
   - Run the Administrator PowerShell commands in Sections 2 and 3 to install `mkcert`, trust the local CA (`mkcert -install`), issue `certs\fullchain.pem` / `certs\privkey.pem`, and add `127.0.0.1 monthlybankqr.home.arpa` to Windows `hosts`.
   - Re-verify `Resolve-DnsName monthlybankqr.home.arpa`, `openssl x509` SAN check, and Windows certificate trust.
2. **Pre-Cutover Production Operations (Separate Future Approval Required):**
   - Pre-migration production PostgreSQL backup + SHA-256 verification.
   - Production Alembic migrations (`20261208_0001` -> `20261208_0002` -> `20261208_0003`).
   - Setting `APP_ENV=production` when launching `docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml` and verifying HTTPS endpoints + QR links.
   - Registering the Windows daily backup task when approved.

# MonthlyBankQR — Stage 21G Local HTTPS Setup & Verification Report

**Stage:** 21G — Local HTTPS Setup and Verification (Preparation & Isolated Verification Only)  
**Date:** 2026-12-18  
**Approved Hostname:** `https://monthlybankqr.home.arpa` (Personal Windows PC only; `127.0.0.1` binding).  
**Safety Compliance:** Production PostgreSQL (`monthlybankqr_postgres_prod`), running production containers (`monthlybankqr_*_prod`), `.env`, `DATA_ENCRYPTION_KEY`, `SECRET_KEY`, Windows `hosts`, and existing backups were **not** modified. No public ports were exposed.

---

## 1. Phase 1 Pre-Checks (Observed Host State)

| Item Checked | Observed Result |
|---|---|
| `mkcert` Binary | Not installed (`mkcert_CAROOT_exists=False`) |
| `OpenSSL` Binary | Found (`C:\Program Files\Git\usr\bin\openssl.exe`) |
| `winget` Package Manager | Found (`%LOCALAPPDATA%\Microsoft\WindowsApps\winget.exe`) |
| Existing Local CA (`%LOCALAPPDATA%\mkcert`) | Does not exist (nothing overwritten) |
| Repo `./certs/` Directory | `certs_dir_exists=False` (no existing certificates overwritten) |
| Windows `hosts` File (`C:\Windows\System32\drivers\etc\hosts`) | Non-writable without Admin (`hosts_writable=False`); contains only Docker Desktop entries (`host.docker.internal`, `gateway.docker.internal`, `kubernetes.docker.internal`) and no `monthlybankqr.home.arpa` entry yet |

---

## 2. Changes Prepared in Repository (Non-Production Config Files)

- Created [nginx.local.ssl.conf](../frontend/nginx.local.ssl.conf) from `frontend/nginx.local.ssl.conf.template`:
  - `server_name monthlybankqr.home.arpa;`
  - HTTP `80` `/nginx-health` (`200 ok`) and `301 -> https://$host$request_uri` redirect;
  - TLS 1.2/1.3 (`listen 443 ssl; http2 on;`), `/etc/nginx/certs/fullchain.pem` + `/etc/nginx/certs/privkey.pem`;
  - HSTS, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`;
  - `/api/` reverse proxy to internal `http://backend:8000`.
- Created [docker-compose.prod.local-https.override.yml](../docker-compose.prod.local-https.override.yml) from `docker-compose.prod.local-https.override.yml.template`:
  - Keeps binding strictly localhost-only (`${BIND_HOST:-127.0.0.1}:${FRONTEND_PORT:-80}:80` and `${BIND_HOST:-127.0.0.1}:${FRONTEND_HTTPS_PORT:-443}:443`);
  - Mounts `./frontend/nginx.local.ssl.conf:/etc/nginx/conf.d/default.conf:ro` and `./certs:/etc/nginx/certs:ro`;
  - Validated combined Compose syntax (`docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml config --quiet` exited **`0`**).
- Updated [.env.production.example](../.env.production.example) with `APP_BASE_URL=https://monthlybankqr.home.arpa` and `BACKEND_CORS_ORIGINS=https://monthlybankqr.home.arpa` (placeholders only; `.env` left untouched).

---

## 3. Phase 2–4 Commands Requiring Owner / Administrator Approval

Because installing a Trusted Root CA (`mkcert -install`) and editing `C:\Windows\System32\drivers\etc\hosts` require Windows Administrator elevation (and `.env` must not be modified without cutover approval), execute these exact commands in an **Administrator PowerShell** once approved:

```powershell
# 1. Install mkcert cleanly (one-time)
winget install --id FiloSottile.mkcert -e

# 2. Install local mkcert Root CA into Windows Trusted Root Store (UAC prompt)
mkcert -install

# 3. Generate local TLS cert + private key into gitignored ./certs/ directory
mkdir certs
mkcert -cert-file certs\fullchain.pem -key-file certs\privkey.pem monthlybankqr.home.arpa

# 4. Verify certificate hostname SAN, issuer, and validity
& "C:\Program Files\Git\usr\bin\openssl.exe" x509 -in certs\fullchain.pem -noout -subject -issuer -dates -ext subjectAltName

# 5. Add Windows hosts entry for RFC 8375 local hostname
Add-Content -Path "$env:SystemRoot\System32\drivers\etc\hosts" -Value "`r`n127.0.0.1 monthlybankqr.home.arpa"

# 6. Update root .env (keeping existing SECRET_KEY, POSTGRES_PASSWORD, and DATA_ENCRYPTION_KEY unchanged):
#    APP_ENV=production
#    DEBUG=false
#    APP_BASE_URL=https://monthlybankqr.home.arpa
#    BACKEND_CORS_ORIGINS=https://monthlybankqr.home.arpa
#    BIND_HOST=127.0.0.1
```

---

## 4. Phase 6 Isolated HTTPS End-to-End Verification Results

Tested end-to-end inside an isolated ephemeral container stack (`monthlybankqr_lt_*_21g` bound strictly to `127.0.0.1:8091` / `127.0.0.1:8444`, using an ephemeral scratch OpenSSL SAN certificate deleted cleanly in `finally:`):

| Verification Check | Observed Result |
|---|---|
| `nginx -t` Inside TLS Container | **Passed** (`nginx: configuration file /etc/nginx/nginx.conf test is successful`) |
| HTTP `/nginx-health` (`127.0.0.1:8091`) | **Passed** (`HTTP 200 ok`) |
| HTTP -> HTTPS Redirect (`127.0.0.1:8091/`) | **Passed** (`HTTP 301` -> `Location: https://monthlybankqr.home.arpa/`) |
| TLS Handshake & SAN Validation | **Passed** (`TLSv1.3`, `CN=monthlybankqr.home.arpa`, `SAN=DNS:monthlybankqr.home.arpa`) |
| HTTPS SPA & Security Headers | **Passed** (`HTTP 200`, `<div id="root">`, `HSTS max-age=31536000`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`) |
| HTTPS Backend API Health (`APP_ENV=production`) | **Passed** (`{'status': 'ok', 'app_name': 'MonthlyBankQR', 'environment': 'production', 'database_connected': True}`) |
| CORS Preflight (`Origin: https://monthlybankqr.home.arpa`) | **Passed** (`Access-Control-Allow-Origin: https://monthlybankqr.home.arpa`) |
| Auth + Report PDF + Production QR Issue & Verify | **Passed** (`POST /auth/register` `201`, `POST /reports/generate` `201`, `POST /qr/{id}/regenerate` `200`, `is_development_only=False`, `verification_url` starts with `https://monthlybankqr.home.arpa/verify/`, `GET /qr/verify/{token}` `200`, `integrity_passed=True`) |

---

## 5. Remaining Actions Pending Approval

1. **Install `mkcert`, run `mkcert -install`, and generate `./certs/{fullchain,privkey}.pem`** for `monthlybankqr.home.arpa` (Administrator PowerShell).
2. **Add `127.0.0.1 monthlybankqr.home.arpa` to Windows `hosts`** (Administrator PowerShell).
3. **Add `APP_BASE_URL=https://monthlybankqr.home.arpa` and `BACKEND_CORS_ORIGINS=https://monthlybankqr.home.arpa` to `.env`** (preserving existing `DATA_ENCRYPTION_KEY`, `SECRET_KEY`, and `POSTGRES_PASSWORD`).
4. **Approved Cutover Window:** Take pre-migration backup (`scripts/backup_postgres.py`), run `alembic upgrade head`, deploy `docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml up -d --build`, and register backup & recovery tasks.

**Stage 21G stopped here; awaiting administrator / owner approval before executing host, `.env`, or production deployment operations.**

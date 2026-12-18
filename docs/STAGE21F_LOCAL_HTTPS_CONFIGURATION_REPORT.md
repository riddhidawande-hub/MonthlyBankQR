# MonthlyBankQR — Stage 21F Personal PC HTTPS & Production Environment Configuration Report

**Stage:** 21F — Personal PC HTTPS and Production Environment Configuration (Preparation Only)  
**Date:** 2026-12-18  
**Hosting Decision:** Owner's personal Windows PC only (no cloud/VPS hosting; no public ports or port forwarding).  
**Safety Compliance:** Production PostgreSQL (`monthlybankqr_postgres_prod`), running containers (`monthlybankqr_*_prod`), existing `.env` secrets, and `DATA_ENCRYPTION_KEY` were **not** modified or rotated. Zero fake certificates were generated, and zero real secrets are printed.

---

## 1. Codebase Inspection: `APP_ENV`, `APP_BASE_URL`, CORS & QR Validation

Inspected `backend/app/core/config.py`, `backend/app/services/qr_service.py`, `frontend/src/lib/api.ts`, and `frontend/src/context/AuthContext.tsx`:
- **Production Security Guard (`config.py:73-86`):** When `APP_ENV == "production"`:
  - `SECRET_KEY` must be `>= 32` chars; `DEBUG` must be `False`;
  - `APP_BASE_URL` **must start with `https://` AND must NOT contain `"localhost"` or `"127.0.0.1"`**;
  - `BACKEND_CORS_ORIGINS` must not contain `"*"`.
- **QR Verification URL Builder (`qr_service.py:36-51`):** In `APP_ENV == "production"`, refuses to issue/regenerate QR verification URLs unless `APP_BASE_URL` starts with `https://` and excludes `localhost`/`127.0.0.1`.
- **Frontend API & Auth (`api.ts`, `AuthContext.tsx`):**
  - `API_BASE_URL` defaults to **`/api/v1`** (same-origin relative proxy through Nginx -> `http://backend:8000`).
  - Auth uses **`Authorization: Bearer <token>`** stored in `localStorage` (`monthlybankqr_access_token`), **not** HTTP cookies (no `SameSite`/`Secure` cookie domain failure risk).

---

## 2. Comparison of Safe Access Options on a Personal Windows PC

| Option | Compatibility with `APP_ENV=production` | Security & QR Behavior | Tradeoffs |
|---|---|---|---|
| **A. Localhost-only HTTP (`http://127.0.0.1`)** | **Incompatible (`RuntimeError` at boot)** unless switched to `APP_ENV=development` (`DEBUG=false`) | Safe only on loopback (`127.0.0.1`); QR tokens get `is_development_only=true` | Bypasses `production` strict startup/fail-closed Redis `503` checks if downgraded from `production`; unsafe if exposed to Wi-Fi/LAN. |
| **B. Localhost HTTPS with trusted local cert (`https://localhost`)** | **Still Incompatible (`RuntimeError`)** because `"localhost"` substring is explicitly rejected by `config.py:82` and `qr_service.py:41` | Encrypted loopback transport | Rejected by existing `production` validators without weakening security checks. |
| **C. Reserved Local Hostname HTTPS (`https://monthlybankqr.home.arpa`) via local CA (`mkcert`)** | **100% Compatible with `APP_ENV=production`** | Full TLS 1.2/1.3 + HSTS + trusted browser lock + non-dev QR URLs + Redis fail-closed `503` | Requires one-time Windows `hosts` entry + local CA install (`mkcert -install`); college LAN clients also need the internal DNS/hosts entry + root CA trust. |
| **D. Controlled College LAN HTTPS via Institutional CA** | **Compatible with `APP_ENV=production`** (e.g., `https://<campus-internal-host>`) | End-to-end encrypted over shared college Wi-Fi/LAN; safe for multi-user logins & CSV/PDF uploads | Requires campus IT / internal DNS + college-trusted certificate authority; must restrict Windows Firewall to trusted LAN subnet. |

---

## 3. Recommended Simplest Secure Configuration

**Recommendation: Option C (`https://monthlybankqr.home.arpa` bound to `127.0.0.1`, powered by `mkcert`)** for personal PC use — upgrading to **Option D** if controlled college LAN access is later authorized.

- **Why `.home.arpa`?** RFC 8375 permanently reserves `.home.arpa` for residential/personal internal networks (never resolves publicly), satisfies `APP_ENV=production` (`https://` and non-`localhost`), works alongside Windows `C:\Windows\System32\drivers\etc\hosts`, and avoids inventing external domains or weakening `config.py` / `qr_service.py` security rules.
- **Templates Prepared (Non-Production / Untested Until Approved Cert Creation):**
  - [nginx.local.ssl.conf.template](../frontend/nginx.local.ssl.conf.template)
  - [docker-compose.prod.local-https.override.yml.template](../docker-compose.prod.local-https.override.yml.template) (validated via `docker compose ... config --quiet` exit `0`)
  - Updated [.gitignore](../.gitignore) to ignore `certs/`, `*.pem`, and `*.key`.

---

## 4. Configuration Examples (Placeholder Secrets Only)

### 4.1 `.env` Additions (Keep Existing `SECRET_KEY`, `POSTGRES_PASSWORD`, and `DATA_ENCRYPTION_KEY` Intact!)
```dotenv
# Personal Windows PC Local HTTPS Mode (RFC 8375 local hostname)
APP_ENV=production
DEBUG=false
APP_BASE_URL=https://monthlybankqr.home.arpa
BACKEND_CORS_ORIGINS=https://monthlybankqr.home.arpa

# Localhost-only binding (change BIND_HOST to <PC_LAN_IP> ONLY for firewall-restricted college LAN)
BIND_HOST=127.0.0.1
FRONTEND_PORT=80
FRONTEND_HTTPS_PORT=443
```
*(Controlled College LAN example: replace `monthlybankqr.home.arpa` with your campus-resolved internal hostname `https://<campus-lan-hostname>` in both `APP_BASE_URL` and `BACKEND_CORS_ORIGINS`, and set `BIND_HOST=<PC_STATIC_LAN_IP>`.)*

---

## 5. Exact Setup, Certificate Install, Trust & Renewal Commands (Run Only After Approval)

Currently verified read-only on this PC: neither `mkcert` nor `openssl` is installed yet, `./certs/` does not exist, and `hosts` contains no `monthlybankqr` entries.

```powershell
# 1. Install mkcert cleanly on Windows (one-time, requires Administrator PowerShell)
winget install FiloSottile.mkcert

# 2. Install local mkcert Root CA into Windows Trusted Root Certification Authorities store
mkcert -install

# 3. Generate locally trusted certificate for RFC 8375 domain into gitignored ./certs/ directory
mkdir certs
mkcert -cert-file certs\fullchain.pem -key-file certs\privkey.pem monthlybankqr.home.arpa

# 4. Map hostname locally in C:\Windows\System32\drivers\etc\hosts (Administrator PowerShell)
Add-Content -Path "$env:SystemRoot\System32\drivers\etc\hosts" -Value "`n127.0.0.1 monthlybankqr.home.arpa"

# 5. Materialize active Nginx & Compose override files from templates
Copy-Item frontend\nginx.local.ssl.conf.template frontend\nginx.local.ssl.conf
Copy-Item docker-compose.prod.local-https.override.yml.template docker-compose.prod.local-https.override.yml

# 6. Validate Nginx certificate mount & combined Compose config before deploying
docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml config --quiet
```

- **Certificate Paths Verified:** Host `./certs/fullchain.pem` & `./certs/privkey.pem` mount read-only to `/etc/nginx/certs/fullchain.pem` & `/etc/nginx/certs/privkey.pem`, matching `ssl_certificate` / `ssl_certificate_key` in `frontend/nginx.local.ssl.conf.template` and `server_name monthlybankqr.home.arpa;`.
- **Renewal & LAN Trust:** `mkcert` certs default to ~27 months (`825` days) validity; renew before expiry by re-running step 3 and reloading Nginx (`docker exec monthlybankqr_frontend_prod nginx -s reload`). If controlled college LAN devices connect, either use a college-CA-issued certificate OR install the `mkcert` root CA (`mkcert -CAROOT\rootCA.pem`) on authorized client devices (never distribute `rootCA-key.pem`!).

---

## 6. Localhost vs LAN Differences & Security Risks

- **JWT & CORS Under `https://monthlybankqr.home.arpa`:**
  - Frontend SPA loads from `https://monthlybankqr.home.arpa/` and sends API calls to `/api/v1/...` (same-origin HTTPS).
  - HTTP port `80` redirects `301 -> https://$host$request_uri` (while keeping `/nginx-health` HTTP `200` for Docker container health checks).
  - Nginx injects `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, and `X-Forwarded-Proto https` for Uvicorn `--proxy-headers`.
  - QR codes generated in `APP_ENV=production` embed `https://monthlybankqr.home.arpa/verify/<token>` (`is_development_only=false`). *(Note: phones on an external cellular network cannot resolve `.home.arpa` because this PC is not exposed to the public internet.)*
- **Security Risks:**
  1. **Root CA Private Key Hygiene:** Protecting `mkcert -CAROOT\rootCA-key.pem` on the owner's PC is critical; never copy or share the Root CA private key.
  2. **LAN HTTP Risks:** Do not run plain HTTP (`BIND_HOST=<LAN_IP>`) over college Wi-Fi; shared Wi-Fi attackers can sniff Bearer JWTs and uploaded statements.
  3. **Hostname Alignment:** Every browser-accessible URL must match `APP_BASE_URL` and `BACKEND_CORS_ORIGINS` identically.

---

## 7. Verification Checklist (For Approved Execution Window)

- [ ] Install `mkcert`, run `mkcert -install`, generate `./certs/fullchain.pem` + `./certs/privkey.pem`, and verify `certs/` is untracked (`git status` clean if Git initialized).
- [ ] Add `127.0.0.1 monthlybankqr.home.arpa` to Windows `hosts` file and copy templates (`nginx.local.ssl.conf`, `docker-compose.prod.local-https.override.yml`).
- [ ] Add `APP_BASE_URL=https://monthlybankqr.home.arpa` and update `BACKEND_CORS_ORIGINS=https://monthlybankqr.home.arpa` in `.env` **without touching `DATA_ENCRYPTION_KEY`, `SECRET_KEY`, or `POSTGRES_PASSWORD`**.
- [ ] Execute approved Stage 21E pre-migration backup (`scripts/backup_postgres.py`), isolated restore test, and `alembic upgrade head`.
- [ ] Deploy stack with `docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml up -d --build`.
- [ ] Confirm `https://monthlybankqr.home.arpa/api/v1/health` returns HTTP `200` (`database_connected: true`), `http://127.0.0.1/` redirects `301` to HTTPS, HSTS + security headers are present, login/upload/PDF/QR verification succeed, and `docker ps` shows all 5 containers `healthy`.

**Stage 21F preparation complete; stopped here pending explicit approval before applying `.env` updates, generating certificates, migrating, or deploying.**

# STAGE 21H – FINAL LOCAL HTTPS VERIFICATION REPORT

**Project:** MonthlyBankQR  
**Host Scope:** Personal Windows PC only  
**Approved Hostname:** `https://monthlybankqr.home.arpa`  
**Verification Date:** 2026-12-18  
**Overall Local HTTPS Status:** **VERIFIED (Isolated End-to-End Test Passed; Production Containers Untouched)**

---

## 1. Executive Summary

Following completion of the Administrator setup (`mkcert v1.4.4`, Windows Root CA trust installation, `certs/fullchain.pem` & `certs/privkey.pem` generation, and Windows `hosts` loopback entry), all Stage 21H local HTTPS verification checks passed against an isolated container stack on `127.0.0.1:8091` / `127.0.0.1:8444`.

- **No production containers were started, stopped, restarted, recreated, or modified.**
- **No production database connections or migrations were run.**
- **No `.env` files, secrets, Docker volumes, or backups were modified or exposed.**

---

## 2. Certificate, Key, DNS & Windows Trust Verification (Tasks 1–4)

| Check | Result | Observed Output / Details |
|---|---|---|
| Certificate & Private Key Existence | **PASS** | `certs\fullchain.pem` (`True`), `certs\privkey.pem` (`True`) |
| Certificate Subject & Issuer | **PASS** | Subject: `O=mkcert development certificate, OU=<WINDOWS_PC>\\<LOCAL_USER>@<WINDOWS_PC> (<OWNER_NAME>)`; Issuer: `O=mkcert development CA, OU=<WINDOWS_PC>\\<LOCAL_USER>@<WINDOWS_PC> (<OWNER_NAME>), CN=mkcert <WINDOWS_PC>\\<LOCAL_USER>@<WINDOWS_PC> (<OWNER_NAME>)` |
| Certificate Validity Window | **PASS** | `notBefore=Dec 18 14:56:52 2026 GMT`, `notAfter=Mar 18 14:56:52 2029 GMT` |
| Certificate SAN | **PASS** | `X509v3 Subject Alternative Name: DNS:monthlybankqr.home.arpa` |
| Cert / Private Key Match | **PASS** | Public key SHA-256 identical (`be00cbaf3c1f366ce5856b90ad1a88b124a1537b8e1c5ce3c8264f102984c789`); private key contents never printed |
| Hostname Resolution | **PASS** | `Resolve-DnsName monthlybankqr.home.arpa` -> `A 127.0.0.1` |
| `mkcert` & CA Root | **PASS** | `mkcert v1.4.4`, `CAROOT_EXISTS=True` |
| OpenSSL Chain Verification | **PASS** | `openssl verify -CAfile "<CAROOT>\rootCA.pem" certs\fullchain.pem` -> `certs\fullchain.pem: OK` |
| Windows Trust Store | **PASS** | Present in `Cert:\CurrentUser\Root` (`Thumbprint: 5683CE0FC2FC1F68610AB7514179C65A8C30FBB0`, `NotBefore: 18-12-2026`, `NotAfter: 18-12-2036`) |

---

## 3. Nginx TLS & Docker Compose Configuration Inspection (Task 5)

Inspected [`frontend/nginx.local.ssl.conf`](../frontend/nginx.local.ssl.conf), [`docker-compose.prod.yml`](../docker-compose.prod.yml), and [`docker-compose.prod.local-https.override.yml`](../docker-compose.prod.local-https.override.yml):

- **HTTP (`:80`) Server Block** (`frontend/nginx.local.ssl.conf`):
  - `server_name monthlybankqr.home.arpa;`
  - Serves `200 "ok\n"` on `/nginx-health` for Docker health check.
  - Redirects all other paths with `301 https://$host$request_uri`.
- **HTTPS (`:443`) Server Block** (`frontend/nginx.local.ssl.conf`):
  - `listen 443 ssl; http2 on; server_name monthlybankqr.home.arpa;`
  - Mounts `/etc/nginx/certs/fullchain.pem` and `/etc/nginx/certs/privkey.pem` read-only (`./certs:/etc/nginx/certs:ro`).
  - `ssl_protocols TLSv1.2 TLSv1.3;`, `ssl_prefer_server_ciphers on;`.
  - Security headers: `Strict-Transport-Security`, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`.
  - Proxies `/api/` to `http://backend:8000` with `Host`, `X-Real-IP`, `X-Forwarded-For`, and `X-Forwarded-Proto https`.
- **Compose Binding & Service Isolation** (`docker-compose.prod.yml` + `docker-compose.prod.local-https.override.yml`):
  - `postgres` and `redis` expose no host ports (internal Docker network only).
  - `backend` sets `APP_ENV: production` (`--proxy-headers --forwarded-allow-ips *`), uses `APP_BASE_URL` and `BACKEND_CORS_ORIGINS` from `.env` (`https://monthlybankqr.home.arpa`).
  - `frontend` binds `${BIND_HOST:-127.0.0.1}:${FRONTEND_PORT:-80}:80` and `${BIND_HOST:-127.0.0.1}:${FRONTEND_HTTPS_PORT:-443}:443`.

---

## 4. Isolated End-to-End HTTPS Verification on Ports `8091` / `8444` (Tasks 6–8)

### Isolated Test Topology
Created temporary network `stage21h_https_net` with 4 ephemeral containers (`stage21h_test_pg`, `stage21h_test_redis`, `stage21h_test_backend` aliased as `backend`, and `stage21h_test_frontend` using `monthlybankqr-frontend:latest` with `./frontend/nginx.local.ssl.conf` and `./certs` mounted read-only), bound strictly to `127.0.0.1:8091->80/tcp` and `127.0.0.1:8444->443/tcp`. Used disposable in-memory test DB/Fernet/JWT credentials inside the ephemeral test backend without touching `.env` or production services.

### Observed Results

| Verification Check | Result | Details |
|---|---|---|
| Port Binding Check | **PASS** | `stage21h_test_frontend` bound exclusively to `127.0.0.1:8091->80/tcp, 127.0.0.1:8444->443/tcp` |
| OpenSSL TLS Handshake | **PASS** | `Protocol: TLSv1.3`, `Cipher: TLS_AES_256_GCM_SHA384`, `Verify return code: 0 (ok)` against `rootCA.pem` |
| HTTP `:8091` `/nginx-health` | **PASS** | PowerShell `Invoke-WebRequest http://monthlybankqr.home.arpa:8091/nginx-health` -> `200` |
| HTTP `:8091` -> HTTPS Redirect | **PASS** | `curl.exe --noproxy "*" http://monthlybankqr.home.arpa:8091/api/v1/health` -> `301` -> `https://monthlybankqr.home.arpa/api/v1/health` |
| HTTPS `:8444` `/nginx-health` (Windows Trust) | **PASS** | PowerShell `Invoke-WebRequest https://monthlybankqr.home.arpa:8444/nginx-health` (strict default Windows certificate validation, no `-SkipCertificateCheck`) -> `200 ok` |
| HTTPS `:8444` `/` Frontend + Headers (Windows Trust) | **PASS** | Status `200` (`476` bytes SPA `index.html`); verified `Strict-Transport-Security: max-age=31536000; includeSubDomains`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()` |
| HTTPS `:8444` `/api/v1/health` Proxy (Windows Trust) | **PASS** | PowerShell `Invoke-WebRequest https://monthlybankqr.home.arpa:8444/api/v1/health` -> `200` `{"status":"ok","app_name":"MonthlyBankQR","environment":"production","database_connected":true}` |
| HTTPS `:8444` CORS Origin Header | **PASS** | Request with `Origin: https://monthlybankqr.home.arpa` returned `200` with `Access-Control-Allow-Origin: https://monthlybankqr.home.arpa` |
| Windows `curl.exe` without `-k` | **OBSERVED NOTE** | First run hit outbound shell proxy (`403`); with `--noproxy "*"` (still no `-k` or `--ssl-no-revoke`), Windows Schannel reported `curl: (35) schannel: next InitializeSecurityContext failed: CRYPT_E_NO_REVOCATION_CHECK (0x80092012)` because `mkcert` local certs have no online CRL/OCSP endpoint (`SSL_VERIFY=0` reached before CRL check). Native Windows PowerShell/.NET HTTP stack verified full certificate trust cleanly without bypassing validation. |
| Isolated Container Cleanup | **PASS** | Removed only `stage21h_test_frontend`, `stage21h_test_backend`, `stage21h_test_redis`, `stage21h_test_pg`, and `stage21h_https_net` |

---

## 5. Safety Verification

Confirmed via `docker ps -a` after cleanup:
- `monthlybankqr_postgres_prod`: `Up 35 minutes (healthy)` — untouched.
- `monthlybankqr_backend_prod`: `Up 35 minutes (healthy)` — untouched.
- `monthlybankqr_scheduler_prod`: `Up 35 minutes (healthy)` — untouched.
- `monthlybankqr_frontend_prod`: `Up 35 minutes` — untouched (still on legacy pre-cutover `0.0.0.0:80->80/tcp` until approved deployment).
- `monthlybankqr_postgres_dev`: `Exited (255) 35 minutes ago` — untouched.
- No Docker volumes or backups were deleted; no migrations were run; `.env` and secrets were not modified.

---

## 6. Remaining Blockers Before Production Cutover

1. **Production Database Backup & Migrations (Not Executed in Stage 21H):**
   - Take a verified pre-migration production PostgreSQL backup + SHA-256 checksum.
   - Apply pending Alembic revisions (`20261208_0001` -> `20261208_0002` -> `20261208_0003`) to production PostgreSQL only upon explicit deployment approval.
2. **Production Stack Cutover (Not Executed in Stage 21H):**
   - Redeploy using `docker compose -f docker-compose.prod.yml -f docker-compose.prod.local-https.override.yml up -d --build` (which updates `monthlybankqr_frontend_prod` from `0.0.0.0:80` to `127.0.0.1:80` + `127.0.0.1:443`, brings up `redis`, and applies updated `APP_BASE_URL` / `BACKEND_CORS_ORIGINS`), only when approved.
3. **Windows Daily Backup Task Registration (Not Executed in Stage 21H):**
   - Register the daily Windows Task Scheduler backup job only when approved.
4. **Domain / External Format Caveats (Carried Forward):**
   - `monthlybankqr.home.arpa` is local-only via Windows `hosts` and `mkcert` CA (not publicly routable; if Windows `curl.exe` CLI is used manually for smoke tests, note Schannel's `CRYPT_E_NO_REVOCATION_CHECK` on CRL-less local `mkcert` certs unless `--ssl-no-revoke` is intentionally passed, while browsers and PowerShell `Invoke-WebRequest` trust the `mkcert` CA directly).
   - Real redacted bank/UPI sample format verification and Account Aggregator provider configuration remain pending external inputs.

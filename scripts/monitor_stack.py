"""Monitor backend, frontend, PostgreSQL, Redis, and scheduler health with strict HTTPS TLS checks."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import urllib.error
import urllib.request

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BASE_URL = "https://monthlybankqr.home.arpa"
DEFAULT_LOG_FILE = REPO_ROOT / "logs" / "monitor.log"


def _log(log_file: Path, level: str, message: str) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    line = f"{ts} [{level}] {message}"
    with log_file.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    print(line)


def _send_webhook_alert(alerts: list[str], log_file: Path) -> None:
    webhook_url = os.environ.get("ALERT_WEBHOOK_URL", "").strip()
    if not webhook_url or not alerts:
        return
    payload = json.dumps({"service": "MonthlyBankQR", "alerts": alerts}).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            _log(log_file, "INFO", f"Alert webhook notified (status={resp.status}).")
    except Exception as exc:
        _log(log_file, "WARNING", f"Failed to deliver alert webhook: {type(exc).__name__}")


def _resolve_mkcert_ca_file() -> Path:
    res = subprocess.run(
        ["mkcert", "-CAROOT"],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0 or not res.stdout.strip():
        raise RuntimeError("mkcert -CAROOT failed; cannot verify local HTTPS Root CA.")
    ca_file = Path(res.stdout.strip()) / "rootCA.pem"
    if not ca_file.exists():
        raise FileNotFoundError(f"mkcert Root CA not found at {ca_file}")
    return ca_file


def _build_https_opener(base_url: str) -> urllib.request.OpenerDirector:
    handlers: list[urllib.request.BaseHandler] = [urllib.request.ProxyHandler({})]
    if base_url.lower().startswith("https://"):
        ca_file = _resolve_mkcert_ca_file()
        ctx = ssl.create_default_context(cafile=str(ca_file))
        ctx.check_hostname = True
        ctx.verify_mode = ssl.CERT_REQUIRED
        handlers.append(urllib.request.HTTPSHandler(context=ctx))
    return urllib.request.build_opener(*handlers)


def _inspect_container_health(container_name: str) -> tuple[bool, str]:
    res = subprocess.run(
        [
            "docker",
            "inspect",
            "--format",
            "{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}",
            container_name,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        return False, f"inspect_failed:{res.stderr.strip()}"
    parts = res.stdout.strip().split("|")
    state = parts[0] if parts else "unknown"
    health = parts[1] if len(parts) > 1 else "none"
    ok = state == "running" and health in ("healthy", "none")
    return ok, f"state={state},health={health}"


def check_stack(base_url: str, log_file: Path) -> int:
    alerts: list[str] = []

    try:
        opener = _build_https_opener(base_url)
    except Exception as exc:
        msg = f"[ALERT][TLS] Failed to initialize strict mkcert CA verification: {exc}"
        _log(log_file, "ALERT", msg)
        _send_webhook_alert([msg], log_file)
        return 1

    # 1. Backend API + DB connectivity over verified HTTPS
    try:
        with opener.open(f"{base_url.rstrip('/')}/api/v1/health", timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if resp.status != 200 or data.get("status") != "ok":
                alerts.append(f"[ALERT][BACKEND] Unexpected health response: status={resp.status}")
            elif not data.get("database_connected"):
                alerts.append("[ALERT][DATABASE] Backend reports database_connected=false")
            else:
                _log(log_file, "OK", "Backend API healthy over verified HTTPS and database_connected=true")
    except Exception as exc:
        alerts.append(f"[ALERT][BACKEND] HTTPS health endpoint unreachable ({type(exc).__name__})")

    # 2. Frontend Nginx HTTPS check
    try:
        with opener.open(f"{base_url.rstrip('/')}/", timeout=5) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
            if resp.status == 200 and '<div id="root">' in body:
                _log(log_file, "OK", "Frontend Nginx serving SPA over verified HTTPS (200)")
            else:
                alerts.append(f"[ALERT][FRONTEND] Unexpected frontend response (status={resp.status})")
    except Exception as exc:
        alerts.append(f"[ALERT][FRONTEND] HTTPS frontend unreachable ({type(exc).__name__})")

    # 3. Inspect all 5 production containers
    containers = (
        ("DATABASE", "monthlybankqr_postgres_prod", "PostgreSQL"),
        ("REDIS", "monthlybankqr_redis_prod", "Redis"),
        ("BACKEND", "monthlybankqr_backend_prod", "Backend"),
        ("SCHEDULER", "monthlybankqr_scheduler_prod", "Scheduler"),
        ("FRONTEND", "monthlybankqr_frontend_prod", "Frontend"),
    )
    for tag, container_name, label in containers:
        ok, info = _inspect_container_health(container_name)
        if ok:
            _log(log_file, "OK", f"{label} container healthy ({info})")
        else:
            alerts.append(f"[ALERT][{tag}] {label} container unhealthy ({info})")

    if alerts:
        for alert in alerts:
            _log(log_file, "ALERT", alert)
        _send_webhook_alert(alerts, log_file)
        return 1

    _log(
        log_file,
        "OK",
        "All 5 production services (postgres, redis, backend, scheduler, frontend) and HTTPS endpoints healthy.",
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Monitor MonthlyBankQR production stack.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--log-file", type=Path, default=DEFAULT_LOG_FILE)
    args = parser.parse_args()
    return check_stack(args.base_url, args.log_file)


if __name__ == "__main__":
    sys.exit(main())

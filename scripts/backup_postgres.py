"""Automated PostgreSQL backup script with 30-day retention and safe logging.

Stores timestamped pg_dump custom-format archives outside the database
container and Docker volume under <repo>/backups/postgres/.
Never logs passwords, connection strings, or sensitive financial data.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BACKUP_DIR = REPO_ROOT / "backups" / "postgres"
DEFAULT_LOG_FILE = REPO_ROOT / "backups" / "logs" / "backup.log"
RETENTION_DAYS = 30


def _read_env_defaults(env_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not env_path.exists():
        return values
    for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        values[key.strip()] = val.strip().strip('"').strip("'")
    return values


def _log_event(log_file: Path, level: str, message: str) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entry = f"{ts} [{level}] {message}\n"
    with log_file.open("a", encoding="utf-8") as fh:
        fh.write(entry)
    print(entry.strip())


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _prune_old_backups(backup_dir: Path, retention_days: int) -> int:
    cutoff = datetime.now(timezone.utc).timestamp() - (retention_days * 86400)
    removed = 0
    for file_path in backup_dir.glob("monthlybankqr_*.dump"):
        if file_path.stat().st_mtime < cutoff:
            sha_path = file_path.with_suffix(".dump.sha256")
            file_path.unlink(missing_ok=True)
            sha_path.unlink(missing_ok=True)
            removed += 1
    return removed


def run_backup(
    compose_file: Path,
    backup_dir: Path,
    log_file: Path,
    retention_days: int,
) -> Path:
    env_vars = _read_env_defaults(REPO_ROOT / ".env")
    pg_user = os.environ.get("POSTGRES_USER") or env_vars.get("POSTGRES_USER") or "monthlybankqr_user"
    pg_db = os.environ.get("POSTGRES_DB") or env_vars.get("POSTGRES_DB") or "monthlybankqr"

    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    dump_path = backup_dir / f"monthlybankqr_{stamp}.dump"
    sha_path = backup_dir / f"monthlybankqr_{stamp}.dump.sha256"
    if dump_path.exists() or sha_path.exists():
        raise RuntimeError(f"Refusing to overwrite existing backup archive: {dump_path.name}")

    proc_env = os.environ.copy()
    proc_env.setdefault(
        "APP_BASE_URL",
        env_vars.get("APP_BASE_URL") or "https://monthlybankqr.home.arpa",
    )

    cmd = [
        "docker",
        "compose",
        "-f",
        str(compose_file),
        "exec",
        "-T",
        "postgres",
        "pg_dump",
        "-U",
        pg_user,
        "-Fc",
        "--no-owner",
        "--no-privileges",
        pg_db,
    ]

    try:
        with dump_path.open("wb") as out_fh:
            result = subprocess.run(
                cmd,
                cwd=str(REPO_ROOT),
                env=proc_env,
                stdout=out_fh,
                stderr=subprocess.PIPE,
                check=False,
            )
        if result.returncode != 0:
            err_text = result.stderr.decode("utf-8", errors="replace").strip()
            dump_path.unlink(missing_ok=True)
            raise RuntimeError(f"pg_dump failed (exit={result.returncode}): {err_text}")

        size_bytes = dump_path.stat().st_size
        if size_bytes == 0:
            dump_path.unlink(missing_ok=True)
            raise RuntimeError("pg_dump produced an empty file (0 bytes).")

        # Verify archive TOC via pg_restore --list
        with dump_path.open("rb") as in_fh:
            verify = subprocess.run(
                [
                    "docker",
                    "compose",
                    "-f",
                    str(compose_file),
                    "exec",
                    "-T",
                    "postgres",
                    "pg_restore",
                    "--list",
                ],
                cwd=str(REPO_ROOT),
                env=proc_env,
                stdin=in_fh,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                check=False,
            )
        if verify.returncode != 0:
            err_text = verify.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"pg_restore --list verification failed: {err_text}")

        checksum = _sha256_file(dump_path)
        sha_path.write_text(f"{checksum}  {dump_path.name}\n", encoding="utf-8")

        pruned = _prune_old_backups(backup_dir, retention_days)
        _log_event(
            log_file,
            "SUCCESS",
            f"Backup created: {dump_path.name} ({size_bytes} bytes, sha256={checksum[:12]}...), pruned={pruned}",
        )
        return dump_path
    except Exception as exc:
        _log_event(log_file, "FAILURE", f"PostgreSQL backup failed: {exc}")
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="Run MonthlyBankQR PostgreSQL backup.")
    parser.add_argument(
        "--compose-file",
        type=Path,
        default=REPO_ROOT / "docker-compose.prod.yml",
    )
    parser.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP_DIR)
    parser.add_argument("--log-file", type=Path, default=DEFAULT_LOG_FILE)
    parser.add_argument("--retention-days", type=int, default=RETENTION_DAYS)
    parser.add_argument(
        "--verify-restore",
        action="store_true",
        help="Run isolated temporary container/volume restore verification after backup.",
    )
    args = parser.parse_args()

    try:
        dump_path = run_backup(args.compose_file, args.backup_dir, args.log_file, args.retention_days)
        if args.verify_restore:
            restore_script = Path(__file__).resolve().parent / "test_restore_temp_db.py"
            restore_res = subprocess.run(
                [sys.executable, str(restore_script), "--file", str(dump_path), "--log-file", str(args.log_file)],
                cwd=str(REPO_ROOT),
                check=False,
            )
            if restore_res.returncode != 0:
                return restore_res.returncode
        return 0
    except Exception:
        return 1


if __name__ == "__main__":
    sys.exit(main())

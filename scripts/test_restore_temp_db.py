"""Test restoring the latest PostgreSQL backup into an isolated temporary database.

NEVER overwrites or restores into the existing staging/production database.
Spins up an isolated ephemeral postgres:16-alpine container, restores the .dump
archive into a temporary database, verifies table and row counts, and removes
the ephemeral container on completion.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import secrets
import subprocess
import sys
import time

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BACKUP_DIR = REPO_ROOT / "backups" / "postgres"
DEFAULT_LOG_FILE = REPO_ROOT / "backups" / "logs" / "backup.log"


def _log_event(log_file: Path, level: str, message: str) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entry = f"{ts} [{level}] {message}\n"
    with log_file.open("a", encoding="utf-8") as fh:
        fh.write(entry)
    print(entry.strip())


def _verify_sha256(dump_path: Path) -> None:
    sha_path = dump_path.with_suffix(".dump.sha256")
    if not sha_path.exists():
        return
    expected = sha_path.read_text(encoding="utf-8").split()[0].strip()
    digest = hashlib.sha256()
    with dump_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    actual = digest.hexdigest()
    if actual != expected:
        raise RuntimeError(f"Checksum mismatch for {dump_path.name}")


def _exec_psql(container: str, db_name: str, sql: str) -> str:
    res = subprocess.run(
        ["docker", "exec", "-i", container, "psql", "-U", "postgres", "-d", db_name, "-tAc", sql],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"psql failed on {db_name}: {res.stderr.strip()}")
    return res.stdout.strip()


def test_restore(dump_path: Path, log_file: Path) -> None:
    if not dump_path.exists():
        raise FileNotFoundError(f"Backup file not found: {dump_path}")

    _verify_sha256(dump_path)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    temp_container = f"monthlybankqr_restore_test_{stamp}"
    temp_volume = f"monthlybankqr_restore_test_vol_{stamp}"
    temp_db = f"monthlybankqr_restore_test_{stamp}"
    ephemeral_pw = secrets.token_hex(16)

    try:
        vol_create = subprocess.run(
            ["docker", "volume", "create", temp_volume],
            capture_output=True,
            text=True,
            check=False,
        )
        if vol_create.returncode != 0:
            raise RuntimeError(f"Failed to create temporary volume: {vol_create.stderr.strip()}")

        start = subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--name",
                temp_container,
                "--network",
                "none",
                "-e",
                f"POSTGRES_PASSWORD={ephemeral_pw}",
                "-v",
                f"{temp_volume}:/var/lib/postgresql/data",
                "postgres:16-alpine",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if start.returncode != 0:
            raise RuntimeError(f"Failed to start temporary postgres container: {start.stderr.strip()}")

        # Wait for temporary PostgreSQL readiness
        ready = False
        for _ in range(30):
            chk = subprocess.run(
                ["docker", "exec", temp_container, "pg_isready", "-U", "postgres"],
                capture_output=True,
                check=False,
            )
            if chk.returncode == 0:
                ready = True
                break
            time.sleep(1)
        if not ready:
            raise RuntimeError("Temporary PostgreSQL container did not become ready in time.")

        _exec_psql(temp_container, "postgres", f'CREATE DATABASE "{temp_db}";')
        with dump_path.open("rb") as in_fh:
            res = subprocess.run(
                [
                    "docker",
                    "exec",
                    "-i",
                    temp_container,
                    "pg_restore",
                    "-U",
                    "postgres",
                    "-d",
                    temp_db,
                    "--no-owner",
                    "--no-privileges",
                ],
                stdin=in_fh,
                capture_output=True,
                check=False,
            )
        if res.returncode != 0:
            err = res.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"pg_restore failed (exit={res.returncode}): {err}")

        table_count = int(
            _exec_psql(
                temp_container,
                temp_db,
                "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public';",
            )
        )
        user_count = int(_exec_psql(temp_container, temp_db, "SELECT count(*) FROM users;"))
        txn_count = int(_exec_psql(temp_container, temp_db, "SELECT count(*) FROM transactions;"))
        if table_count < 12:
            raise RuntimeError(f"Expected >= 12 tables in restored DB, got {table_count}")

        _log_event(
            log_file,
            "RESTORE_TEST_SUCCESS",
            f"Verified restore of {dump_path.name} into isolated temporary DB {temp_db}: "
            f"tables={table_count}, users={user_count}, transactions={txn_count}",
        )
    finally:
        subprocess.run(["docker", "rm", "-f", temp_container], capture_output=True, check=False)
        subprocess.run(["docker", "volume", "rm", temp_volume], capture_output=True, check=False)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Test-restore a MonthlyBankQR PostgreSQL backup in an isolated temporary DB."
    )
    parser.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP_DIR)
    parser.add_argument("--file", type=Path, default=None, help="Specific .dump file to test.")
    parser.add_argument("--log-file", type=Path, default=DEFAULT_LOG_FILE)
    args = parser.parse_args()

    dump_path = args.file
    if dump_path is None:
        dumps = sorted(args.backup_dir.glob("monthlybankqr_*.dump"))
        if not dumps:
            print("No backup .dump files found.", file=sys.stderr)
            return 1
        dump_path = dumps[-1]

    try:
        test_restore(dump_path, args.log_file)
        return 0
    except Exception as exc:
        _log_event(args.log_file, "RESTORE_TEST_FAILURE", str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())

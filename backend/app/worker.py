"""Dedicated single-process monthly scheduler worker for multi-worker deployments."""

import logging
import signal
import time

from app.core.config import get_settings
from app.core.encryption import validate_encryption_ready
from app.core.logging_config import configure_logging
from app.db.session import SessionLocal, check_database_connection
from app.services.bank_sync_service import run_due_bank_syncs
from app.services.scheduler_service import run_due_scheduled_jobs

configure_logging()
logger = logging.getLogger("monthlybankqr.worker")

_running = True


def _handle_stop(signum: int, _frame: object) -> None:
    global _running
    logger.info("Received signal %s; shutting down scheduler worker.", signum)
    _running = False


def main() -> None:
    """Run the dedicated monthly scheduler loop with graceful shutdown."""
    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)

    settings = get_settings()
    settings.validate_production_security()
    validate_encryption_ready(
        required=(
            settings.APP_ENV.lower() == "production"
            or bool(settings.AA_PROVIDER.strip())
        )
    )
    poll_sec = max(10, settings.SCHEDULER_POLL_SECONDS)
    logger.info("MonthlyBankQR dedicated scheduler worker started (poll=%ss).", poll_sec)

    while _running:
        try:
            if not check_database_connection():
                logger.error("[ALERT][DATABASE] Scheduler worker cannot reach PostgreSQL.")
            else:
                with SessionLocal() as db:
                    sync_results = run_due_bank_syncs(db)
                    if sync_results:
                        logger.info("Processed %d scheduled bank sync jobs.", len(sync_results))
                    results = run_due_scheduled_jobs(db)
                    if results:
                        logger.info("Processed %d scheduled/retry jobs.", len(results))
        except Exception as exc:
            logger.error("[ALERT][SCHEDULER] Worker tick failed (%s): %s", type(exc).__name__, exc)

        for _ in range(poll_sec):
            if not _running:
                break
            time.sleep(1)


if __name__ == "__main__":
    main()

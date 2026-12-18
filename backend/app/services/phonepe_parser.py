"""Official PhonePe transaction export parser (CSV/XLSX/XLS/PDF).

NOTE: Real-format validation against genuine PhonePe production exports is pending
user-supplied sample files. Synthetic fixtures are used for unit verification.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List

from app.services.statement_parser import StatementUploadError, extract_raw_statement
from app.services.transaction_normalizer import NormalizedTransactionRow, normalize_rows

REAL_FORMAT_VERIFIED = False
_FAILED_STATUS_TOKENS = ("failed", "failure", "declined", "cancelled", "canceled", "pending")


@dataclass
class PhonePeParseResult:
    file_type: str
    total_rows: int
    valid_rows: List[NormalizedTransactionRow]
    skipped_failed_count: int
    invalid_count: int
    real_format_verified: bool = REAL_FORMAT_VERIFIED


def _is_failed_or_pending(raw_row: dict) -> bool:
    for key, val in raw_row.items():
        if "status" in str(key).lower():
            status_text = str(val or "").strip().lower()
            if any(tok in status_text for tok in _FAILED_STATUS_TOKENS):
                return True
    return False


def parse_phonepe_export(filename: str, content: bytes) -> PhonePeParseResult:
    """Validate and parse an official PhonePe exported statement."""
    raw = extract_raw_statement(filename, content)
    if raw.ocr_required:
        raise StatementUploadError(
            raw.ocr_message or "Scanned PDFs without selectable text are not supported for PhonePe exports."
        )
    if not raw.rows:
        raise StatementUploadError("PhonePe export contains no transaction rows.")

    skipped_failed = 0
    filtered_rows = []
    for row in raw.rows:
        if _is_failed_or_pending(row):
            skipped_failed += 1
            continue
        filtered_rows.append(row)

    _used_strategy, normalized = normalize_rows(
        raw.headers, filtered_rows, requested_strategy="phonepe_export"
    )
    valid = [r for r in normalized if r.is_valid]
    invalid_count = len(normalized) - len(valid)
    return PhonePeParseResult(
        file_type=raw.file_type,
        total_rows=len(raw.rows),
        valid_rows=valid,
        skipped_failed_count=skipped_failed,
        invalid_count=invalid_count,
    )

"""Statement balance continuity verification and import validation reporting."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional

from app.services.statement_strategies import STRATEGIES
from app.services.transaction_normalizer import NormalizedTransactionRow

_BALANCE_TOLERANCE = Decimal("0.05")


def _signed_delta(row: NormalizedTransactionRow) -> Optional[Decimal]:
    if row.amount is None or row.transaction_type not in ("debit", "credit"):
        return None
    amt = Decimal(row.amount)
    return amt if row.transaction_type == "credit" else -amt


def _check_sequence(rows_with_bal: List[NormalizedTransactionRow]) -> List[Dict[str, Any]]:
    mismatches: List[Dict[str, Any]] = []
    for i in range(1, len(rows_with_bal)):
        prev_bal = Decimal(rows_with_bal[i - 1].balance)  # type: ignore[arg-type]
        curr_bal = Decimal(rows_with_bal[i].balance)  # type: ignore[arg-type]
        delta = _signed_delta(rows_with_bal[i])
        if delta is None:
            continue
        expected = prev_bal + delta
        diff = curr_bal - expected
        if abs(diff) > _BALANCE_TOLERANCE:
            mismatches.append(
                {
                    "row_index": rows_with_bal[i].row_index,
                    "expected_balance": str(expected.quantize(Decimal("0.01"))),
                    "actual_balance": str(curr_bal.quantize(Decimal("0.01"))),
                    "difference": str(diff.quantize(Decimal("0.01"))),
                }
            )
    return mismatches


def build_validation_report(
    rows: List[NormalizedTransactionRow],
    used_strategy: str,
    file_type: str,
) -> Dict[str, Any]:
    """Generate a non-fabricating validation report for an uploaded statement."""
    valid_rows = [r for r in rows if r.is_valid]
    invalid_count = len(rows) - len(valid_rows)
    duplicate_count = sum(1 for r in rows if r.is_duplicate)
    missing_ref_count = sum(1 for r in valid_rows if not r.reference_id)

    rows_with_bal = [r for r in valid_rows if r.balance is not None]
    opening_balance: Optional[str] = None
    closing_balance: Optional[str] = None
    balance_available = len(rows_with_bal) > 0
    balance_mismatches: List[Dict[str, Any]] = []
    balance_checks_passed = True

    if rows_with_bal:
        fwd_mismatches = _check_sequence(rows_with_bal)
        rev_rows = list(reversed(rows_with_bal))
        rev_mismatches = _check_sequence(rev_rows)

        ordered = rows_with_bal if len(fwd_mismatches) <= len(rev_mismatches) else rev_rows
        balance_mismatches = fwd_mismatches if len(fwd_mismatches) <= len(rev_mismatches) else rev_mismatches
        balance_checks_passed = len(balance_mismatches) == 0

        first_row = ordered[0]
        first_bal = Decimal(first_row.balance)  # type: ignore[arg-type]
        first_delta = _signed_delta(first_row)
        if first_delta is not None:
            opening_balance = str((first_bal - first_delta).quantize(Decimal("0.01")))
        closing_balance = str(Decimal(ordered[-1].balance).quantize(Decimal("0.01")))  # type: ignore[arg-type]

    strategy_obj = STRATEGIES.get(used_strategy)
    real_verified = strategy_obj.real_format_verified if strategy_obj else False

    warnings: List[str] = []
    if not real_verified:
        warnings.append(
            f"Layout '{used_strategy}' is validated on synthetic fixtures; genuine official bank sample verification is pending."
        )
    if invalid_count > 0:
        warnings.append(f"{invalid_count} row(s) have missing or malformed dates/amounts/descriptions.")
    if not balance_available:
        warnings.append("Running balance column not present; opening/closing balances were not fabricated.")
    elif not balance_checks_passed:
        warnings.append(
            f"Detected {len(balance_mismatches)} balance continuity mismatch(es) across consecutive rows."
        )

    return {
        "file_type": file_type,
        "detected_bank_format": used_strategy,
        "real_format_verified": real_verified,
        "total_rows": len(rows),
        "valid_count": len(valid_rows),
        "invalid_count": invalid_count,
        "duplicate_count": duplicate_count,
        "missing_reference_count": missing_ref_count,
        "balance_available": balance_available,
        "opening_balance": opening_balance,
        "closing_balance": closing_balance,
        "balance_checks_passed": balance_checks_passed,
        "balance_mismatches_count": len(balance_mismatches),
        "balance_mismatch_rows": balance_mismatches[:10],
        "warnings": warnings,
    }

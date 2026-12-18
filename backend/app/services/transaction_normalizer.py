"""Transaction validation, normalization, merchant/nature detection."""

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

from app.services.categorizer import categorize_transaction_rule_based
from app.services.statement_strategies import (
    detect_strategy,
    map_headers,
)

DATE_FORMATS = (
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%d-%b-%Y",
    "%d-%b-%y",
    "%d %b %Y",
    "%d-%B-%Y",
    "%d %B %Y",
    "%d.%m.%Y",
    "%d.%m.%y",
    "%d/%m/%y",
    "%d-%m-%y",
    "%Y/%m/%d",
    "%m/%d/%Y",
    "%Y-%m-%d %H:%M:%S",
    "%d-%m-%Y %H:%M:%S",
    "%d/%m/%Y %H:%M:%S",
    "%b %d, %Y",
)

_UTR_RE = re.compile(
    r"(?:UTR|REF(?:\s*NO)?|TXN(?:\s*ID)?|UPI/\w+/|IMPS/)[:/\s#-]*([A-Za-z0-9]{6,32})",
    re.IGNORECASE,
)


@dataclass
class NormalizedTransactionRow:
    """Normalized preview row with validation errors and duplicate flags."""

    row_index: int
    transaction_date: Optional[str]
    description: str
    merchant_name: Optional[str]
    debit: Optional[str]
    credit: Optional[str]
    amount: Optional[str]
    transaction_type: Optional[str]
    transaction_nature: str
    balance: Optional[str]
    reference_id: Optional[str]
    category: str = "Uncategorized"
    is_valid: bool = True
    validation_errors: List[str] = field(default_factory=list)
    is_duplicate: bool = False
    duplicate_reason: Optional[str] = None
    dedup_hash: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to JSON-compatible dictionary."""
        return {
            "row_index": self.row_index,
            "transaction_date": self.transaction_date,
            "description": self.description,
            "merchant_name": self.merchant_name,
            "debit": self.debit,
            "credit": self.credit,
            "amount": self.amount,
            "transaction_type": self.transaction_type,
            "transaction_nature": self.transaction_nature,
            "balance": self.balance,
            "reference_id": self.reference_id,
            "category": self.category,
            "is_valid": self.is_valid,
            "validation_errors": self.validation_errors,
            "is_duplicate": self.is_duplicate,
            "duplicate_reason": self.duplicate_reason,
            "dedup_hash": self.dedup_hash,
        }


def parse_transaction_date(raw_value: Any) -> Optional[datetime]:
    """Parse date/datetime across common bank & UPI export formats."""
    if raw_value is None:
        return None
    if isinstance(raw_value, datetime):
        return raw_value if raw_value.tzinfo else raw_value.replace(tzinfo=timezone.utc)

    text = str(raw_value).strip()
    if not text or text.lower() in ("nan", "nat", "none", "-"):
        return None

    # Strip trailing timezone/time noise if ISO-like
    try:
        iso_dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return iso_dt if iso_dt.tzinfo else iso_dt.replace(tzinfo=timezone.utc)
    except ValueError:
        pass

    for fmt in DATE_FORMATS:
        try:
            dt = datetime.strptime(text, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def parse_decimal_amount(raw_value: Any) -> Optional[Decimal]:
    """Parse currency string into a Decimal, handling symbols and commas."""
    if raw_value is None:
        return None
    text = str(raw_value).strip()
    if not text or text.lower() in ("nan", "none", "-", "--", ""):
        return None

    is_negative = False
    if text.startswith("(") and text.endswith(")"):
        is_negative = True
        text = text[1:-1].strip()

    cleaned = re.sub(r"(?:₹|Rs\.?|INR|\s|,)", "", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"(?:CR|DR)$", "", cleaned, flags=re.IGNORECASE).strip()
    if not cleaned:
        return None

    try:
        value = Decimal(cleaned)
        if is_negative:
            value = -abs(value)
        return value.quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def detect_transaction_nature(description: str) -> str:
    """Classify refund, reversal, transfer, or standard while preserving description."""
    lower = description.lower()
    if any(kw in lower for kw in ("refund", "cashback", "reimburse")):
        return "refund"
    if any(kw in lower for kw in ("reversal", "reversed", "chargeback", "failed txn")):
        return "reversal"
    if any(kw in lower for kw in ("self transfer", "internal transfer", "neft", "rtgs", "imps", "transfer to")):
        return "transfer"
    return "standard"


def infer_merchant(description: str, explicit_merchant: Optional[str]) -> Optional[str]:
    """Use explicit merchant if present, else extract a clean label from narration."""
    if explicit_merchant and explicit_merchant.strip():
        return explicit_merchant.strip()[:150]

    text = description.strip()
    if not text:
        return None

    if "UPI/" in text.upper():
        parts = [p.strip() for p in text.split("/") if p.strip()]
        for part in parts[1:]:
            if not part.isdigit() and len(part) > 2 and part.upper() not in ("CR", "DR", "UPI"):
                return part[:150]

    for prefix in ("paid to ", "received from ", "payment to "):
        if prefix in text.lower():
            idx = text.lower().index(prefix) + len(prefix)
            candidate = text[idx:].split("-")[0].split("|")[0].strip()
            if candidate:
                return candidate[:150]

    return None


def extract_reference_id(description: str, explicit_ref: Optional[str]) -> Optional[str]:
    """Extract reference/UTR ID from explicit column or narration fallback."""
    if explicit_ref and explicit_ref.strip() and explicit_ref.strip().lower() not in ("nan", "none", "-"):
        return explicit_ref.strip()[:120]
    match = _UTR_RE.search(description)
    if match:
        return match.group(1)[:120]
    return None


def normalize_rows(
    headers: List[str],
    raw_rows: List[Dict[str, Any]],
    requested_strategy: str = "auto",
) -> tuple[str, List[NormalizedTransactionRow]]:
    """Normalize raw extracted rows using the detected or requested bank strategy."""
    strategy = detect_strategy(headers, requested_strategy)
    col_map = map_headers(headers, strategy)
    normalized: List[NormalizedTransactionRow] = []

    for idx, row in enumerate(raw_rows, start=1):
        errors: List[str] = []

        raw_date = row.get(col_map["date"]) if col_map["date"] else None
        parsed_date = parse_transaction_date(raw_date)
        if parsed_date is None:
            errors.append("Missing or invalid transaction date.")

        raw_desc = row.get(col_map["description"]) if col_map["description"] else None
        description = str(raw_desc).strip() if raw_desc is not None else ""
        if not description or description.lower() in ("nan", "none"):
            description = ""
            errors.append("Missing transaction description.")

        raw_merchant = row.get(col_map["merchant"]) if col_map["merchant"] else None
        merchant_str = str(raw_merchant).strip() if raw_merchant is not None else None
        if merchant_str and merchant_str.lower() in ("nan", "none"):
            merchant_str = None
        merchant_name = infer_merchant(description, merchant_str)

        raw_ref = row.get(col_map["reference_id"]) if col_map["reference_id"] else None
        ref_str = str(raw_ref).strip() if raw_ref is not None else None
        reference_id = extract_reference_id(description, ref_str)

        raw_balance = row.get(col_map["balance"]) if col_map["balance"] else None
        balance_dec = parse_decimal_amount(raw_balance)

        debit_dec = (
            parse_decimal_amount(row.get(col_map["debit"]))
            if col_map["debit"]
            else None
        )
        credit_dec = (
            parse_decimal_amount(row.get(col_map["credit"]))
            if col_map["credit"]
            else None
        )
        single_amt_dec = (
            parse_decimal_amount(row.get(col_map["amount"]))
            if col_map["amount"]
            else None
        )
        raw_type = row.get(col_map["type"]) if col_map["type"] else None
        type_str = str(raw_type).strip().lower() if raw_type is not None else ""

        txn_type: Optional[str] = None
        final_amount: Optional[Decimal] = None

        if debit_dec is not None and debit_dec > 0:
            txn_type = "debit"
            final_amount = debit_dec
            credit_dec = None
        elif credit_dec is not None and credit_dec > 0:
            txn_type = "credit"
            final_amount = credit_dec
            debit_dec = None
        elif single_amt_dec is not None and single_amt_dec != 0:
            if type_str in ("credit", "cr", "deposit"):
                txn_type = "credit"
                final_amount = abs(single_amt_dec)
                credit_dec = final_amount
            elif type_str in ("debit", "dr", "withdrawal"):
                txn_type = "debit"
                final_amount = abs(single_amt_dec)
                debit_dec = final_amount
            elif single_amt_dec < 0:
                txn_type = "debit"
                final_amount = abs(single_amt_dec)
                debit_dec = final_amount
            else:
                # Positive single amount without explicit type: check narration hints
                if detect_transaction_nature(description) in ("refund", "reversal"):
                    txn_type = "credit"
                    final_amount = abs(single_amt_dec)
                    credit_dec = final_amount
                else:
                    txn_type = "debit"
                    final_amount = abs(single_amt_dec)
                    debit_dec = final_amount
        else:
            errors.append("Missing or zero debit/credit amount.")

        nature = detect_transaction_nature(description)
        assigned_category = categorize_transaction_rule_based(
            description=description,
            merchant_name=merchant_name,
            transaction_type=txn_type or "debit",
            transaction_nature=nature,
        )

        normalized.append(
            NormalizedTransactionRow(
                row_index=idx,
                transaction_date=parsed_date.isoformat() if parsed_date else None,
                description=description,
                merchant_name=merchant_name,
                debit=str(debit_dec) if debit_dec is not None else None,
                credit=str(credit_dec) if credit_dec is not None else None,
                amount=str(final_amount) if final_amount is not None else None,
                transaction_type=txn_type,
                transaction_nature=nature,
                balance=str(balance_dec) if balance_dec is not None else None,
                reference_id=reference_id,
                category=assigned_category,
                is_valid=len(errors) == 0,
                validation_errors=errors,
            )
        )

    return strategy.name, normalized

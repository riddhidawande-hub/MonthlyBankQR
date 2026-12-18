"""Configurable parsing strategies for Generic Bank, PhonePe, and Google Pay exports."""

from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass(frozen=True)
class ParserStrategy:
    """Column alias mapping for a specific statement layout."""

    name: str
    date_aliases: tuple[str, ...]
    description_aliases: tuple[str, ...]
    merchant_aliases: tuple[str, ...]
    debit_aliases: tuple[str, ...]
    credit_aliases: tuple[str, ...]
    amount_aliases: tuple[str, ...]
    type_aliases: tuple[str, ...]
    balance_aliases: tuple[str, ...]
    reference_aliases: tuple[str, ...]
    real_format_verified: bool = False


GENERIC_BANK_STRATEGY = ParserStrategy(
    name="generic_bank",
    date_aliases=(
        "date",
        "txn date",
        "transaction date",
        "value date",
        "posting date",
        "trans date",
    ),
    description_aliases=(
        "description",
        "narration",
        "particulars",
        "remarks",
        "details",
        "transaction details",
        "transaction remarks",
    ),
    merchant_aliases=("merchant", "merchant name", "payee", "counterparty"),
    debit_aliases=("debit", "withdrawal", "withdrawal amt", "dr", "debit amount"),
    credit_aliases=("credit", "deposit", "deposit amt", "cr", "credit amount"),
    amount_aliases=("amount", "txn amount", "transaction amount"),
    type_aliases=("type", "dr/cr", "txn type", "transaction type"),
    balance_aliases=("balance", "closing balance", "available balance", "running balance"),
    reference_aliases=(
        "reference id",
        "ref no",
        "ref no./cheque no.",
        "chq./ref.no.",
        "utr",
        "utr no",
        "utr number",
        "transaction id",
        "txn id",
        "reference",
    ),
)

PHONEPE_EXPORT_STRATEGY = ParserStrategy(
    name="phonepe_export",
    date_aliases=("date", "transaction date"),
    description_aliases=("transaction details", "details", "description", "paid by"),
    merchant_aliases=("merchant", "payee", "paid to", "received from"),
    debit_aliases=("debit",),
    credit_aliases=("credit",),
    amount_aliases=("amount", "transaction amount"),
    type_aliases=("type", "transaction type"),
    balance_aliases=("balance",),
    reference_aliases=("transaction id", "utr no.", "utr no", "utr", "reference id"),
)

GPAY_EXPORT_STRATEGY = ParserStrategy(
    name="gpay_export",
    date_aliases=("time", "date", "transaction date"),
    description_aliases=("description", "details", "title"),
    merchant_aliases=("merchant", "recipient", "counterparty"),
    debit_aliases=("debit",),
    credit_aliases=("credit",),
    amount_aliases=("amount", "transaction amount"),
    type_aliases=("type", "status"),
    balance_aliases=("balance",),
    reference_aliases=("transaction id", "upi transaction id", "reference id"),
)

HDFC_BANK_STRATEGY = ParserStrategy(
    name="hdfc_bank",
    date_aliases=("date", "value dt"),
    description_aliases=("narration", "description"),
    merchant_aliases=("merchant", "payee"),
    debit_aliases=("withdrawal amt.", "withdrawal amt", "debit"),
    credit_aliases=("deposit amt.", "deposit amt", "credit"),
    amount_aliases=("amount",),
    type_aliases=("type",),
    balance_aliases=("closing balance", "balance"),
    reference_aliases=("chq./ref.no.", "chq/ref no", "ref no"),
)

SBI_BANK_STRATEGY = ParserStrategy(
    name="sbi_bank",
    date_aliases=("txn date", "value date", "date"),
    description_aliases=("description", "narration"),
    merchant_aliases=("merchant", "payee"),
    debit_aliases=("debit",),
    credit_aliases=("credit",),
    amount_aliases=("amount",),
    type_aliases=("type",),
    balance_aliases=("balance",),
    reference_aliases=("ref no./cheque no.", "ref no./cheque no", "ref no"),
)

ICICI_BANK_STRATEGY = ParserStrategy(
    name="icici_bank",
    date_aliases=("transaction date", "value date", "date"),
    description_aliases=("transaction remarks", "remarks", "description"),
    merchant_aliases=("merchant", "payee"),
    debit_aliases=("withdrawal amount (inr )", "withdrawal amount", "withdrawal", "debit"),
    credit_aliases=("deposit amount (inr )", "deposit amount", "deposit", "credit"),
    amount_aliases=("amount",),
    type_aliases=("type",),
    balance_aliases=("balance (inr )", "balance"),
    reference_aliases=("cheque number", "ref no", "reference"),
)

AXIS_BANK_STRATEGY = ParserStrategy(
    name="axis_bank",
    date_aliases=("tran date", "transaction date", "date"),
    description_aliases=("particulars", "description"),
    merchant_aliases=("merchant", "payee"),
    debit_aliases=("dr", "debit"),
    credit_aliases=("cr", "credit"),
    amount_aliases=("amount",),
    type_aliases=("type",),
    balance_aliases=("bal", "balance"),
    reference_aliases=("chqno", "ref no"),
)

KOTAK_BANK_STRATEGY = ParserStrategy(
    name="kotak_bank",
    date_aliases=("transaction date", "value date", "date"),
    description_aliases=("description", "narration"),
    merchant_aliases=("merchant", "payee"),
    debit_aliases=("debit", "withdrawal"),
    credit_aliases=("credit", "deposit"),
    amount_aliases=("amount",),
    type_aliases=("dr / cr", "dr/cr", "type"),
    balance_aliases=("balance",),
    reference_aliases=("chq / ref no.", "chq/ref no", "ref no"),
)

STRATEGIES: Dict[str, ParserStrategy] = {
    "generic_bank": GENERIC_BANK_STRATEGY,
    "hdfc_bank": HDFC_BANK_STRATEGY,
    "sbi_bank": SBI_BANK_STRATEGY,
    "icici_bank": ICICI_BANK_STRATEGY,
    "axis_bank": AXIS_BANK_STRATEGY,
    "kotak_bank": KOTAK_BANK_STRATEGY,
    "phonepe_export": PHONEPE_EXPORT_STRATEGY,
    "gpay_export": GPAY_EXPORT_STRATEGY,
}


def detect_strategy(headers: List[str], requested_strategy: str = "auto") -> ParserStrategy:
    """Select an explicit strategy or auto-detect Indian bank / UPI / Generic Bank layout."""
    if requested_strategy in STRATEGIES:
        return STRATEGIES[requested_strategy]

    normalized = {h.strip().lower() for h in headers if h}
    if "transaction details" in normalized and (
        "utr no." in normalized or "utr no" in normalized or "paid by" in normalized
    ):
        return PHONEPE_EXPORT_STRATEGY

    if "time" in normalized and "transaction id" in normalized and "status" in normalized:
        return GPAY_EXPORT_STRATEGY

    if "narration" in normalized and ("withdrawal amt." in normalized or "closing balance" in normalized):
        return HDFC_BANK_STRATEGY

    if "txn date" in normalized and "ref no./cheque no." in normalized:
        return SBI_BANK_STRATEGY

    if "transaction remarks" in normalized and any("withdrawal amount" in h for h in normalized):
        return ICICI_BANK_STRATEGY

    if "tran date" in normalized and "particulars" in normalized and "dr" in normalized and "cr" in normalized:
        return AXIS_BANK_STRATEGY

    if "chq / ref no." in normalized and ("dr / cr" in normalized or "dr/cr" in normalized):
        return KOTAK_BANK_STRATEGY

    return GENERIC_BANK_STRATEGY


def map_headers(
    headers: List[str], strategy: ParserStrategy
) -> Dict[str, Optional[str]]:
    """Map raw column headers to canonical field names using the chosen strategy."""
    lower_to_raw = {h.strip().lower(): h for h in headers if h and h.strip()}

    def find_match(aliases: tuple[str, ...]) -> Optional[str]:
        for alias in aliases:
            if alias in lower_to_raw:
                return lower_to_raw[alias]
        for alias in aliases:
            for col_lower, col_raw in lower_to_raw.items():
                if alias in col_lower:
                    return col_raw
        return None

    return {
        "date": find_match(strategy.date_aliases),
        "description": find_match(strategy.description_aliases),
        "merchant": find_match(strategy.merchant_aliases),
        "debit": find_match(strategy.debit_aliases),
        "credit": find_match(strategy.credit_aliases),
        "amount": find_match(strategy.amount_aliases),
        "type": find_match(strategy.type_aliases),
        "balance": find_match(strategy.balance_aliases),
        "reference_id": find_match(strategy.reference_aliases),
    }

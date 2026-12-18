"""Rule-based transaction categorization (Stage 4). ML categorization belongs in Stage 6."""

from typing import Optional

TRANSACTION_CATEGORIES: tuple[str, ...] = (
    "Shopping",
    "Food & Dining",
    "Transport",
    "Bills & Utilities",
    "Entertainment",
    "Healthcare",
    "Education",
    "Travel",
    "Rent & Housing",
    "Salary & Income",
    "Transfers",
    "Cash Withdrawal",
    "Other",
)

_CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "Cash Withdrawal",
        ("atm", "cash withdrawal", "cwd", "cash wdl", "self withdrawal"),
    ),
    (
        "Salary & Income",
        ("salary", "payroll", "stipend", "bonus", "dividend", "interest credit"),
    ),
    (
        "Transfers",
        ("self transfer", "internal transfer", "neft", "rtgs", "imps", "transfer to", "fund transfer"),
    ),
    (
        "Rent & Housing",
        ("rent", "landlord", "nobroker", "society maintenance", "housing", "lease", "pg rent"),
    ),
    (
        "Bills & Utilities",
        ("electricity", "water bill", "gas bill", "broadband", "jio", "airtel", "vi ", "recharge", "dth", "utility", "bescom", "tata power", "postpaid"),
    ),
    (
        "Food & Dining",
        ("swiggy", "zomato", "restaurant", "cafe", "coffee", "starbucks", "dominos", "mcdonald", "kfc", "bakery", "dining", "blinkit", "zepto", "instamart", "bigbasket", "grocery", "groceries"),
    ),
    (
        "Transport",
        ("uber", "ola", "rapido", "metro", "petrol", "diesel", "fuel", "hpcl", "bpcl", "iocl", "parking", "fastag", "toll", "cab"),
    ),
    (
        "Travel",
        ("irctc", "indigo", "air india", "vistara", "makemytrip", "goibibo", "cleartrip", "hotel", "flight", "train", "booking.com", "airbnb"),
    ),
    (
        "Healthcare",
        ("pharmacy", "apollo", "medplus", "1mg", "pharmeasy", "hospital", "clinic", "doctor", "diagnostic", "pathology", "dental", "medical"),
    ),
    (
        "Education",
        ("tuition", "school", "college", "university", "udemy", "coursera", "edx", "exam fee", "books", "coaching"),
    ),
    (
        "Entertainment",
        ("netflix", "spotify", "prime video", "hotstar", "bookmyshow", "pvr", "inox", "cinema", "movie", "gaming", "steam", "playstation"),
    ),
    (
        "Shopping",
        ("amazon", "flipkart", "myntra", "ajio", "nykaa", "meesho", "mall", "ikea", "decathlon", "croma", "reliance digital"),
    ),
)


def categorize_transaction_rule_based(
    description: str,
    merchant_name: Optional[str] = None,
    transaction_type: str = "debit",
    transaction_nature: str = "standard",
) -> str:
    """Assign one of the 13 standard categories using deterministic keyword rules."""
    if transaction_nature == "transfer":
        return "Transfers"

    haystack = f"{description} {merchant_name or ''}".lower()

    for category, keywords in _CATEGORY_RULES:
        if any(kw in haystack for kw in keywords):
            # Avoid classifying a debit as Salary & Income unless explicitly salary-related
            if category == "Salary & Income" and transaction_type == "debit":
                continue
            return category

    if transaction_type == "credit" and transaction_nature == "standard":
        return "Other"

    return "Other"

"""Safe synthetic benchmark for TF-IDF + Logistic Regression transaction categorization.

IMPORTANT: Results produced here are from synthetic, non-PII training/evaluation
samples and MUST NOT be presented as real-user production accuracy.
"""

from __future__ import annotations

import json
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

from app.ml.categorization_model import _build_feature_text
from app.services.categorizer import TRANSACTION_CATEGORIES

# 100% synthetic, non-PII examples covering all 13 standard categories (6 per category = 78 samples)
SYNTHETIC_TRANSACTIONS: tuple[tuple[str, str, str, str], ...] = (
    # Shopping
    ("POS PURCHASE AMAZON RETAIL", "Amazon", "debit", "Shopping"),
    ("UPI FLIPKART INTERNET PVT LTD", "Flipkart", "debit", "Shopping"),
    ("CARD PAYMENT MYNTRA FASHION", "Myntra", "debit", "Shopping"),
    ("DEBIT CROMA ELECTRONICS STORE", "Croma", "debit", "Shopping"),
    ("ONLINE ORDER IKEA HOME FURNISHING", "IKEA", "debit", "Shopping"),
    ("POS DECATHLON SPORTS INDIA", "Decathlon", "debit", "Shopping"),
    # Food & Dining
    ("UPI SWIGGY FOOD DELIVERY", "Swiggy", "debit", "Food & Dining"),
    ("UPI ZOMATO ORDER LUNCH", "Zomato", "debit", "Food & Dining"),
    ("POS STARBUCKS COFFEE OUTLET", "Starbucks", "debit", "Food & Dining"),
    ("UPI BLINKIT GROCERY EXPRESS", "Blinkit", "debit", "Food & Dining"),
    ("CARD DOMINOS PIZZA DINNER", "Dominos", "debit", "Food & Dining"),
    ("POS BIGBASKET SUPERMARKET", "BigBasket", "debit", "Food & Dining"),
    # Transport
    ("UPI UBER TRIP CAB RIDE", "Uber", "debit", "Transport"),
    ("UPI OLA CABS COMMUTE", "Ola", "debit", "Transport"),
    ("POS HPCL PETROL PUMP FUEL", "HPCL", "debit", "Transport"),
    ("FASTAG TOLL PLAZA RECHARGE", "FASTag", "debit", "Transport"),
    ("METRO RAIL SMART CARD TOPUP", "Metro", "debit", "Transport"),
    ("UPI RAPIDO BIKE TAXI", "Rapido", "debit", "Transport"),
    # Bills & Utilities
    ("BESCOM ELECTRICITY BILL PAYMENT", "BESCOM", "debit", "Bills & Utilities"),
    ("AIRTEL POSTPAID MOBILE BILL", "Airtel", "debit", "Bills & Utilities"),
    ("JIO FIBER BROADBAND RECHARGE", "Jio", "debit", "Bills & Utilities"),
    ("MUNICIPAL WATER BILL UTILITY", "Water Utility", "debit", "Bills & Utilities"),
    ("TATA POWER MONTHLY ELECTRICITY", "Tata Power", "debit", "Bills & Utilities"),
    ("DTH SATELLITE TV RECHARGE", "DTH", "debit", "Bills & Utilities"),
    # Entertainment
    ("NETFLIX MONTHLY SUBSCRIPTION", "Netflix", "debit", "Entertainment"),
    ("SPOTIFY PREMIUM MUSIC PLAN", "Spotify", "debit", "Entertainment"),
    ("BOOKMYSHOW MOVIE TICKETS", "BookMyShow", "debit", "Entertainment"),
    ("PVR CINEMAS MULTIPLEX TICKET", "PVR", "debit", "Entertainment"),
    ("PRIME VIDEO STREAMING RENEWAL", "Prime Video", "debit", "Entertainment"),
    ("STEAM DIGITAL GAMING STORE", "Steam", "debit", "Entertainment"),
    # Healthcare
    ("APOLLO PHARMACY MEDICINES", "Apollo Pharmacy", "debit", "Healthcare"),
    ("1MG ONLINE DIAGNOSTIC LAB", "1mg", "debit", "Healthcare"),
    ("CITY HOSPITAL OPD CONSULTATION", "City Hospital", "debit", "Healthcare"),
    ("MEDPLUS CHEMIST MEDICAL BILL", "MedPlus", "debit", "Healthcare"),
    ("DENTAL CLINIC CHECKUP FEE", "Dental Clinic", "debit", "Healthcare"),
    ("PATHOLOGY BLOOD TEST REPORT", "Pathology Lab", "debit", "Healthcare"),
    # Education
    ("UDEMY ONLINE COURSE ENROLLMENT", "Udemy", "debit", "Education"),
    ("COURSERA CERTIFICATION TUITION", "Coursera", "debit", "Education"),
    ("UNIVERSITY SEMESTER EXAM FEE", "University", "debit", "Education"),
    ("SCHOOL TUITION TERM PAYMENT", "School", "debit", "Education"),
    ("TECHNICAL TEXTBOOKS PURCHASE", "Bookstore", "debit", "Education"),
    ("COACHING INSTITUTE WORKSHOP FEE", "Coaching", "debit", "Education"),
    # Travel
    ("IRCTC RAILWAY TICKET BOOKING", "IRCTC", "debit", "Travel"),
    ("INDIGO AIRLINES FLIGHT TICKET", "IndiGo", "debit", "Travel"),
    ("MAKEMYTRIP HOTEL RESERVATION", "MakeMyTrip", "debit", "Travel"),
    ("AIRBNB HOLIDAY STAY BOOKING", "Airbnb", "debit", "Travel"),
    ("GOIBIBO DOMESTIC FLIGHT FARE", "Goibibo", "debit", "Travel"),
    ("AIR INDIA EXPRESS TICKET", "Air India", "debit", "Travel"),
    # Rent & Housing
    ("MONTHLY HOUSE RENT TRANSFER", "Landlord", "debit", "Rent & Housing"),
    ("APARTMENT SOCIETY MAINTENANCE", "Housing Society", "debit", "Rent & Housing"),
    ("NOBROKER LEASE RENT PAYMENT", "NoBroker", "debit", "Rent & Housing"),
    ("PG ACCOMMODATION MONTHLY RENT", "PG Hostel", "debit", "Rent & Housing"),
    ("RESIDENTIAL LEASE SECURITY RENT", "Landlord", "debit", "Rent & Housing"),
    ("HOUSING ASSOCIATION DUES", "Housing Assoc", "debit", "Rent & Housing"),
    # Salary & Income
    ("NEFT MONTHLY PAYROLL SALARY", "Employer", "credit", "Salary & Income"),
    ("COMPANY SALARY CREDIT PAYROLL", "Employer", "credit", "Salary & Income"),
    ("INTERNSHIP STIPEND CREDIT", "University", "credit", "Salary & Income"),
    ("ANNUAL PERFORMANCE BONUS CREDIT", "Employer", "credit", "Salary & Income"),
    ("EQUITY DIVIDEND PAYOUT CREDIT", "Depository", "credit", "Salary & Income"),
    ("SAVINGS INTEREST CREDIT", "Bank", "credit", "Salary & Income"),
    # Transfers
    ("IMPS SELF TRANSFER SAVINGS", "Self", "debit", "Transfers"),
    ("NEFT INTERNAL FUND TRANSFER", "Self", "debit", "Transfers"),
    ("RTGS INTERBANK FUND TRANSFER", "Transfer", "debit", "Transfers"),
    ("UPI SELF ACCOUNT TRANSFER", "Self", "credit", "Transfers"),
    ("INTERNAL TRANSFER TO RESERVE", "Self", "debit", "Transfers"),
    ("NEFT TRANSFER TO FAMILY", "Family", "debit", "Transfers"),
    # Cash Withdrawal
    ("ATM CASH WITHDRAWAL BRANCH", "ATM", "debit", "Cash Withdrawal"),
    ("CWD ATM SELF CASH DISPENSE", "ATM", "debit", "Cash Withdrawal"),
    ("DEBIT CARD CASH WDL TERMINAL", "ATM", "debit", "Cash Withdrawal"),
    ("ATM SELF WITHDRAWAL RECEIPT", "ATM", "debit", "Cash Withdrawal"),
    ("BRANCH COUNTER CASH WITHDRAWAL", "Bank Branch", "debit", "Cash Withdrawal"),
    ("ATM CWD CITY CENTER MACHINE", "ATM", "debit", "Cash Withdrawal"),
    # Other
    ("MISC BANK SERVICE CHARGE", "Bank", "debit", "Other"),
    ("GENERAL SUNDRY EXPENSE ITEM", "Misc", "debit", "Other"),
    ("CASHBACK PROMOTIONAL REWARD", "Promo", "credit", "Other"),
    ("ANNUAL LOCKER FEE DEBIT", "Bank", "debit", "Other"),
    ("ROUND OFF ADJUSTMENT ENTRY", "Misc", "debit", "Other"),
    ("STAMP DUTY MISC CHARGE", "Misc", "debit", "Other"),
)


def run_synthetic_benchmark(test_size: float = 0.33, random_state: int = 42) -> dict[str, Any]:
    """Train and evaluate TF-IDF + LogisticRegression on the synthetic dataset."""
    texts = [_build_feature_text(desc, merch, ttype) for desc, merch, ttype, _ in SYNTHETIC_TRANSACTIONS]
    labels = [cat for _, _, _, cat in SYNTHETIC_TRANSACTIONS]

    X_train, X_test, y_train, y_test = train_test_split(
        texts,
        labels,
        test_size=test_size,
        random_state=random_state,
        stratify=labels,
    )

    overlap = set(X_train) & set(X_test)
    pipeline = Pipeline(
        [
            ("tfidf", TfidfVectorizer(ngram_range=(1, 2), min_df=1, max_features=3000)),
            ("clf", LogisticRegression(max_iter=1000, class_weight="balanced", random_state=random_state)),
        ]
    )
    # Fit strictly on X_train before evaluating on X_test to avoid data leakage
    pipeline.fit(X_train, y_train)
    y_pred = pipeline.predict(X_test)

    eval_labels = list(TRANSACTION_CATEGORIES)
    cm = confusion_matrix(y_test, y_pred, labels=eval_labels).tolist()

    return {
        "is_synthetic_benchmark": True,
        "disclaimer": (
            "Synthetic benchmark metrics only. Do not interpret as real-user production accuracy."
        ),
        "total_samples": len(texts),
        "train_size": len(X_train),
        "test_size": len(X_test),
        "distinct_categories": len(set(labels)),
        "data_leakage_overlap_count": len(overlap),
        "accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
        "precision_weighted": round(
            float(precision_score(y_test, y_pred, average="weighted", zero_division=0)), 4
        ),
        "recall_weighted": round(
            float(recall_score(y_test, y_pred, average="weighted", zero_division=0)), 4
        ),
        "f1_weighted": round(
            float(f1_score(y_test, y_pred, average="weighted", zero_division=0)), 4
        ),
        "confusion_matrix": {"labels": eval_labels, "matrix": cm},
        "classification_report": classification_report(
            y_test, y_pred, labels=eval_labels, zero_division=0, output_dict=True
        ),
    }


if __name__ == "__main__":
    print(json.dumps(run_synthetic_benchmark(), indent=2))

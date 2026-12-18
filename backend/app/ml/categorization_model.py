"""TF-IDF + Logistic Regression transaction categorization with versioning and rule-based fallback."""

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import uuid

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.transaction import Transaction
from app.services.categorizer import (
    TRANSACTION_CATEGORIES,
    categorize_transaction_rule_based,
)

MIN_TRAINING_SAMPLES = 15
MIN_DISTINCT_CLASSES = 2
ML_CONFIDENCE_THRESHOLD = 0.45


def _user_model_dir(user_id: uuid.UUID) -> Path:
    settings = get_settings()
    path = Path(settings.MODEL_DIR) / str(user_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _metadata_path(user_id: uuid.UUID) -> Path:
    return _user_model_dir(user_id) / "metadata.json"


def _build_feature_text(
    description: str, merchant_name: Optional[str], transaction_type: str
) -> str:
    merchant = (merchant_name or "").strip()
    return f"{description.strip()} {merchant} type_{transaction_type}".strip()


def get_model_status(user_id: uuid.UUID) -> Dict[str, Any]:
    """Return current ML categorizer status, version, and evaluation metrics."""
    meta_file = _metadata_path(user_id)
    if not meta_file.exists():
        return {
            "status": "Not Trained",
            "version": 0,
            "trained_at": None,
            "sample_count": 0,
            "classes": [],
            "metrics": None,
            "message": "No model trained yet. Using rule-based categorization.",
        }
    return json.loads(meta_file.read_text(encoding="utf-8"))


def _save_metadata(user_id: uuid.UUID, payload: Dict[str, Any]) -> None:
    _metadata_path(user_id).write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )


def train_user_categorizer(db: Session, user_id: uuid.UUID) -> Dict[str, Any]:
    """Train, evaluate, and version-save TF-IDF + LogisticRegression for one user."""
    existing_meta = get_model_status(user_id)
    current_version = int(existing_meta.get("version", 0))

    rows = list(
        db.scalars(
            select(Transaction).where(
                Transaction.user_id == user_id,
                Transaction.is_deleted.is_(False),
                Transaction.category.in_(TRANSACTION_CATEGORIES),
            )
        ).all()
    )

    # Use manually locked transactions or transactions with non-Other labels
    labeled = [
        r for r in rows if r.is_category_locked or r.category != "Other"
    ]
    distinct_classes = sorted({r.category for r in labeled})

    if len(labeled) < MIN_TRAINING_SAMPLES or len(distinct_classes) < MIN_DISTINCT_CLASSES:
        status_payload = {
            "status": "Insufficient Data",
            "version": current_version,
            "trained_at": existing_meta.get("trained_at"),
            "sample_count": len(labeled),
            "classes": distinct_classes,
            "metrics": None,
            "message": (
                f"Need at least {MIN_TRAINING_SAMPLES} labeled transactions across "
                f"{MIN_DISTINCT_CLASSES}+ categories (found {len(labeled)} across "
                f"{len(distinct_classes)} categories)."
            ),
        }
        _save_metadata(user_id, status_payload)
        return status_payload

    _save_metadata(
        user_id,
        {
            **existing_meta,
            "status": "Training",
            "sample_count": len(labeled),
            "message": "Training TF-IDF + Logistic Regression model...",
        },
    )

    texts = [
        _build_feature_text(r.description, r.merchant_name, r.transaction_type)
        for r in labeled
    ]
    labels = [r.category for r in labeled]

    try:
        class_counts = {c: labels.count(c) for c in distinct_classes}
        can_stratify = min(class_counts.values()) >= 2 and len(labeled) * 0.2 >= len(
            distinct_classes
        )
        X_train, X_test, y_train, y_test = train_test_split(
            texts,
            labels,
            test_size=0.2,
            random_state=42,
            stratify=labels if can_stratify else None,
        )

        pipeline = Pipeline(
            [
                ("tfidf", TfidfVectorizer(ngram_range=(1, 2), min_df=1, max_features=3000)),
                (
                    "clf",
                    LogisticRegression(
                        max_iter=1000,
                        class_weight="balanced",
                        random_state=42,
                    ),
                ),
            ]
        )
        pipeline.fit(X_train, y_train)
        y_pred = pipeline.predict(X_test)

        eval_labels = sorted(set(y_test) | set(y_pred))
        cm = confusion_matrix(y_test, y_pred, labels=eval_labels).tolist()
        metrics = {
            "accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
            "precision_weighted": round(
                float(precision_score(y_test, y_pred, average="weighted", zero_division=0)),
                4,
            ),
            "recall_weighted": round(
                float(recall_score(y_test, y_pred, average="weighted", zero_division=0)),
                4,
            ),
            "f1_weighted": round(
                float(f1_score(y_test, y_pred, average="weighted", zero_division=0)),
                4,
            ),
            "test_size": len(y_test),
            "train_size": len(y_train),
            "confusion_matrix": {"labels": eval_labels, "matrix": cm},
        }

        # Refit final versioned model on all labeled samples after held-out evaluation
        pipeline.fit(texts, labels)
        new_version = current_version + 1
        model_file = _user_model_dir(user_id) / f"categorizer_v{new_version}.joblib"
        joblib.dump(pipeline, model_file)

        trained_payload = {
            "status": "Trained",
            "version": new_version,
            "model_filename": model_file.name,
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "sample_count": len(labeled),
            "classes": distinct_classes,
            "metrics": metrics,
            "message": f"Model v{new_version} trained and evaluated on {len(labeled)} transactions.",
        }
        _save_metadata(user_id, trained_payload)
        return trained_payload
    except Exception as exc:
        failed_payload = {
            "status": "Evaluation Failed",
            "version": current_version,
            "trained_at": existing_meta.get("trained_at"),
            "sample_count": len(labeled),
            "classes": distinct_classes,
            "metrics": None,
            "message": f"Model training/evaluation failed: {exc}",
        }
        _save_metadata(user_id, failed_payload)
        return failed_payload


def predict_category_detailed(
    user_id: uuid.UUID,
    description: str,
    merchant_name: Optional[str] = None,
    transaction_type: str = "debit",
    transaction_nature: str = "standard",
) -> Dict[str, Any]:
    """Predict category with actual model confidence, top alternatives, and fallback flag."""
    meta = get_model_status(user_id)
    if meta.get("status") == "Trained" and meta.get("model_filename"):
        model_path = _user_model_dir(user_id) / str(meta["model_filename"])
        if model_path.exists():
            pipeline: Pipeline = joblib.load(model_path)
            text = _build_feature_text(description, merchant_name, transaction_type)
            probs = pipeline.predict_proba([text])[0]
            ranked_idx = probs.argsort()[::-1]
            alternatives = [
                {
                    "category": str(pipeline.classes_[int(i)]),
                    "confidence": round(float(probs[int(i)]), 4),
                }
                for i in ranked_idx[:4]
            ]
            best_idx = int(ranked_idx[0])
            confidence = round(float(probs[best_idx]), 4)
            predicted = str(pipeline.classes_[best_idx])
            if confidence >= ML_CONFIDENCE_THRESHOLD:
                return {
                    "predicted_category": predicted,
                    "confidence": confidence,
                    "model_confidence": confidence,
                    "source": "ml_tfidf_logreg",
                    "fallback_used": False,
                    "alternatives": alternatives[1:],
                    "model_version": int(meta.get("version", 0)),
                }

            fallback = categorize_transaction_rule_based(
                description=description,
                merchant_name=merchant_name,
                transaction_type=transaction_type,
                transaction_nature=transaction_nature,
            )
            return {
                "predicted_category": fallback,
                "confidence": confidence,
                "model_confidence": confidence,
                "source": "rule_based_fallback",
                "fallback_used": True,
                "alternatives": alternatives,
                "model_version": int(meta.get("version", 0)),
            }

    fallback = categorize_transaction_rule_based(
        description=description,
        merchant_name=merchant_name,
        transaction_type=transaction_type,
        transaction_nature=transaction_nature,
    )
    return {
        "predicted_category": fallback,
        "confidence": None,
        "model_confidence": None,
        "source": "rule_based_fallback",
        "fallback_used": True,
        "alternatives": [],
        "model_version": int(meta.get("version", 0)),
    }


def predict_category(
    user_id: uuid.UUID,
    description: str,
    merchant_name: Optional[str] = None,
    transaction_type: str = "debit",
    transaction_nature: str = "standard",
) -> Tuple[str, float, str]:
    """Predict category using user's trained ML model with rule-based fallback."""
    detail = predict_category_detailed(
        user_id=user_id,
        description=description,
        merchant_name=merchant_name,
        transaction_type=transaction_type,
        transaction_nature=transaction_nature,
    )
    if not detail["fallback_used"] and detail["model_confidence"] is not None:
        return detail["predicted_category"], float(detail["model_confidence"]), "ml_tfidf_logreg"
    return detail["predicted_category"], 0.5, "rule_based_fallback"


def apply_predictions_to_user_transactions(
    db: Session, user_id: uuid.UUID
) -> Dict[str, int]:
    """Predict categories for user's active transactions while preserving locked categories."""
    txns = list(
        db.scalars(
            select(Transaction).where(
                Transaction.user_id == user_id,
                Transaction.is_deleted.is_(False),
            )
        ).all()
    )
    updated_count = 0
    preserved_locked_count = 0

    for txn in txns:
        predicted, confidence, _ = predict_category(
            user_id=user_id,
            description=txn.description,
            merchant_name=txn.merchant_name,
            transaction_type=txn.transaction_type,
            transaction_nature=txn.transaction_nature,
        )
        txn.predicted_category = predicted
        txn.category_confidence = confidence

        if txn.is_category_locked:
            preserved_locked_count += 1
        else:
            txn.category = predicted
            updated_count += 1

    db.commit()
    return {
        "total_evaluated": len(txns),
        "updated_categories": updated_count,
        "preserved_locked": preserved_locked_count,
    }

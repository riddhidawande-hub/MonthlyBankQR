"""Stage 15E end-to-end integration and security QA test across Stages 1-15D on development PostgreSQL."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.user import User
from app.main import app


def _upload_confirm(
    client: TestClient,
    headers: dict[str, str],
    filename: str,
    csv_bytes: bytes,
    strategy: str,
    include_duplicates: bool = False,
) -> None:
    up = client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={"file": (filename, csv_bytes, "text/csv")},
        data={"parser_strategy": strategy},
    )
    assert up.status_code == 201, up.text
    stmt_id = up.json()["statement_id"]
    rows = up.json()["preview_rows"]
    conf_rows = [
        {
            "row_index": r["row_index"],
            "transaction_date": r["transaction_date"],
            "description": r["description"],
            "merchant_name": r["merchant_name"],
            "debit": r["debit"],
            "credit": r["credit"],
            "amount": r["amount"],
            "transaction_type": r["transaction_type"],
            "transaction_nature": r["transaction_nature"],
            "balance": r["balance"],
            "reference_id": r["reference_id"],
            "category": r["category"],
            "is_duplicate": r["is_duplicate"],
            "include": True if include_duplicates else (not r["is_duplicate"]),
        }
        for r in rows
    ]
    conf = client.post(
        f"/api/v1/statements/{stmt_id}/confirm",
        headers=headers,
        json={"rows": conf_rows},
    )
    assert conf.status_code == 200, conf.text


def test_stage15e_full_e2e_workflow_and_isolation_postgresql() -> None:
    run_tag = uuid.uuid4().hex[:8]
    email_a = f"stage15e_a_{run_tag}@example.com"
    email_b = f"stage15e_b_{run_tag}@example.com"

    try:
        with TestClient(app) as client:
            # 1. Register & login synthetic users A and B
            reg_a = client.post(
                "/api/v1/auth/register",
                json={"email": email_a, "full_name": "Stage15E A", "password": "StrongPassword123!"},
            )
            assert reg_a.status_code == 201
            h_a = {"Authorization": f"Bearer {reg_a.json()['access_token']}"}

            reg_b = client.post(
                "/api/v1/auth/register",
                json={"email": email_b, "full_name": "Stage15E B", "password": "StrongPassword123!"},
            )
            assert reg_b.status_code == 201
            h_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

            # 2. Upload Bank + PhonePe + Google Pay exports (2026-05)
            bank_csv = (
                "Date,Description,Debit,Credit,Reference ID\n"
                "2026-05-02,UPI/SWIGGY/510011223344,400.00,,510011223344\n"
                "2026-05-03,POS/ZOMATO/DINNER,300.00,,\n"
                "2026-05-04,NEFT SALARY,,25000.00,SAL202605\n"
            ).encode("utf-8")
            _upload_confirm(client, h_a, "bank_may.csv", bank_csv, "generic_bank")

            phonepe_csv = (
                "Date,Transaction Details,Type,Amount,UTR No.\n"
                "2026-05-02,Paid to Swiggy,DEBIT,400.00,510011223344\n"
                "2026-05-04,Paid to Zomato,DEBIT,300.00,\n"
            ).encode("utf-8")
            _upload_confirm(client, h_a, "pp_may.csv", phonepe_csv, "phonepe_export", include_duplicates=True)

            gpay_csv = (
                "Time,Description,Type,Amount,Transaction ID\n"
                "2026-05-06,Uber Airport Ride,DEBIT,650.00,GPY5566778899\n"
            ).encode("utf-8")
            _upload_confirm(client, h_a, "gp_may.csv", gpay_csv, "gpay_export")

            # 3. Reconcile transactions (Swiggy auto-linked; Zomato pending review)
            recon = client.post("/api/v1/reconciliation/run", headers=h_a)
            assert recon.status_code == 200
            assert recon.json()["auto_linked_count"] == 1
            assert recon.json()["pending_review_count"] == 1

            pending = client.get("/api/v1/reconciliation/pending", headers=h_a).json()
            assert len(pending) == 1
            assert client.post(
                f"/api/v1/reconciliation/{pending[0]['id']}/resolve",
                headers=h_a,
                json={"action": "confirm_duplicate"},
            ).status_code == 200

            # 4. Verify no double-counting in Overview, Budgets, Forecasts, Anomalies, and PDF Report
            # Net expenses: Swiggy 400 + Zomato 300 + Uber 650 = 1350.0
            ov = client.get("/api/v1/analytics/overview?month=2026-05", headers=h_a).json()
            assert ov["summary"]["total_expenses"] == 1350.0

            b_create = client.post(
                "/api/v1/budgets",
                headers=h_a,
                json={"category": "Food & Dining", "month_year": "2026-05", "monthly_limit": 1000.0},
            )
            assert b_create.status_code == 201
            budgets = client.get("/api/v1/budgets?month=2026-05", headers=h_a).json()
            assert budgets["budgets"][0]["actual_spent"] == 700.0

            assert client.get("/api/v1/forecasts/spending?month=2026-05", headers=h_a).status_code == 200
            assert client.post("/api/v1/insights/anomalies/detect?month=2026-05", headers=h_a).status_code == 200

            rep = client.post(
                "/api/v1/reports/generate",
                headers=h_a,
                json={"month": "2026-05"},
            )
            assert rep.status_code == 201
            rep_id = rep.json()["id"]
            assert float(rep.json()["total_expense"]) == 1350.0

            # 5. Verify QR duplicate prevention (409), regenerate & verify QR, and enforce cross-user isolation (403)
            dup_qr = client.post("/api/v1/qr/generate", headers=h_a, json={"report_id": rep_id})
            assert dup_qr.status_code == 409
            qr_list = client.get("/api/v1/qr", headers=h_a).json()
            assert len(qr_list) >= 1
            qr_id = qr_list[0]["id"]
            regen = client.post(f"/api/v1/qr/{qr_id}/regenerate", headers=h_a)
            assert regen.status_code == 200
            token = regen.json()["verification_url"].split("/verify/")[-1]
            ver = client.get(f"/api/v1/qr/verify/{token}")
            assert ver.status_code == 200
            assert ver.json()["status"] == "valid"
            assert ver.json()["integrity_passed"] is True

            assert client.get(f"/api/v1/reports/{rep_id}/download", headers=h_b).status_code == 403
            assert client.get("/api/v1/qr/verify/nonexistent-invalid-token").json()["status"] == "invalid"

            # 6. Bank connection unconfigured behavior + scheduler + AI Lab
            bc = client.get("/api/v1/bank-connections", headers=h_a)
            assert bc.status_code == 200
            assert bc.json()["provider_configured"] is False
            assert client.post(
                "/api/v1/bank-connections/consent",
                headers=h_a,
                json={"institution_name": "HDFC Bank"},
            ).status_code == 503

            sched = client.get("/api/v1/scheduler/config", headers=h_a)
            assert sched.status_code == 200
            assert sched.json()["timezone"] == "Asia/Kolkata"

            lab = client.get("/api/v1/ai-lab/overview", headers=h_a)
            assert lab.status_code == 200
            assert len(lab.json()["models"]) == 4
    finally:
        # Clean up only ephemeral synthetic QA users
        with SessionLocal() as db:
            for em in (email_a, email_b):
                u = db.scalar(select(User).where(User.email == em))
                if u is not None:
                    db.delete(u)
            db.commit()

"""Professional Monthly Financial PDF generation using ReportLab."""

from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    Image as RLImage,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.ml.spending_forecaster import compute_spending_forecast
from app.models.report import Report
from app.models.user import User
from app.services.analytics import compute_overview_analytics
from app.services.budget_service import get_budgets_with_utilization
from app.services.insights_service import generate_personalized_observations
from app.services.qr_service import (
    build_verification_url,
    compute_file_sha256,
    create_qr_for_finalized_report,
    generate_token_pair,
    render_qr_png,
)

NAVY_PRIMARY = colors.HexColor("#0a192f")
NAVY_SECONDARY = colors.HexColor("#1b365d")
NAVY_ACCENT = colors.HexColor("#254b80")
SLATE_LIGHT = colors.HexColor("#f1f5f9")
SLATE_BORDER = colors.HexColor("#cbd5e1")
IST_TZ = ZoneInfo("Asia/Kolkata")


def _fmt_inr(value: Optional[float]) -> str:
    if value is None:
        return "Unavailable"
    return f"INR {value:,.2f}"


def _safe_para(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(text)), style)


class NumberedCanvas(canvas.Canvas):
    """Canvas that adds 'Page X of Y' and IST footer metadata to every page."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: List[Dict[str, Any]] = []

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(total_pages)
            super().showPage()
        super().save()

    def _draw_footer(self, page_count: int) -> None:
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#64748b"))
        self.drawString(
            18 * mm,
            12 * mm,
            "MonthlyBankQR · Confidential Personal Finance Report",
        )
        self.drawRightString(
            A4[0] - 18 * mm,
            12 * mm,
            f"Page {self._pageNumber} of {page_count}",
        )
        self.restoreState()


def _build_income_expense_bar_chart(series: List[Dict[str, Any]]) -> Drawing:
    drawing = Drawing(460, 165)
    chart = VerticalBarChart()
    chart.x = 45
    chart.y = 30
    chart.width = 395
    chart.height = 115

    incomes = [float(p["income"]) for p in series]
    expenses = [float(p["expense"]) for p in series]
    max_val = max(incomes + expenses + [100.0])

    chart.data = [incomes, expenses]
    chart.categoryAxis.categoryNames = [str(p["month"]) for p in series]
    chart.categoryAxis.labels.fontSize = 7
    chart.valueAxis.valueMin = 0
    chart.valueAxis.valueMax = max_val * 1.15
    chart.valueAxis.labels.fontSize = 7
    chart.bars[0].fillColor = NAVY_PRIMARY
    chart.bars[1].fillColor = NAVY_ACCENT
    drawing.add(chart)
    return drawing


def _build_spending_trend_chart(series: List[Dict[str, Any]]) -> Drawing:
    drawing = Drawing(460, 155)
    plot = LinePlot()
    plot.x = 45
    plot.y = 30
    plot.width = 395
    plot.height = 105

    pts = [(float(i), float(p["expense"])) for i, p in enumerate(series)]
    max_val = max([p[1] for p in pts] + [100.0])
    plot.data = [pts]
    plot.xValueAxis.valueMin = 0
    plot.xValueAxis.valueMax = max(1.0, float(len(pts) - 1))
    plot.xValueAxis.valueSteps = list(range(len(pts)))
    plot.xValueAxis.labelTextFormat = lambda idx: (
        series[int(idx)]["month"] if 0 <= int(idx) < len(series) else ""
    )
    plot.xValueAxis.labels.fontSize = 7
    plot.yValueAxis.valueMin = 0
    plot.yValueAxis.valueMax = max_val * 1.15
    plot.yValueAxis.labels.fontSize = 7
    plot.lines[0].strokeColor = NAVY_SECONDARY
    plot.lines[0].strokeWidth = 2
    drawing.add(plot)
    return drawing


def _styled_table(
    data: List[List[Any]],
    col_widths: List[float],
    repeat_rows: int = 1,
) -> Table:
    tbl = Table(data, colWidths=col_widths, repeatRows=repeat_rows)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY_PRIMARY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 7),
                ("TOPPADDING", (0, 0), (-1, 0), 7),
                ("BACKGROUND", (0, 1), (-1, -1), colors.white),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SLATE_LIGHT]),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 1), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.4, SLATE_BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 1), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 1), (-1, -1), 5),
            ]
        )
    )
    return tbl


def generate_monthly_pdf_report(
    db: Session,
    user: User,
    report_month: str,
) -> Report:
    """Compute authoritative metrics and generate a versioned PDF report in REPORT_DIR."""
    settings = get_settings()
    report_root = Path(settings.REPORT_DIR).resolve()
    user_dir = report_root / str(user.id)
    user_dir.mkdir(parents=True, exist_ok=True)

    max_version = db.scalar(
        select(func.max(Report.version)).where(
            Report.user_id == user.id,
            Report.report_month == report_month,
        )
    )
    next_version = (max_version or 0) + 1

    analytics = compute_overview_analytics(db, user.id, month_str=report_month)
    budgets = get_budgets_with_utilization(db, user.id, month_str=report_month)
    observations = generate_personalized_observations(
        db, user.id, month_str=report_month
    )
    forecast = compute_spending_forecast(
        db, user.id, month_str=report_month, persist_metadata=False
    )

    s = analytics["summary"]
    cmp = analytics["comparison"]
    now_ist = datetime.now(IST_TZ)

    report = Report(
        user_id=user.id,
        report_month=report_month,
        version=next_version,
        title=f"Monthly Financial Report — {report_month} (v{next_version})",
        total_income=Decimal(str(s["total_income"])),
        total_expense=Decimal(str(s["total_expenses"])),
        net_savings=Decimal(str(s["net_savings"])),
        savings_percentage=s["savings_percentage"],
        transaction_count=s["transaction_count"],
        is_incomplete_month=analytics["is_incomplete_month"],
        status="generating",
    )
    db.add(report)
    db.commit()
    db.refresh(report)

    filename = f"report_{report_month}_v{next_version}_{uuid.uuid4().hex[:8]}.pdf"
    pdf_path = user_dir / filename

    try:
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "NavyTitle",
            parent=styles["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=17,
            textColor=NAVY_PRIMARY,
            spaceAfter=4,
        )
        h2_style = ParagraphStyle(
            "NavyH2",
            parent=styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=11.5,
            textColor=NAVY_SECONDARY,
            spaceBefore=12,
            spaceAfter=6,
        )
        body_style = ParagraphStyle(
            "BodyTextClean",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=12,
            textColor=colors.HexColor("#1e293b"),
        )
        cell_style = ParagraphStyle(
            "CellText",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8,
            leading=10,
            textColor=colors.HexColor("#1e293b"),
        )

        elements: List[Any] = []
        elements.append(_safe_para(f"MonthlyBankQR — Financial Report ({report_month})", title_style))
        meta_line = (
            f"Account Holder: {user.full_name} | Version: v{next_version} | "
            f"Generated: {now_ist.strftime('%Y-%m-%d %H:%M:%S %Z')} (Asia/Kolkata)"
        )
        elements.append(_safe_para(meta_line, body_style))

        if analytics["is_incomplete_month"]:
            elements.append(Spacer(1, 4))
            elements.append(
                _safe_para(
                    f"Note: {report_month} is an incomplete current month "
                    f"({analytics['elapsed_days']} days elapsed). Figures reflect active records to date.",
                    body_style,
                )
            )
        elements.append(Spacer(1, 8))

        # 1. Executive Summary
        elements.append(_safe_para("1. Executive Financial Summary (Actuals)", h2_style))
        savings_pct_str = (
            f"{s['savings_percentage']:.2f}%"
            if s["savings_percentage"] is not None
            else "Unavailable (Zero Income)"
        )
        summary_rows = [
            ["Metric", "Value"],
            ["Report Period", report_month],
            ["Total Income (excl. transfers & refunds)", _fmt_inr(s["total_income"])],
            ["Total Expenses (net of refunds)", _fmt_inr(s["total_expenses"])],
            ["Net Savings", _fmt_inr(s["net_savings"])],
            ["Savings Percentage", savings_pct_str],
            ["Active Transaction Count", str(s["transaction_count"])],
            ["Closing Balance", _fmt_inr(s["closing_balance"])],
            ["Refunds / Reversals Offset", _fmt_inr(s["refunds_total"])],
            ["Own-Account Transfers (Excluded)", _fmt_inr(s["transfers_total"])],
        ]
        elements.append(_styled_table(summary_rows, [240, 230]))

        # 2. Month-on-Month Comparison
        elements.append(_safe_para(f"2. Month-on-Month Comparison vs {analytics['previous_month']}", h2_style))
        mom_rows = [
            ["Metric", analytics["previous_month"], report_month, "Change %"],
            [
                "Income",
                _fmt_inr(cmp["previous_income"]),
                _fmt_inr(s["total_income"]),
                f"{cmp['income_change_pct']:+.1f}%" if cmp["income_change_pct"] is not None else "Unavailable",
            ],
            [
                "Expenses",
                _fmt_inr(cmp["previous_expenses"]),
                _fmt_inr(s["total_expenses"]),
                f"{cmp['expense_change_pct']:+.1f}%" if cmp["expense_change_pct"] is not None else "Unavailable",
            ],
            [
                "Net Savings",
                _fmt_inr(cmp["previous_savings"]),
                _fmt_inr(s["net_savings"]),
                f"{cmp['savings_change_pct']:+.1f}%" if cmp["savings_change_pct"] is not None else "Unavailable",
            ],
        ]
        elements.append(_styled_table(mom_rows, [120, 125, 125, 100]))

        # 3. Category-Wise Breakdown
        elements.append(_safe_para("3. Category-Wise Expense Breakdown", h2_style))
        if analytics["category_breakdown"]:
            cat_rows: List[List[Any]] = [["Category", "Expenditure"]]
            for item in analytics["category_breakdown"]:
                cat_rows.append([_safe_para(item["category"], cell_style), _fmt_inr(item["total"])])
            elements.append(_styled_table(cat_rows, [280, 190]))
        else:
            elements.append(_safe_para("No category expenditure recorded for this period.", body_style))

        # 4. Merchant-Wise Breakdown
        elements.append(_safe_para("4. Merchant-Wise Spending Breakdown", h2_style))
        if analytics["merchant_breakdown"]:
            merch_rows: List[List[Any]] = [["Merchant / Counterparty", "Expenditure"]]
            for item in analytics["merchant_breakdown"]:
                merch_rows.append([_safe_para(item["merchant"], cell_style), _fmt_inr(item["total"])])
            elements.append(_styled_table(merch_rows, [280, 190]))
        else:
            elements.append(_safe_para("No merchant expenditure recorded for this period.", body_style))

        # 5. Charts
        elements.append(_safe_para("5. Monthly Income vs Expense & Spending Trend (6 Months)", h2_style))
        elements.append(_build_income_expense_bar_chart(analytics["six_month_series"]))
        elements.append(Spacer(1, 6))
        elements.append(_build_spending_trend_chart(analytics["six_month_series"]))

        # 6. Budget Utilization & Alerts
        elements.append(_safe_para("6. Budget Utilization & Alerts", h2_style))
        if budgets["budgets"]:
            b_rows: List[List[Any]] = [["Category", "Limit", "Spent", "Utilization", "Status"]]
            for b in budgets["budgets"]:
                b_rows.append(
                    [
                        _safe_para(b["category"], cell_style),
                        _fmt_inr(b["monthly_limit"]),
                        _fmt_inr(b["actual_spent"]),
                        f"{b['utilization_pct']:.1f}%",
                        b["status"].upper(),
                    ]
                )
            elements.append(_styled_table(b_rows, [130, 95, 95, 75, 75]))
        else:
            elements.append(_safe_para("No monthly budgets configured for this period.", body_style))

        # 7. Factual AI Observations
        elements.append(_safe_para("7. Factual Financial Observations", h2_style))
        for obs in observations["observations"]:
            elements.append(_safe_para(f"• {obs['title']}: {obs['detail']}", body_style))
            elements.append(Spacer(1, 3))

        # 8. Separate Forecast Section
        elements.append(
            _safe_para("8. Spending Forecasts (Projected Estimates — Not Actuals)", h2_style)
        )
        if forecast["status"] == "Ready":
            fc_rows = [
                ["Forecast Metric", "Projected Value"],
                ["Forecasting Method", str(forecast["method_used"])],
                ["Projected Month-End Expenditure", _fmt_inr(forecast["predicted_month_end_expenses"])],
                ["Projected Next-Month Expenditure", _fmt_inr(forecast["predicted_next_month_expenses"])],
                ["Projected Net Savings", _fmt_inr(forecast["predicted_savings"])],
            ]
            elements.append(_styled_table(fc_rows, [240, 230]))
        else:
            elements.append(_safe_para(forecast["message"], body_style))

        # 9. Document Verification QR (embedded BEFORE computing final PDF SHA-256)
        raw_token, token_hash = generate_token_pair()
        verify_url, is_dev_only = build_verification_url(raw_token)
        qr_dir = Path(settings.QR_DIR).resolve() / str(user.id)
        qr_path = qr_dir / f"qr_{report_month}_v{next_version}_{uuid.uuid4().hex[:8]}.png"
        render_qr_png(verify_url, qr_path)

        elements.append(Spacer(1, 10))
        elements.append(_safe_para("9. Document Authenticity & Integrity Verification", h2_style))
        qr_img = RLImage(str(qr_path), width=28 * mm, height=28 * mm)
        instr = (
            f"Scan this QR code to verify that Monthly Report {report_month} (v{next_version}) "
            "is authentic and has not been modified since generation."
        )
        if is_dev_only:
            instr += " [Development-Only Verification URL]"
        qr_table = Table(
            [[qr_img, _safe_para(instr, body_style)]],
            colWidths=[34 * mm, 136 * mm],
        )
        qr_table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("BOX", (0, 0), (-1, -1), 0.5, SLATE_BORDER),
                    ("BACKGROUND", (0, 0), (-1, -1), SLATE_LIGHT),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        elements.append(qr_table)

        doc = SimpleDocTemplate(
            str(pdf_path),
            pagesize=A4,
            leftMargin=18 * mm,
            rightMargin=18 * mm,
            topMargin=18 * mm,
            bottomMargin=20 * mm,
            title=report.title,
        )
        doc.build(elements, canvasmaker=NumberedCanvas)

        report.file_path = str(pdf_path)
        report.pdf_sha256 = compute_file_sha256(pdf_path)
        report.status = "generated"
        report.generated_at = datetime.now(IST_TZ)
        report.summary_text = (
            f"Income {_fmt_inr(s['total_income'])}, Expenses {_fmt_inr(s['total_expenses'])}, "
            f"Net Savings {_fmt_inr(s['net_savings'])}."
        )
        db.commit()
        db.refresh(report)

        create_qr_for_finalized_report(
            db=db,
            user_id=user.id,
            report=report,
            token_hash=token_hash,
            qr_image_path=qr_path,
            is_dev_only=is_dev_only,
        )
        return report
    except Exception as exc:
        report.status = "failed"
        report.error_message = str(exc)
        db.commit()
        db.refresh(report)
        raise

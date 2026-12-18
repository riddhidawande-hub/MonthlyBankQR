"""Secure statement file validation and CSV/Excel/PDF extraction."""

import io
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid

import pandas as pd
import pdfplumber

ALLOWED_EXTENSIONS = {".pdf", ".csv", ".xlsx", ".xls"}
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB

_DATE_LINE_RE = re.compile(
    r"^(\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}\s+[A-Za-z]{3}\s+\d{2,4})\s+(.+)$"
)
_AMOUNT_TOKEN_RE = re.compile(r"[-+]?(?:₹|Rs\.?|INR)?\s*\d[\d,]*(?:\.\d{1,2})?")


class StatementUploadError(ValueError):
    """Raised when an uploaded statement fails security or format validation."""


@dataclass
class RawExtractionResult:
    """Raw extracted rows and metadata prior to normalization."""

    file_type: str
    headers: List[str]
    rows: List[Dict[str, Any]]
    ocr_required: bool = False
    ocr_message: Optional[str] = None


def validate_upload_file(filename: str, content: bytes) -> str:
    """Validate file extension, size, non-emptiness, and magic bytes."""
    if not filename or not filename.strip():
        raise StatementUploadError("Uploaded file must have a valid filename.")

    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise StatementUploadError(
            f"Unsupported file type '{ext}'. Allowed types: PDF, CSV, XLSX, XLS."
        )

    if not content:
        raise StatementUploadError("Uploaded file is empty.")

    if len(content) > MAX_FILE_SIZE_BYTES:
        raise StatementUploadError("File exceeds maximum allowed size of 10 MB.")

    if ext == ".pdf" and not content.lstrip().startswith(b"%PDF"):
        raise StatementUploadError("Invalid PDF file header.")
    if ext == ".xlsx" and not content.startswith(b"PK"):
        raise StatementUploadError("Invalid XLSX file header.")
    if ext == ".xls" and not content.startswith(b"\xd0\xcf\x11\xe0"):
        raise StatementUploadError("Invalid XLS file header.")

    return ext.lstrip(".")


def save_secure_upload(
    upload_root: str, user_id: str, original_filename: str, content: bytes
) -> str:
    """Persist uploaded bytes using a sanitized UUID filename isolated by user_id."""
    ext = Path(original_filename).suffix.lower()
    user_dir = Path(upload_root) / str(user_id)
    user_dir.mkdir(parents=True, exist_ok=True)
    safe_name = f"{uuid.uuid4().hex}{ext}"
    target_path = user_dir / safe_name
    target_path.write_bytes(content)
    return str(target_path)


def _find_header_row_index(raw_df: pd.DataFrame) -> int:
    """Locate the most likely table header row by scanning top rows."""
    keywords = {
        "date",
        "txn",
        "transaction",
        "description",
        "narration",
        "particulars",
        "debit",
        "credit",
        "amount",
        "balance",
        "time",
    }
    best_idx = 0
    best_score = -1
    scan_limit = min(len(raw_df), 15)

    for idx in range(scan_limit):
        row_values = [str(v).strip().lower() for v in raw_df.iloc[idx].tolist() if pd.notna(v)]
        if not row_values:
            continue
        score = sum(1 for val in row_values if any(kw in val for kw in keywords))
        if score > best_score:
            best_score = score
            best_idx = idx
    return best_idx


def _dataframe_from_raw(raw_df: pd.DataFrame) -> RawExtractionResult:
    """Promote detected header row and convert DataFrame into row dictionaries."""
    cleaned = raw_df.dropna(how="all").reset_index(drop=True)
    if cleaned.empty:
        raise StatementUploadError("Statement contains no tabular rows.")

    header_idx = _find_header_row_index(cleaned)
    headers = [
        str(col).strip() if pd.notna(col) and str(col).strip() else f"column_{i}"
        for i, col in enumerate(cleaned.iloc[header_idx].tolist())
    ]
    data_df = cleaned.iloc[header_idx + 1 :].copy()
    data_df.columns = headers
    data_df = data_df.dropna(how="all")

    if data_df.empty:
        raise StatementUploadError("Statement header found, but no transaction rows exist.")

    rows = [
        {k: (None if pd.isna(v) else v) for k, v in record.items()}
        for record in data_df.to_dict(orient="records")
    ]
    return RawExtractionResult(file_type="tabular", headers=headers, rows=rows)


def _extract_csv(content: bytes) -> RawExtractionResult:
    """Parse CSV bytes with encoding fallback."""
    last_error: Optional[Exception] = None
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = content.decode(encoding)
            if not text.strip():
                raise StatementUploadError("CSV file is empty.")
            raw_df = pd.read_csv(io.StringIO(text), header=None, dtype=object)
            result = _dataframe_from_raw(raw_df)
            result.file_type = "csv"
            return result
        except StatementUploadError:
            raise
        except Exception as exc:
            last_error = exc
    raise StatementUploadError(f"Unable to parse CSV file: {last_error}")


def _extract_excel(content: bytes, ext: str) -> RawExtractionResult:
    """Parse XLSX (openpyxl) or XLS (xlrd) bytes."""
    engine = "openpyxl" if ext == "xlsx" else "xlrd"
    try:
        raw_df = pd.read_excel(io.BytesIO(content), header=None, dtype=object, engine=engine)
        result = _dataframe_from_raw(raw_df)
        result.file_type = ext
        return result
    except StatementUploadError:
        raise
    except Exception as exc:
        raise StatementUploadError(f"Unable to parse {ext.upper()} file: {exc}")


def _extract_pdf_text_lines(pages_text: List[str]) -> RawExtractionResult:
    """Fallback line parser for text-based PDFs without clean table borders."""
    rows: List[Dict[str, Any]] = []
    for page_text in pages_text:
        for raw_line in page_text.splitlines():
            line = raw_line.strip()
            match = _DATE_LINE_RE.match(line)
            if not match:
                continue
            date_part, rest = match.group(1), match.group(2)
            amounts = _AMOUNT_TOKEN_RE.findall(rest)
            if not amounts:
                continue
            amount_str = amounts[-2] if len(amounts) >= 2 else amounts[-1]
            balance_str = amounts[-1] if len(amounts) >= 2 else None
            desc = rest
            rows.append(
                {
                    "Date": date_part,
                    "Description": desc,
                    "Amount": amount_str,
                    "Balance": balance_str,
                }
            )
    if not rows:
        raise StatementUploadError(
            "PDF contains text, but no recognizable transaction rows were found."
        )
    return RawExtractionResult(
        file_type="pdf",
        headers=["Date", "Description", "Amount", "Balance"],
        rows=rows,
    )


def _extract_pdf(content: bytes) -> RawExtractionResult:
    """Extract tables or text lines from PDF, and detect scanned image-only PDFs."""
    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            if not pdf.pages:
                raise StatementUploadError("PDF contains zero pages.")

            all_tables: List[List[List[Any]]] = []
            pages_text: List[str] = []
            total_chars = 0

            for page in pdf.pages:
                text = page.extract_text() or ""
                total_chars += len(text.strip())
                pages_text.append(text)
                tables = page.extract_tables() or []
                for tbl in tables:
                    if tbl and len(tbl) > 1:
                        all_tables.append(tbl)

            if total_chars < 15 and not all_tables:
                return RawExtractionResult(
                    file_type="pdf",
                    headers=[],
                    rows=[],
                    ocr_required=True,
                    ocr_message=(
                        "Scanned PDF detected (no extractable text layer). "
                        "OCR is required to process this document, but OCR is not enabled."
                    ),
                )

            if all_tables:
                combined_rows: List[List[Any]] = []
                for tbl in all_tables:
                    combined_rows.extend(tbl)
                raw_df = pd.DataFrame(combined_rows)
                result = _dataframe_from_raw(raw_df)
                result.file_type = "pdf"
                return result

            return _extract_pdf_text_lines(pages_text)
    except StatementUploadError:
        raise
    except Exception as exc:
        raise StatementUploadError(f"Unable to parse PDF file: {exc}")


def extract_raw_statement(filename: str, content: bytes) -> RawExtractionResult:
    """Validate and extract raw rows from CSV, XLSX, XLS, or PDF."""
    file_type = validate_upload_file(filename, content)
    if file_type == "csv":
        return _extract_csv(content)
    if file_type in ("xlsx", "xls"):
        return _extract_excel(content, file_type)
    if file_type == "pdf":
        return _extract_pdf(content)
    raise StatementUploadError(f"Unsupported file type: {file_type}")

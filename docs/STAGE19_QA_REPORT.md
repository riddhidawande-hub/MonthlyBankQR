# Stage 19 — Real-World Testing, UI Verification & Data Accuracy Audit Report

**Project:** MonthlyBankQR  
**Audit Date:** 2026-12-08  
**Environment Tested:** Isolated Development PostgreSQL (`monthlybankqr_postgres_dev` on `localhost:5435`, Alembic `20261208_0003`), Dev FastAPI (`127.0.0.1:8000`), Dev Vite Frontend (`127.0.0.1:5173`), plus full `pytest` & `vite build` verification.  
**Production Database Status:** `monthlybankqr_postgres_prod` and `monthlybankqr_postgres_data` were **untouched** throughout Stage 19.

---

## 1. Features Tested
- **Task 1 — Dashboard & Analytics:** Total income, total expenses, net savings, closing/available balance (non-fabricated `"Unavailable"` when absent), savings rate, MoM & elapsed-period comparisons, daily expenditure series, category & merchant breakdowns, debit vs credit, 6-month trends, and `month`, `date_from`/`date_to`, `category`, `source_origin` filters; exclusion of `is_deleted=True` and `is_reconciled_duplicate=True`.
- **Task 2 — Statement Import:** CSV, XLSX, XLS, text-selectable PDF, invalid files (`.exe`, `.txt`), empty files, duplicate detection, missing balances, malformed dates/amounts, `DD-MMM-YYYY` / `DD.MM.YYYY` / Indian lakh comma formatting, reversed chronological balance continuity, and `hdfc_bank`, `sbi_bank`, `icici_bank`, `axis_bank`, `kotak_bank`, `generic_bank` strategies.
- **Task 3 — PhonePe & Google Pay Imports & Reconciliation:** Dedicated parsers, `FAILED`/`PENDING` row exclusion, refund/reversal handling, `external_txn_id` tracking, Tier 1 exact UTR auto-linking, Tier 2 uncertain match review (`Confirm Same Transaction` / `Keep Both Separate`), Tier 3 unmatched preservation, and zero double-counting across analytics/budgets/reports.
- **Task 4 — AI Intelligence:** TF-IDF + Logistic Regression categorization + rule-based fallback, manual `is_category_locked` preservation, isolated synthetic benchmark (stratified split, 0 leakage overlap), recurring expense detection, Isolation Forest + statistical anomaly detection, walk-forward forecasting + 95% confidence intervals, smart saving recommendations, and grounded AI Financial Assistant.
- **Task 5 — Savings Goals:** Create, edit, `+₹1,000` progress update, delete, `progress_pct` calculation, negative `saved_amount` / zero `target_amount` / invalid `target_date` `422` validation, and cross-user isolation.
- **Task 6 — Bank Connections (Account Aggregator):** `UnconfiguredAAAdapter` (`Provider Not Configured` / `503`), consent initiation, HMAC webhook signature validation (`401` invalid / `200` valid), replay idempotency, Fernet `DATA_ENCRYPTION_KEY` encryption at rest, expiry (`400`), revocation (`400` + `409` reactivation guard), pause/resume, exponential backoff retries, overlap lock (`409`), and audit logs.
- **Task 7 — UI & Browser QA:** Live desktop (`1280x800`) and mobile (`375x812`) testing across all 7 views (`Overview`, `Upload Statement`, `Spending Insights`, `Monthly Report`, `QR`, `Auto Scheduling`, `AI Model Lab`).
- **Task 8 — Security QA:** JWT auth (`401`), cross-user IDOR (`403`), upload magic-byte/size validation (`400`), QR token hashing, Fernet token encryption, and sanitized application logging.

---

## 2. Test Cases & Results Summary
| Suite / Check | Result | Scope & Observed Outcome |
|---|---|---|
| Full Backend Suite (`pytest backend/tests -v`) | **72 passed, 0 failed** | All unit, integration, security, ML, scheduler, reconciliation, goals, and PostgreSQL persistence tests across Stages 1–18 |
| Stage 19 Edge-Case Check | **PASSED** | Reverse-chronological CSV balance continuity (`balance_checks_passed: True`, `opening: 0.00`, `closing: 1800.00`); Savings Goal `saved_amount=-50` -> `422`, invalid `target_date` -> `422` |
| Frontend Build (`tsc -b && vite build`) | **PASSED** | `2015` modules transformed in `8.77s`, 0 TypeScript errors (`dist/assets/index-CZducNp4.js`) |
| Live Browser QA (`127.0.0.1:5173`) | **PASSED (with 5 minor UI/UX observations)** | Registration (`201`), all 6 sidebar sections + AI Model Lab, Savings Goal creation & `+₹1,000` progress update, `Sample: Zomato` categorization test, mobile drawer & layout (`375x812`); `0` console errors, `0` failed API calls |

---

## 3. Bugs Discovered (Classified by Severity)
- **Critical:** None.
- **High:**
  1. **Real Bank & UPI Format Verification Pending:** `hdfc_bank`, `sbi_bank`, `icici_bank`, `axis_bank`, `kotak_bank`, `phonepe_export`, and `gpay_export` have `real_format_verified = False` — tested only against synthetic fixtures, not genuine official bank/UPI app exports.
  2. **Account Aggregator Provider Unconfigured (`503`):** `AA_PROVIDER` is unset (`Provider Not Configured`), and MonthlyBankQR requires an RBI-regulated FIU/TSP partnership before live bank synchronization can be enabled.
  3. **Production DB Pending Stage 15A–18 Migrations:** `monthlybankqr_postgres_prod` remains at Stage 14 schema; Alembic revisions `20261208_0001`–`20261208_0003` have been applied only to `monthlybankqr_postgres_dev`.
- **Medium:**
  4. **Desktop Sidebar Collapsed at `1280x800`:** In the live browser test at `1280x800`, the sidebar rendered inside the mobile drawer toggle rather than pinned open on desktop.
  5. **Stale Header Title in `AI Model Lab`:** Switching to `AI Model Lab` via the header button leaves the top-left header title/subtitle showing the previously active sidebar section (e.g., `Auto Scheduling`).
- **Low:**
  6. **Header Pill/Button Wrapping:** At `1280x800` and `375x812`, the `AI Model Lab` button and `API Online · DB Connected` status pill wrap onto 2–3 lines.
  7. **QR Header Subtitle Text Mismatch:** The `QR` view header subtitle displays `"Standard UPI payment QR payload generator"` while the page implements `"Monthly Report Verification QR"`.
  8. **Empty-State Recurring Expenses Visibility on `Spending Insights`:** When 0 recurring expenses are detected, `Spending Insights` hides the Recurring Expenses card (though `Overview` shows `Detected Recurring Expenses: 0` and the Assistant chip `"What are my recurring expenses?"` works).

---

## 4. Bugs Fixed vs. Bugs Remaining
- **Bugs Fixed in Stage 19:** None — per Stage 19 policy (*"Do not silently fix risky issues. Report them first"*), all discovered UI/UX and readiness issues are documented above for review.
- **Bugs Remaining:** Items #1–#8 listed in Section 3.

---

## 5. Backend & Frontend Build Results
- **Backend (`pytest backend/tests -v`):** **72 passed, 0 failed** (56.54s).
- **Frontend (`npm run build`):** **Passed** (`tsc -b && vite build`, 8.77s, `dist/assets/index-CZducNp4.js`).

---

## 6. Browser Testing Results
- Tested on `http://127.0.0.1:5173` (desktop `1280x800` and mobile `375x812`).
- **Console Errors:** `0`.
- **Failed Network Requests (`>= 400`):** `0`.
- **Mobile Overflow:** `0` horizontal overflow at `375x812` (`360px` content width; hamburger drawer opens/closes cleanly).

---

## 7. Real Bank Format Verification Status
| Strategy | Synthetic Fixture Tested | Genuine Official Sample Verified |
|---|---|---|
| `hdfc_bank`, `sbi_bank`, `icici_bank`, `axis_bank`, `kotak_bank` | Yes (CSV/XLSX) | **No (Pending)** |
| `phonepe_export`, `gpay_export` | Yes (CSV) | **No (Pending)** |
| `generic_bank` | Yes (CSV/XLSX/PDF) | **No (Pending)** |

---

## 8. AI Model Limitations
- Per-user TF-IDF + Logistic Regression requires `>= 15` labeled transactions across `>= 2` categories (`Not Trained` / `rule_based_fallback` otherwise).
- Synthetic benchmark metrics (`57.69%` accuracy on 26 held-out synthetic test rows, `0` data leakage) are strictly pipeline benchmarks and **not** real-user accuracy.
- Anomaly detection detects statistical outliers only and never labels transactions as confirmed fraud.
- Walk-forward forecast evaluation requires `>= 4` completed months; 95% confidence intervals require `>= 3` completed months.

---

## 9. Security Findings
- **Passed:** JWT auth (`401`), cross-user IDOR (`403` on reports, QR, bank connections, reconciliation, and savings goals), Fernet `DATA_ENCRYPTION_KEY` encryption at rest, webhook HMAC signature validation (`401` on invalid), file magic-byte/size validation (`400`), hashed QR tokens in DB, and sensitive-data log redaction.
- **Note for Production Rollout:** Ensure `DATA_ENCRYPTION_KEY` is backed up in secret management before enabling any live AA provider, and front Nginx with HTTPS/TLS before public exposure.

---

## 10. Production Readiness Assessment
- **Status:** **Ready for Staging/Internal Demo; NOT yet ready for public live-bank launch.**
- **Blocking Prerequisites Before Public Launch:**
  1. Apply Alembic migrations `20261208_0001`–`20261208_0003` to production PostgreSQL after a verified backup.
  2. Configure real HTTPS domain (`APP_BASE_URL`) + TLS reverse proxy.
  3. Onboard an authorized RBI Account Aggregator / FIU-TSP partner (if live bank sync is desired) and validate bank/UPI parsers against genuine redacted official statement exports.
  4. Resolve the 2 Medium UI issues (desktop sidebar breakpoint at `1280px` and `AI Model Lab` header title).

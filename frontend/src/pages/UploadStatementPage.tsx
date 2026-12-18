import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  FileSpreadsheet,
  History,
  Link2Off,
  Loader2,
  PlusCircle,
  RefreshCw,
  ShieldAlert,
  UploadCloud,
  XCircle,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import {
  BankConnectionsOverviewResponse,
  confirmStatementImport,
  createManualTransaction,
  fetchBankConnections,
  fetchBankSyncHistory,
  fetchPendingReconciliations,
  fetchStatementHistory,
  initiateBankConsent,
  pauseBankSync,
  PendingReconciliationItem,
  resolveReconciliationApi,
  resumeBankSync,
  revokeBankConnection,
  runReconciliationApi,
  SyncAuditLogItem,
  syncBankConnection,
  uploadStatementFile,
} from "../lib/api";
import {
  PreviewTransactionItem,
  StatementHistoryItem,
  StatementUploadResponse,
} from "../types/statement";
import { TRANSACTION_CATEGORIES } from "../types/transaction";

const CATEGORIES = TRANSACTION_CATEGORIES;

export const UploadStatementPage: React.FC = () => {
  const { token } = useAuth();
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [strategy, setStrategy] = useState("auto");
  const [isDragging, setIsDragging] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [isConfirming, setIsConfirming] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [uploadResult, setUploadResult] =
    useState<StatementUploadResponse | null>(null);
  const [previewRows, setPreviewRows] = useState<PreviewTransactionItem[]>([]);
  const [history, setHistory] = useState<StatementHistoryItem[]>([]);

  // Stage 15B: Bank Connections state
  const [bankOverview, setBankOverview] =
    useState<BankConnectionsOverviewResponse | null>(null);
  const [institutionInput, setInstitutionInput] = useState("");
  const [bankBusy, setBankBusy] = useState(false);
  const [bankNotice, setBankNotice] = useState<string | null>(null);
  const [selectedSyncHistory, setSelectedSyncHistory] = useState<SyncAuditLogItem[]>([]);
  const [historyConnName, setHistoryConnName] = useState<string | null>(null);

  // Stage 15C: Reconciliation Review state
  const [pendingMatches, setPendingMatches] = useState<PendingReconciliationItem[]>([]);
  const [reconBusy, setReconBusy] = useState(false);
  const [reconNotice, setReconNotice] = useState<string | null>(null);

  // Manual transaction entry state
  const [manualDate, setManualDate] = useState(
    new Date().toISOString().slice(0, 10)
  );
  const [manualDesc, setManualDesc] = useState("");
  const [manualMerchant, setManualMerchant] = useState("");
  const [manualDebit, setManualDebit] = useState("");
  const [manualCredit, setManualCredit] = useState("");
  const [manualBalance, setManualBalance] = useState("");
  const [manualCategory, setManualCategory] = useState("Other");
  const [isSavingManual, setIsSavingManual] = useState(false);

  const loadHistory = useCallback(async () => {
    if (!token) return;
    try {
      const [items, bankOv, pending] = await Promise.all([
        fetchStatementHistory(token),
        fetchBankConnections(token),
        fetchPendingReconciliations(token),
      ]);
      setHistory(items);
      setBankOverview(bankOv);
      setPendingMatches(pending);
    } catch {
      // Keep current history on transient failure
    }
  }, [token]);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  const handleUpload = async () => {
    if (!token || !selectedFile) return;
    setError(null);
    setSuccessMsg(null);
    setIsUploading(true);
    setUploadProgress(35);

    try {
      const result = await uploadStatementFile(token, selectedFile, strategy);
      setUploadProgress(100);
      setUploadResult(result);
      setPreviewRows(result.preview_rows);
      await loadHistory();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to parse statement."
      );
      setUploadProgress(0);
    } finally {
      setIsUploading(false);
    }
  };

  const handleRowChange = (
    idx: number,
    field: keyof PreviewTransactionItem,
    value: string | boolean
  ) => {
    setPreviewRows((prev) =>
      prev.map((row, i) => (i === idx ? { ...row, [field]: value } : row))
    );
  };

  const handleConfirmImport = async () => {
    if (!token || !uploadResult) return;
    setError(null);
    setSuccessMsg(null);
    setIsConfirming(true);

    try {
      const saved = await confirmStatementImport(
        token,
        uploadResult.statement_id,
        previewRows
      );
      setSuccessMsg(
        `Imported ${saved.imported_count} transactions from ${saved.original_filename}.`
      );
      setUploadResult(null);
      setPreviewRows([]);
      setSelectedFile(null);
      setUploadProgress(0);
      await loadHistory();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to confirm import."
      );
    } finally {
      setIsConfirming(false);
    }
  };

  const handleManualSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!token) return;
    setError(null);
    setSuccessMsg(null);

    if (!manualDesc.trim()) {
      setError("Manual transaction description is required.");
      return;
    }
    if ((!manualDebit && !manualCredit) || (manualDebit && manualCredit)) {
      setError("Enter either a Debit amount OR a Credit amount.");
      return;
    }

    setIsSavingManual(true);
    try {
      await createManualTransaction(token, {
        transaction_date: `${manualDate}T00:00:00Z`,
        description: manualDesc.trim(),
        merchant_name: manualMerchant.trim() || undefined,
        debit: manualDebit || undefined,
        credit: manualCredit || undefined,
        balance: manualBalance || undefined,
        category: manualCategory,
      });
      setSuccessMsg("Manual transaction saved to PostgreSQL.");
      setManualDesc("");
      setManualMerchant("");
      setManualDebit("");
      setManualCredit("");
      setManualBalance("");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to save manual transaction."
      );
    } finally {
      setIsSavingManual(false);
    }
  };

  const handleConnectBank = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !institutionInput.trim()) return;
    setBankBusy(true);
    setBankNotice(null);
    try {
      await initiateBankConsent(token, { institution_name: institutionInput.trim() });
      setInstitutionInput("");
      await loadHistory();
      setBankNotice("Consent request initiated.");
    } catch (err) {
      setBankNotice(err instanceof Error ? err.message : "Bank connection unavailable.");
    } finally {
      setBankBusy(false);
    }
  };

  const handleSyncConnection = async (connectionId: string) => {
    if (!token) return;
    setBankBusy(true);
    setBankNotice(null);
    try {
      const res = await syncBankConnection(token, connectionId);
      setBankNotice(res.message);
      await loadHistory();
    } catch (err) {
      setBankNotice(err instanceof Error ? err.message : "Manual sync failed.");
    } finally {
      setBankBusy(false);
    }
  };

  const handleRevokeConnection = async (connectionId: string) => {
    if (!token) return;
    setBankBusy(true);
    setBankNotice(null);
    try {
      const res = await revokeBankConnection(token, connectionId);
      setBankNotice(res.message);
      await loadHistory();
    } catch (err) {
      setBankNotice(err instanceof Error ? err.message : "Revocation failed.");
    } finally {
      setBankBusy(false);
    }
  };

  const handleTogglePauseSync = async (connectionId: string, paused: boolean) => {
    if (!token) return;
    setBankBusy(true);
    setBankNotice(null);
    try {
      const res = paused
        ? await resumeBankSync(token, connectionId)
        : await pauseBankSync(token, connectionId);
      setBankNotice(res.message);
      await loadHistory();
    } catch (err) {
      setBankNotice(err instanceof Error ? err.message : "Sync toggle failed.");
    } finally {
      setBankBusy(false);
    }
  };

  const handleLoadSyncHistory = async (connectionId: string, institutionName: string) => {
    if (!token) return;
    setBankBusy(true);
    try {
      const logs = await fetchBankSyncHistory(token, connectionId);
      setSelectedSyncHistory(logs);
      setHistoryConnName(institutionName);
    } catch (err) {
      setBankNotice(err instanceof Error ? err.message : "Failed to load sync history.");
    } finally {
      setBankBusy(false);
    }
  };

  const handleRunReconciliation = async () => {
    if (!token) return;
    setReconBusy(true);
    setReconNotice(null);
    try {
      const res = await runReconciliationApi(token);
      setReconNotice(
        `Checked ${res.bank_candidates} bank & ${res.upi_candidates} UPI records: ${res.auto_linked_count} auto-linked, ${res.pending_review_count} flagged for review.`
      );
      await loadHistory();
    } catch (err) {
      setReconNotice(err instanceof Error ? err.message : "Reconciliation failed.");
    } finally {
      setReconBusy(false);
    }
  };

  const handleResolveMatch = async (
    matchId: string,
    action: "confirm_duplicate" | "keep_separate"
  ) => {
    if (!token) return;
    setReconBusy(true);
    setReconNotice(null);
    try {
      await resolveReconciliationApi(token, matchId, action);
      setReconNotice(
        action === "confirm_duplicate"
          ? "Confirmed as same transaction (original record preserved, excluded from double-counting)."
          : "Marked as separate distinct transactions."
      );
      await loadHistory();
    } catch (err) {
      setReconNotice(err instanceof Error ? err.message : "Resolution failed.");
    } finally {
      setReconBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {error && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
        >
          <XCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {successMsg && (
        <div
          role="status"
          className="flex items-start gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800"
        >
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{successMsg}</span>
        </div>
      )}

      {/* Upload Statement Card */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold text-navy-900">
              Upload Bank or UPI Statement
            </h2>
            <p className="mt-1 text-sm text-slate-500">
              Supports exported PDF, CSV, XLSX, and XLS files (including
              official PhonePe and Google Pay statement exports).
            </p>
          </div>
          <div className="flex items-center gap-2">
            <label className="text-xs font-semibold text-slate-600">
              Format:
            </label>
            <select
              value={strategy}
              onChange={(e) => setStrategy(e.target.value)}
              className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-navy-900 focus:border-navy-700 focus:outline-none"
            >
              <option value="auto">Auto-Detect Layout</option>
              <option value="generic_bank">Generic Bank Statement</option>
              <option value="hdfc_bank">HDFC Bank Format (Synthetic-Verified)</option>
              <option value="sbi_bank">SBI Format (Synthetic-Verified)</option>
              <option value="icici_bank">ICICI Bank Format (Synthetic-Verified)</option>
              <option value="axis_bank">Axis Bank Format (Synthetic-Verified)</option>
              <option value="kotak_bank">Kotak Mahindra Bank Format (Synthetic-Verified)</option>
              <option value="phonepe_export">PhonePe Export (Real-Format Validation Pending)</option>
              <option value="gpay_export">Google Pay Export (Real-Format Validation Pending)</option>
            </select>
          </div>
        </div>

        {(strategy === "phonepe_export" || strategy === "gpay_export") && (
          <div className="mb-4 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900">
            Official PhonePe and Google Pay export parsers are not yet real-format-verified against genuine production app exports. Review the extracted preview carefully before confirming.
          </div>
        )}

        <label
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setIsDragging(false);
            const dropped = e.dataTransfer.files?.[0] ?? null;
            if (dropped) setSelectedFile(dropped);
          }}
          className={`mt-5 flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-10 text-center transition-colors ${
            isDragging
              ? "border-navy-700 bg-navy-100/60"
              : "border-navy-200 bg-navy-50/50 hover:border-navy-600 hover:bg-navy-50"
          }`}
        >
          <UploadCloud className="h-10 w-10 text-navy-700" />
          <span className="mt-3 text-sm font-semibold text-navy-900">
            {selectedFile
              ? selectedFile.name
              : "Drag & drop or click to browse (.pdf, .csv, .xlsx, .xls)"}
          </span>
          <span className="mt-1 text-xs text-slate-500">
            {selectedFile
              ? `${(selectedFile.size / 1024).toFixed(1)} KB ready to parse`
              : "Max size 10 MB · Isolated per authenticated user"}
          </span>
          <input
            type="file"
            accept=".csv,.xlsx,.xls,.pdf"
            className="hidden"
            onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
          />
        </label>

        {isUploading && (
          <div className="mt-4">
            <div className="flex justify-between text-xs font-medium text-navy-800">
              <span>Uploading & parsing statement...</span>
              <span>{uploadProgress}%</span>
            </div>
            <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-slate-100">
              <div
                className="h-full bg-navy-900 transition-all"
                style={{ width: `${uploadProgress}%` }}
              />
            </div>
          </div>
        )}

        <div className="mt-5 flex flex-wrap items-center justify-between gap-4 border-t border-slate-100 pt-4">
          <div className="flex items-center gap-2 text-xs text-slate-500">
            <FileSpreadsheet className="h-4 w-4 text-navy-700" />
            <span>
              Extracts Date, Description, Merchant, Debit, Credit, Balance &
              Reference ID
            </span>
          </div>
          <button
            type="button"
            disabled={!selectedFile || isUploading}
            onClick={() => void handleUpload()}
            className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-5 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-navy-800 disabled:cursor-not-allowed disabled:bg-slate-300"
          >
            {isUploading && <Loader2 className="h-4 w-4 animate-spin" />}
            <span>{isUploading ? "Parsing..." : "Upload & Preview"}</span>
          </button>
        </div>
      </div>

      {/* OCR Warning Banner */}
      {uploadResult?.ocr_required && (
        <div className="flex items-start gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-5 text-sm text-amber-900">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
          <div>
            <p className="font-semibold">Scanned PDF — OCR Required</p>
            <p className="mt-1 text-xs">{uploadResult.ocr_message}</p>
          </div>
        </div>
      )}

      {/* Extracted Transaction Preview & Inline Editing */}
      {uploadResult && !uploadResult.ocr_required && (
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h3 className="text-base font-semibold text-navy-900">
                Extracted Preview — {uploadResult.original_filename}
              </h3>
              <p className="mt-1 text-xs text-slate-500">
                Strategy: <strong>{uploadResult.parser_strategy}</strong> ·
                Total: {uploadResult.row_count} · Valid:{" "}
                {uploadResult.valid_count} · Invalid:{" "}
                {uploadResult.invalid_count} · Duplicates:{" "}
                {uploadResult.duplicate_count}
              </p>
            </div>
            <button
              type="button"
              disabled={isConfirming}
              onClick={() => void handleConfirmImport()}
              className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-5 py-2.5 text-sm font-semibold text-white hover:bg-navy-800 disabled:bg-slate-400"
            >
              {isConfirming && <Loader2 className="h-4 w-4 animate-spin" />}
              <span>Confirm & Save Transactions</span>
            </button>
          </div>

          {uploadResult.validation_report && (
            <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-navy-900">
                  Validation Report · Format: {uploadResult.validation_report.detected_bank_format}
                </span>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                    uploadResult.validation_report.balance_available &&
                    uploadResult.validation_report.balance_checks_passed
                      ? "bg-emerald-100 text-emerald-800"
                      : "bg-amber-100 text-amber-800"
                  }`}
                >
                  {!uploadResult.validation_report.balance_available
                    ? "No Balance Column"
                    : uploadResult.validation_report.balance_checks_passed
                      ? "Balance Continuity Passed"
                      : `${uploadResult.validation_report.balance_mismatches_count} Balance Mismatch(es)`}
                </span>
              </div>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                <div>
                  <span className="text-slate-500">Opening Balance: </span>
                  <span className="font-semibold text-navy-900">
                    {uploadResult.validation_report.opening_balance ?? "Not Available"}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500">Closing Balance: </span>
                  <span className="font-semibold text-navy-900">
                    {uploadResult.validation_report.closing_balance ?? "Not Available"}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500">Missing Ref IDs: </span>
                  <span className="font-semibold text-navy-900">
                    {uploadResult.validation_report.missing_reference_count}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500">Real Sample Verified: </span>
                  <span className="font-semibold text-navy-900">
                    {uploadResult.validation_report.real_format_verified ? "Yes" : "No (Synthetic Only)"}
                  </span>
                </div>
              </div>
              {uploadResult.validation_report.warnings.length > 0 && (
                <ul className="list-disc pl-4 text-[11px] text-amber-800 space-y-0.5">
                  {uploadResult.validation_report.warnings.map((w, i) => (
                    <li key={i}>{w}</li>
                  ))}
                </ul>
              )}
            </div>
          )}

          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 uppercase tracking-wider text-slate-500">
                  <th className="py-2.5 pr-3">Import</th>
                  <th className="py-2.5 pr-3">Status</th>
                  <th className="py-2.5 pr-3">Date</th>
                  <th className="py-2.5 pr-3">Description</th>
                  <th className="py-2.5 pr-3">Merchant</th>
                  <th className="py-2.5 pr-3">Debit</th>
                  <th className="py-2.5 pr-3">Credit</th>
                  <th className="py-2.5 pr-3">Balance</th>
                  <th className="py-2.5">Category</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {previewRows.map((row, idx) => (
                  <tr
                    key={row.row_index}
                    className={
                      !row.is_valid
                        ? "bg-red-50/60"
                        : row.is_duplicate
                          ? "bg-amber-50/60"
                          : ""
                    }
                  >
                    <td className="py-2.5 pr-3">
                      <input
                        type="checkbox"
                        checked={row.include}
                        onChange={(e) =>
                          handleRowChange(idx, "include", e.target.checked)
                        }
                      />
                    </td>
                    <td className="py-2.5 pr-3">
                      {!row.is_valid ? (
                        <span
                          title={row.validation_errors.join(" ")}
                          className="inline-flex items-center gap-1 rounded-full bg-red-100 px-2 py-0.5 font-medium text-red-700"
                        >
                          Invalid
                        </span>
                      ) : row.is_duplicate ? (
                        <span
                          title={row.duplicate_reason || "Duplicate"}
                          className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 font-medium text-amber-800"
                        >
                          Duplicate
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 font-medium text-emerald-800">
                          {row.transaction_nature}
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 pr-3">
                      <input
                        type="text"
                        value={row.transaction_date?.slice(0, 10) || ""}
                        onChange={(e) =>
                          handleRowChange(
                            idx,
                            "transaction_date",
                            e.target.value
                          )
                        }
                        className="w-26 rounded-lg border border-slate-200 px-2 py-1"
                      />
                    </td>
                    <td className="py-2.5 pr-3">
                      <input
                        type="text"
                        value={row.description}
                        onChange={(e) =>
                          handleRowChange(idx, "description", e.target.value)
                        }
                        className="w-52 rounded-lg border border-slate-200 px-2 py-1"
                      />
                    </td>
                    <td className="py-2.5 pr-3">
                      <input
                        type="text"
                        value={row.merchant_name || ""}
                        onChange={(e) =>
                          handleRowChange(idx, "merchant_name", e.target.value)
                        }
                        className="w-28 rounded-lg border border-slate-200 px-2 py-1"
                      />
                    </td>
                    <td className="py-2.5 pr-3">
                      <input
                        type="text"
                        value={row.debit || ""}
                        onChange={(e) =>
                          handleRowChange(idx, "debit", e.target.value)
                        }
                        className="w-20 rounded-lg border border-slate-200 px-2 py-1"
                      />
                    </td>
                    <td className="py-2.5 pr-3">
                      <input
                        type="text"
                        value={row.credit || ""}
                        onChange={(e) =>
                          handleRowChange(idx, "credit", e.target.value)
                        }
                        className="w-20 rounded-lg border border-slate-200 px-2 py-1"
                      />
                    </td>
                    <td className="py-2.5 pr-3">
                      <input
                        type="text"
                        value={row.balance || ""}
                        onChange={(e) =>
                          handleRowChange(idx, "balance", e.target.value)
                        }
                        className="w-20 rounded-lg border border-slate-200 px-2 py-1"
                      />
                    </td>
                    <td className="py-2.5">
                      <select
                        value={row.category}
                        onChange={(e) =>
                          handleRowChange(idx, "category", e.target.value)
                        }
                        className="rounded-lg border border-slate-200 bg-white px-2 py-1"
                      >
                        {CATEGORIES.map((cat) => (
                          <option key={cat} value={cat}>
                            {cat}
                          </option>
                        ))}
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Manual Transaction Entry */}
      <form
        onSubmit={(e) => void handleManualSubmit(e)}
        className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs"
      >
        <div className="flex items-center gap-2">
          <PlusCircle className="h-5 w-5 text-navy-700" />
          <h3 className="text-base font-semibold text-navy-900">
            Manual Transaction Entry
          </h3>
        </div>

        <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <label className="block text-xs font-semibold text-slate-600">
              Date
            </label>
            <input
              type="date"
              required
              value={manualDate}
              onChange={(e) => setManualDate(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
            />
          </div>
          <div className="sm:col-span-2">
            <label className="block text-xs font-semibold text-slate-600">
              Description
            </label>
            <input
              type="text"
              required
              value={manualDesc}
              onChange={(e) => setManualDesc(e.target.value)}
              placeholder="e.g. Grocery store purchase"
              className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-600">
              Merchant
            </label>
            <input
              type="text"
              value={manualMerchant}
              onChange={(e) => setManualMerchant(e.target.value)}
              placeholder="Optional"
              className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-600">
              Debit (₹)
            </label>
            <input
              type="number"
              step="0.01"
              min="0"
              value={manualDebit}
              onChange={(e) => setManualDebit(e.target.value)}
              placeholder="0.00"
              className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-600">
              Credit (₹)
            </label>
            <input
              type="number"
              step="0.01"
              min="0"
              value={manualCredit}
              onChange={(e) => setManualCredit(e.target.value)}
              placeholder="0.00"
              className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-600">
              Balance (₹)
            </label>
            <input
              type="number"
              step="0.01"
              value={manualBalance}
              onChange={(e) => setManualBalance(e.target.value)}
              placeholder="Optional"
              className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-600">
              Category
            </label>
            <select
              value={manualCategory}
              onChange={(e) => setManualCategory(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
            >
              {CATEGORIES.map((cat) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="mt-4 flex justify-end">
          <button
            type="submit"
            disabled={isSavingManual}
            className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-5 py-2.5 text-sm font-semibold text-white hover:bg-navy-800 disabled:bg-slate-400"
          >
            {isSavingManual && <Loader2 className="h-4 w-4 animate-spin" />}
            <span>Add Manual Transaction</span>
          </button>
        </div>
      </form>

      {/* Import History */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="flex items-center gap-2">
          <History className="h-5 w-5 text-navy-700" />
          <h3 className="text-base font-semibold text-navy-900">
            Statement Import History
          </h3>
        </div>
        {history.length === 0 ? (
          <p className="mt-3 text-sm text-slate-500">
            No statements uploaded yet.
          </p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 uppercase tracking-wider text-slate-500">
                  <th className="py-2.5 pr-4">File</th>
                  <th className="py-2.5 pr-4">Format</th>
                  <th className="py-2.5 pr-4">Strategy</th>
                  <th className="py-2.5 pr-4">Status</th>
                  <th className="py-2.5 pr-4">Rows</th>
                  <th className="py-2.5 pr-4">Imported</th>
                  <th className="py-2.5">Duplicates</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {history.map((item) => (
                  <tr key={item.id}>
                    <td className="py-3 pr-4 font-medium text-navy-900">
                      {item.original_filename}
                    </td>
                    <td className="py-3 pr-4 uppercase">{item.file_type}</td>
                    <td className="py-3 pr-4">
                      {item.parser_strategy || "auto"}
                    </td>
                    <td className="py-3 pr-4">{item.status}</td>
                    <td className="py-3 pr-4">{item.row_count}</td>
                    <td className="py-3 pr-4">{item.imported_count}</td>
                    <td className="py-3">{item.duplicate_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Stage 15B: Secure Bank Connections (Account Aggregator) */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Building2 className="h-5 w-5 text-navy-900" />
            <div>
              <h3 className="text-base font-bold text-navy-900">
                Connect Bank Account (Account Aggregator)
              </h3>
              <p className="text-xs text-slate-500">
                Explicit, time-bound RBI Account Aggregator consent. Never collects UPI PINs, OTPs, or banking passwords.
              </p>
            </div>
          </div>
          <span
            className={`rounded-full border px-3 py-1 text-xs font-semibold ${
              bankOverview?.provider_configured
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : "border-amber-200 bg-amber-50 text-amber-800"
            }`}
          >
            {bankOverview?.provider_status ?? "Provider Not Configured"}
          </span>
        </div>

        {bankOverview && !bankOverview.provider_configured && (
          <div className="rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900">
            <strong>Provider Not Configured (HTTP 503):</strong> No authorized RBI Account Aggregator / FIU-TSP provider is active yet. Live bank synchronization is disabled; use official statement uploads above.
          </div>
        )}

        <form onSubmit={(e) => void handleConnectBank(e)} className="flex flex-wrap gap-3">
          <input
            type="text"
            value={institutionInput}
            onChange={(e) => setInstitutionInput(e.target.value)}
            placeholder="Bank / FIP Name (e.g., HDFC Bank)"
            className="flex-1 min-w-[220px] rounded-xl border border-slate-300 px-3 py-2 text-sm"
            required
          />
          <button
            type="submit"
            disabled={bankBusy}
            className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-800 disabled:opacity-60"
          >
            {bankBusy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Building2 className="h-4 w-4" />}
            <span>Connect Bank Account</span>
          </button>
        </form>

        {bankNotice && (
          <div className="rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900">
            {bankNotice}
          </div>
        )}

        {bankOverview && bankOverview.connections.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="min-w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="py-2 pr-3">Institution</th>
                  <th className="py-2 pr-3">Connection Status</th>
                  <th className="py-2 pr-3">Consent &amp; Expiry</th>
                  <th className="py-2 pr-3">Last &amp; Next Sync</th>
                  <th className="py-2 pr-3">Sync Status</th>
                  <th className="py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {bankOverview.connections.map((conn) => (
                  <tr key={conn.id} className="border-b border-slate-100">
                    <td className="py-2.5 pr-3 font-semibold text-navy-900">
                      {conn.institution_name} {conn.masked_account ? `(${conn.masked_account})` : ""}
                    </td>
                    <td className="py-2.5 pr-3 capitalize">{conn.status}</td>
                    <td className="py-2.5 pr-3">
                      {conn.consent_status ?? "none"}{" "}
                      {conn.consent_valid_until ? `· exp ${conn.consent_valid_until.slice(0, 10)}` : ""}
                    </td>
                    <td className="py-2.5 pr-3">
                      <div>Last: {conn.last_synced_at ? conn.last_synced_at.slice(0, 16).replace("T", " ") : "Never"}</div>
                      <div className="text-[11px] text-slate-500">
                        Next: {conn.next_sync_at ? conn.next_sync_at.slice(0, 16).replace("T", " ") : "Not scheduled"}
                      </div>
                    </td>
                    <td className="py-2.5 pr-3">
                      <span className="capitalize">{conn.is_sync_paused ? "paused" : conn.last_sync_status ?? "idle"}</span>
                      {conn.retry_count > 0 && (
                        <span className="ml-1 text-[11px] text-amber-700">(retries: {conn.retry_count})</span>
                      )}
                      {conn.last_sync_error && (
                        <div className="text-[11px] text-rose-600">{conn.last_sync_error}</div>
                      )}
                    </td>
                    <td className="py-2.5 text-right space-x-1.5 whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => void handleSyncConnection(conn.id)}
                        disabled={bankBusy || conn.is_sync_paused}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2 py-1 text-[11px] font-semibold text-navy-900 hover:bg-slate-50 disabled:opacity-50"
                      >
                        <RefreshCw className="h-3 w-3" />
                        <span>Manual Sync</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleTogglePauseSync(conn.id, conn.is_sync_paused)}
                        disabled={bankBusy || conn.status === "revoked"}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2 py-1 text-[11px] font-semibold text-navy-900 hover:bg-slate-50 disabled:opacity-50"
                      >
                        <span>{conn.is_sync_paused ? "Resume Sync" : "Pause Sync"}</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleLoadSyncHistory(conn.id, conn.institution_name)}
                        disabled={bankBusy}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-50"
                      >
                        <span>History</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleRevokeConnection(conn.id)}
                        disabled={bankBusy || conn.status === "revoked"}
                        className="inline-flex items-center gap-1 rounded-lg border border-rose-200 px-2 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-50 disabled:opacity-50"
                      >
                        <Link2Off className="h-3 w-3" />
                        <span>Revoke Consent</span>
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-xs text-slate-500">
            No bank accounts connected. When an authorized Account Aggregator provider is configured, explicit customer consent can be initiated above.
          </p>
        )}

        {historyConnName && (
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5 text-xs space-y-2">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-navy-900">Sync History: {historyConnName}</span>
              <button
                type="button"
                onClick={() => setHistoryConnName(null)}
                className="text-[11px] text-slate-500 hover:text-slate-800"
              >
                Close
              </button>
            </div>
            {selectedSyncHistory.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="min-w-full text-left text-[11px]">
                  <thead>
                    <tr className="border-b border-slate-200 text-slate-500">
                      <th className="py-1.5 pr-3">Time</th>
                      <th className="py-1.5 pr-3">Trigger</th>
                      <th className="py-1.5 pr-3">Status</th>
                      <th className="py-1.5 pr-3">Imported / Dup / Failed</th>
                      <th className="py-1.5 pr-3">Retries</th>
                      <th className="py-1.5">Error / Category</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selectedSyncHistory.map((log) => (
                      <tr key={log.id} className="border-b border-slate-100">
                        <td className="py-1.5 pr-3">{log.created_at.slice(0, 16).replace("T", " ")}</td>
                        <td className="py-1.5 pr-3 capitalize">{log.trigger_type}</td>
                        <td className="py-1.5 pr-3 capitalize">{log.status}</td>
                        <td className="py-1.5 pr-3">
                          {log.imported_count} / {log.duplicate_count} / {log.failed_count}
                        </td>
                        <td className="py-1.5 pr-3">{log.retry_count}</td>
                        <td className="py-1.5 text-slate-600">
                          {log.error_category ? `[${log.error_category}] ` : ""}
                          {log.error_summary || "OK"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="text-slate-500">No synchronization runs recorded yet.</p>
            )}
          </div>
        )}
      </div>

      {/* Stage 15C: Bank-to-UPI Reconciliation Review */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-base font-bold text-navy-900">
              Reconciliation Review (Bank ↔ UPI)
            </h3>
            <p className="text-xs text-slate-500">
              Review uncertain matches between bank statements and PhonePe/Google Pay exports. Original transactions are always preserved.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void handleRunReconciliation()}
            disabled={reconBusy}
            className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-navy-800 disabled:opacity-60"
          >
            {reconBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
            <span>Run Reconciliation</span>
          </button>
        </div>

        {reconNotice && (
          <div className="rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs text-navy-900">
            {reconNotice}
          </div>
        )}

        {pendingMatches.length > 0 ? (
          <div className="space-y-3">
            {pendingMatches.map((m) => (
              <div
                key={m.id}
                className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs space-y-2.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-navy-900">
                    Match Confidence: {(m.match_confidence * 100).toFixed(0)}%
                  </span>
                  <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-[11px] font-semibold text-amber-800">
                    {m.match_reason}
                  </span>
                </div>
                <div className="grid gap-3 md:grid-cols-2">
                  <div className="rounded-lg border border-slate-200 bg-white p-3">
                    <p className="font-semibold text-slate-700">
                      Bank Record ({m.bank_transaction.source_origin})
                    </p>
                    <p className="mt-1 text-navy-900">{m.bank_transaction.description}</p>
                    <p className="mt-1 text-slate-500">
                      {m.bank_transaction.transaction_date.slice(0, 10)} · ₹{m.bank_transaction.amount.toLocaleString()} ({m.bank_transaction.transaction_type})
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-white p-3">
                    <p className="font-semibold text-slate-700">
                      UPI Record ({m.upi_transaction.source_origin})
                    </p>
                    <p className="mt-1 text-navy-900">{m.upi_transaction.description}</p>
                    <p className="mt-1 text-slate-500">
                      {m.upi_transaction.transaction_date.slice(0, 10)} · ₹{m.upi_transaction.amount.toLocaleString()} ({m.upi_transaction.transaction_type})
                    </p>
                  </div>
                </div>
                <div className="flex flex-wrap justify-end gap-2">
                  <button
                    type="button"
                    disabled={reconBusy}
                    onClick={() => void handleResolveMatch(m.id, "confirm_duplicate")}
                    className="rounded-lg bg-navy-900 px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-navy-800"
                  >
                    Confirm Same Transaction
                  </button>
                  <button
                    type="button"
                    disabled={reconBusy}
                    onClick={() => void handleResolveMatch(m.id, "keep_separate")}
                    className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-[11px] font-semibold text-navy-900 hover:bg-slate-100"
                  >
                    Keep Both Separate
                  </button>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-xs text-slate-500">
            No uncertain bank-to-UPI matches pending manual review.
          </p>
        )}
      </div>

      <div className="flex items-start gap-3 rounded-2xl border border-slate-200 bg-white p-5 text-sm text-slate-600 shadow-xs">
        <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-navy-700" />
        <div>
          <p className="font-semibold text-navy-900">
            Official Exported Files Only
          </p>
          <p className="mt-1 text-xs leading-relaxed text-slate-500">
            Upload official exported statements from your bank, PhonePe, or
            Google Pay. MonthlyBankQR never connects to unofficial wallet APIs
            and never collects UPI PINs or banking passwords.
          </p>
        </div>
      </div>
    </div>
  );
};

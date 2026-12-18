import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  Ban,
  CheckCircle2,
  Download,
  Loader2,
  QrCode,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import {
  fetchQRImageBlobUrl,
  fetchQRTokens,
  fetchReportsList,
  generateQRForReport,
  regenerateQRToken,
  revokeQRToken,
} from "../lib/api";
import { QRTokenItem } from "../types/qr";
import { ReportItem } from "../types/report";

export const QRPage: React.FC = () => {
  const { token } = useAuth();
  const [reports, setReports] = useState<ReportItem[]>([]);
  const [qrList, setQrList] = useState<QRTokenItem[]>([]);
  const [selectedMonth, setSelectedMonth] = useState<string>("");
  const [selectedReportId, setSelectedReportId] = useState<string>("");
  const [activeQr, setActiveQr] = useState<QRTokenItem | null>(null);
  const [qrImageUrl, setQrImageUrl] = useState<string | null>(null);

  const [isLoading, setIsLoading] = useState(true);
  const [isBusy, setIsBusy] = useState(false);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const finalizedReports = useMemo(
    () => reports.filter((r) => r.status === "generated"),
    [reports]
  );

  const availableMonths = useMemo(
    () => Array.from(new Set(finalizedReports.map((r) => r.report_month))),
    [finalizedReports]
  );

  const versionsForMonth = useMemo(
    () =>
      finalizedReports.filter(
        (r) => !selectedMonth || r.report_month === selectedMonth
      ),
    [finalizedReports, selectedMonth]
  );

  const loadImageForQr = useCallback(
    async (qr: QRTokenItem | null) => {
      if (!token || !qr) {
        setQrImageUrl(null);
        return;
      }
      try {
        const blobUrl = await fetchQRImageBlobUrl(token, qr.id);
        setQrImageUrl((prev) => {
          if (prev) URL.revokeObjectURL(prev);
          return blobUrl;
        });
      } catch {
        setQrImageUrl(null);
      }
    },
    [token]
  );

  const loadData = useCallback(async () => {
    if (!token) return;
    setIsLoading(true);
    try {
      const [repData, qrData] = await Promise.all([
        fetchReportsList(token),
        fetchQRTokens(token),
      ]);
      setReports(repData);
      setQrList(qrData);

      const firstFinalized = repData.find((r) => r.status === "generated");
      if (firstFinalized && !selectedMonth) {
        setSelectedMonth(firstFinalized.report_month);
        setSelectedReportId(firstFinalized.id);
      }

      if (qrData.length > 0) {
        const firstActive = qrData.find((q) => q.status === "active") ?? qrData[0];
        setActiveQr(firstActive);
        await loadImageForQr(firstActive);
      }
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to load QR records."
      );
    } finally {
      setIsLoading(false);
    }
  }, [token, selectedMonth, loadImageForQr]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleGenerate = async () => {
    if (!token || !selectedReportId) return;
    setIsBusy(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const created = await generateQRForReport(token, selectedReportId);
      setSuccessMsg(
        `Generated verification QR for ${created.report_month} v${created.report_version}.`
      );
      setActiveQr(created);
      await loadImageForQr(created);
      await loadData();
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "QR generation failed."
      );
    } finally {
      setIsBusy(false);
    }
  };

  const handleRevoke = async (qrId: string) => {
    if (!token) return;
    setIsBusy(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const updated = await revokeQRToken(token, qrId);
      setSuccessMsg(
        `Revoked QR for ${updated.report_month} v${updated.report_version}.`
      );
      await loadData();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to revoke QR.");
    } finally {
      setIsBusy(false);
    }
  };

  const handleRegenerate = async (qrId: string) => {
    if (!token) return;
    setIsBusy(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const created = await regenerateQRToken(token, qrId);
      setSuccessMsg(
        `Regenerated QR for ${created.report_month} v${created.report_version}. Prior QR revoked.`
      );
      setActiveQr(created);
      await loadImageForQr(created);
      await loadData();
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to regenerate QR."
      );
    } finally {
      setIsBusy(false);
    }
  };

  const handleDownloadQr = () => {
    if (!qrImageUrl || !activeQr) return;
    const a = document.createElement("a");
    a.href = qrImageUrl;
    a.download = `MonthlyBankQR_${activeQr.report_month}_v${activeQr.report_version}_qr.png`;
    document.body.appendChild(a);
    a.click();
    a.remove();
  };

  return (
    <div className="space-y-6">
      {errorMsg && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {successMsg && (
        <div
          role="status"
          className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-800"
        >
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{successMsg}</span>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        {/* QR Generator Controls */}
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
          <h2 className="text-base font-semibold text-navy-900">
            Monthly Report Verification QR
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            Generate or manage SHA-256 verification QR codes bound to finalized
            monthly PDF report versions. Raw tokens are never stored.
          </p>

          <div className="mt-5 space-y-4">
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600">
                Report Month
              </label>
              <select
                value={selectedMonth}
                onChange={(e) => {
                  const m = e.target.value;
                  setSelectedMonth(m);
                  const first = finalizedReports.find(
                    (r) => r.report_month === m
                  );
                  setSelectedReportId(first?.id || "");
                }}
                className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-navy-900"
              >
                {availableMonths.length === 0 ? (
                  <option value="">No finalized reports available</option>
                ) : (
                  availableMonths.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))
                )}
              </select>
            </div>

            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600">
                Finalized Report Version
              </label>
              <select
                value={selectedReportId}
                onChange={(e) => setSelectedReportId(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-navy-900"
              >
                {versionsForMonth.length === 0 ? (
                  <option value="">Generate a Monthly Report first</option>
                ) : (
                  versionsForMonth.map((r) => (
                    <option key={r.id} value={r.id}>
                      v{r.version} — {r.title}
                    </option>
                  ))
                )}
              </select>
            </div>

            <button
              type="button"
              disabled={!selectedReportId || isBusy}
              onClick={() => void handleGenerate()}
              className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-navy-800 disabled:bg-slate-300"
            >
              {isBusy ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <QrCode className="h-4 w-4" />
              )}
              <span>Generate Verification QR</span>
            </button>
          </div>

          <div className="mt-5 flex items-center gap-2 rounded-xl bg-navy-50 px-3.5 py-2.5 text-[11px] text-navy-900">
            <ShieldCheck className="h-4 w-4 shrink-0 text-emerald-600" />
            <span>
              QR encodes only a cryptographic verification URL — zero financial
              amounts, account numbers, or user IDs.
            </span>
          </div>
        </div>

        {/* Active QR Preview */}
        <div className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
          <div>
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-navy-900">
                QR Code Preview
              </h3>
              {activeQr && (
                <span
                  className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold uppercase ${
                    activeQr.status === "active"
                      ? "bg-emerald-100 text-emerald-800"
                      : "bg-red-100 text-red-700"
                  }`}
                >
                  {activeQr.status}
                </span>
              )}
            </div>

            <div className="mt-5 flex flex-col items-center justify-center rounded-2xl border border-slate-200 bg-slate-50 p-6 text-center">
              {qrImageUrl ? (
                <img
                  src={qrImageUrl}
                  alt="Report Verification QR Code"
                  className="h-44 w-44 rounded-xl border border-slate-200 bg-white p-2 shadow-xs"
                />
              ) : (
                <div className="flex h-44 w-44 items-center justify-center rounded-xl border border-dashed border-slate-300 bg-white text-slate-400">
                  <QrCode className="h-16 w-16" />
                </div>
              )}

              {activeQr && (
                <div className="mt-3 text-xs text-slate-600">
                  <p className="font-semibold text-navy-900">
                    {activeQr.report_month} · v{activeQr.report_version}
                  </p>
                  {activeQr.is_development_only && (
                    <p className="mt-1 text-[11px] font-medium text-amber-700">
                      Development-Only Verification URL
                    </p>
                  )}
                </div>
              )}
            </div>
          </div>

          <div className="mt-4 flex gap-2">
            <button
              type="button"
              disabled={!qrImageUrl}
              onClick={handleDownloadQr}
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-navy-900 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-800 disabled:bg-slate-300"
            >
              <Download className="h-3.5 w-3.5" />
              <span>Download PNG</span>
            </button>
            {activeQr && activeQr.status === "active" && (
              <button
                type="button"
                disabled={isBusy}
                onClick={() => void handleRegenerate(activeQr.id)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-semibold text-navy-900 hover:bg-slate-50"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                <span>Regenerate</span>
              </button>
            )}
          </div>
        </div>
      </div>

      {/* QR History */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <h3 className="text-base font-semibold text-navy-900">
          Verification QR History
        </h3>
        {isLoading ? (
          <p className="mt-3 text-xs text-slate-500">Loading QR history...</p>
        ) : qrList.length === 0 ? (
          <p className="mt-3 text-xs text-slate-500">
            No report QR codes generated yet.
          </p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 uppercase tracking-wider text-slate-500">
                  <th className="py-2.5 pr-3">Month</th>
                  <th className="py-2.5 pr-3">Version</th>
                  <th className="py-2.5 pr-3">Status</th>
                  <th className="py-2.5 pr-3">Environment</th>
                  <th className="py-2.5 pr-3">Last Verified</th>
                  <th className="py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {qrList.map((qr) => (
                  <tr key={qr.id}>
                    <td className="py-3 pr-3 font-semibold text-navy-900">
                      {qr.report_month}
                    </td>
                    <td className="py-3 pr-3">v{qr.report_version}</td>
                    <td className="py-3 pr-3">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                          qr.status === "active"
                            ? "bg-emerald-100 text-emerald-800"
                            : "bg-red-100 text-red-700"
                        }`}
                      >
                        {qr.status}
                      </span>
                    </td>
                    <td className="py-3 pr-3 text-slate-500">
                      {qr.is_development_only ? "Dev Only" : "Production HTTPS"}
                    </td>
                    <td className="py-3 pr-3 text-slate-500">
                      {qr.last_verified_at
                        ? new Date(qr.last_verified_at).toLocaleString()
                        : "Never"}
                    </td>
                    <td className="py-3 text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => {
                            setActiveQr(qr);
                            void loadImageForQr(qr);
                          }}
                          className="rounded-lg border border-slate-200 px-2.5 py-1 text-[11px] font-medium text-navy-900 hover:bg-slate-50"
                        >
                          View
                        </button>
                        {qr.status === "active" && (
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => void handleRevoke(qr.id)}
                            className="inline-flex items-center gap-1 rounded-lg border border-red-200 px-2.5 py-1 text-[11px] font-medium text-red-700 hover:bg-red-50"
                          >
                            <Ban className="h-3 w-3" />
                            <span>Revoke</span>
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => void handleRegenerate(qr.id)}
                          className="inline-flex items-center gap-1 rounded-lg bg-navy-900 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-navy-800"
                        >
                          <RefreshCw className="h-3 w-3" />
                          <span>Regenerate</span>
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};

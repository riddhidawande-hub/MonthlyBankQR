import React, { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  Calendar,
  CheckCircle2,
  Download,
  FileCheck2,
  Loader2,
  RefreshCw,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import {
  downloadReportPdf,
  fetchReportsList,
  generateMonthlyReport,
  regenerateMonthlyReport,
} from "../lib/api";
import { ReportItem } from "../types/report";

export const MonthlyReportPage: React.FC = () => {
  const { token } = useAuth();
  const [selectedMonth, setSelectedMonth] = useState<string>(() =>
    new Date().toISOString().slice(0, 7)
  );
  const [reports, setReports] = useState<ReportItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isGenerating, setIsGenerating] = useState(false);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadReports = useCallback(async () => {
    if (!token) return;
    setIsLoading(true);
    try {
      const list = await fetchReportsList(token);
      setReports(list);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to load reports."
      );
    } finally {
      setIsLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadReports();
  }, [loadReports]);

  const handleGenerate = async () => {
    if (!token) return;
    setIsGenerating(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const created = await generateMonthlyReport(token, selectedMonth);
      setSuccessMsg(
        `Generated ${created.title} (${created.transaction_count} active transactions).`
      );
      await loadReports();
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Report generation failed."
      );
    } finally {
      setIsGenerating(false);
    }
  };

  const handleRegenerate = async (reportId: string) => {
    if (!token) return;
    setIsGenerating(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const created = await regenerateMonthlyReport(token, reportId);
      setSuccessMsg(
        `Created new version v${created.version} for ${created.report_month}.`
      );
      await loadReports();
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Report regeneration failed."
      );
    } finally {
      setIsGenerating(false);
    }
  };

  const handleDownload = async (report: ReportItem) => {
    if (!token) return;
    setDownloadingId(report.id);
    setErrorMsg(null);
    try {
      await downloadReportPdf(token, report);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Download failed.");
    } finally {
      setDownloadingId(null);
    }
  };

  const fmt = (val: string | number) =>
    `₹${Number(val).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

  const latestReport = reports[0] ?? null;

  return (
    <div className="space-y-6">
      {/* Generator Card */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold text-navy-900">
              Monthly PDF Financial Reports
            </h2>
            <p className="mt-1 text-sm text-slate-500">
              Generate versioned ReportLab PDF reports with verified income,
              expenses, category/merchant breakdowns, charts, budgets, and
              forecasts.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-2">
              <Calendar className="h-4 w-4 text-navy-700" />
              <input
                type="month"
                value={selectedMonth}
                onChange={(e) => setSelectedMonth(e.target.value)}
                aria-label="Report month"
                className="rounded-xl border border-slate-200 px-3 py-2 text-xs font-medium text-navy-900"
              />
            </div>
            <button
              type="button"
              disabled={isGenerating}
              onClick={() => void handleGenerate()}
              className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-navy-800 disabled:bg-slate-400"
            >
              {isGenerating ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <FileCheck2 className="h-4 w-4" />
              )}
              <span>{isGenerating ? "Generating..." : "Generate Report"}</span>
            </button>
          </div>
        </div>

        {errorMsg && (
          <div
            role="alert"
            className="mt-4 flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700"
          >
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        {successMsg && (
          <div
            role="status"
            className="mt-4 flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-800"
          >
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>{successMsg}</span>
          </div>
        )}

        {latestReport && (
          <div className="mt-5 rounded-xl border border-navy-100 bg-navy-50/50 p-4 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-semibold text-navy-900">
                Latest: {latestReport.title}
              </p>
              <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-[11px] font-semibold uppercase text-emerald-800">
                {latestReport.status}
              </span>
            </div>
            <p className="mt-1 text-slate-600">
              {latestReport.summary_text} ·{" "}
              {latestReport.transaction_count} transactions
              {latestReport.is_incomplete_month ? " (Incomplete Month)" : ""}
            </p>
          </div>
        )}
      </div>

      {/* Previous Reports History */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <h3 className="text-base font-semibold text-navy-900">
          Generated Report History
        </h3>

        {isLoading ? (
          <div className="mt-4 flex items-center gap-2 text-xs text-slate-500">
            <Loader2 className="h-4 w-4 animate-spin" />
            <span>Loading reports...</span>
          </div>
        ) : reports.length === 0 ? (
          <p className="mt-4 text-sm text-slate-500">
            No monthly PDF reports generated yet. Select a month above and click
            Generate Report.
          </p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 uppercase tracking-wider text-slate-500">
                  <th className="py-3 pr-3">Period</th>
                  <th className="py-3 pr-3">Version</th>
                  <th className="py-3 pr-3">Income</th>
                  <th className="py-3 pr-3">Expenses</th>
                  <th className="py-3 pr-3">Net Savings</th>
                  <th className="py-3 pr-3">Status</th>
                  <th className="py-3 pr-3">Generated At</th>
                  <th className="py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {reports.map((report) => (
                  <tr key={report.id} className="text-slate-700">
                    <td className="py-3.5 pr-3 font-semibold text-navy-900">
                      {report.report_month}
                    </td>
                    <td className="py-3.5 pr-3">v{report.version}</td>
                    <td className="py-3.5 pr-3">{fmt(report.total_income)}</td>
                    <td className="py-3.5 pr-3">{fmt(report.total_expense)}</td>
                    <td className="py-3.5 pr-3 font-semibold text-navy-900">
                      {fmt(report.net_savings)}
                    </td>
                    <td className="py-3.5 pr-3">
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold uppercase ${
                          report.status === "generated"
                            ? "bg-emerald-100 text-emerald-800"
                            : "bg-amber-100 text-amber-800"
                        }`}
                      >
                        {report.status}
                      </span>
                    </td>
                    <td className="py-3.5 pr-3 text-slate-500">
                      {report.generated_at
                        ? new Date(report.generated_at).toLocaleString("en-IN", {
                            timeZone: "Asia/Kolkata",
                          })
                        : "—"}
                    </td>
                    <td className="py-3.5 text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-2">
                        <button
                          type="button"
                          disabled={
                            report.status !== "generated" ||
                            downloadingId === report.id
                          }
                          onClick={() => void handleDownload(report)}
                          className="inline-flex items-center gap-1 rounded-lg bg-navy-900 px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-navy-800 disabled:bg-slate-300"
                        >
                          <Download className="h-3.5 w-3.5" />
                          <span>PDF</span>
                        </button>
                        <button
                          type="button"
                          disabled={isGenerating}
                          onClick={() => void handleRegenerate(report.id)}
                          title="Generate new version"
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-[11px] font-medium text-navy-900 hover:bg-slate-50"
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

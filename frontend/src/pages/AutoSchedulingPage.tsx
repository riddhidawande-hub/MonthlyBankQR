import React, { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  CalendarClock,
  CheckCircle2,
  Loader2,
  Play,
  RefreshCw,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import {
  fetchSchedulerConfig,
  fetchSchedulerJobs,
  retryScheduledJob,
  triggerManualScheduledRun,
  updateSchedulerConfig,
} from "../lib/api";
import { ScheduleConfigItem, ScheduledJobRunItem } from "../types/scheduler";

function getPreviousCompletedMonth(): string {
  const now = new Date();
  const y = now.getMonth() === 0 ? now.getFullYear() - 1 : now.getFullYear();
  const m = now.getMonth() === 0 ? 12 : now.getMonth();
  return `${y}-${String(m).padStart(2, "0")}`;
}

export const AutoSchedulingPage: React.FC = () => {
  const { token } = useAuth();
  const [config, setConfig] = useState<ScheduleConfigItem | null>(null);
  const [jobs, setJobs] = useState<ScheduledJobRunItem[]>([]);
  const [manualMonth, setManualMonth] = useState<string>(
    getPreviousCompletedMonth
  );

  const [runHour, setRunHour] = useState("6");
  const [runMinute, setRunMinute] = useState("0");
  const [isEnabled, setIsEnabled] = useState(true);

  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [isRunning, setIsRunning] = useState(false);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!token) return;
    setIsLoading(true);
    try {
      const [cfg, jobList] = await Promise.all([
        fetchSchedulerConfig(token),
        fetchSchedulerJobs(token),
      ]);
      setConfig(cfg);
      setJobs(jobList);
      setIsEnabled(cfg.is_enabled);
      setRunHour(String(cfg.run_hour_ist));
      setRunMinute(String(cfg.run_minute_ist));
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to load scheduler state."
      );
    } finally {
      setIsLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleSaveConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setIsSaving(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const updated = await updateSchedulerConfig(token, {
        is_enabled: isEnabled,
        run_hour_ist: Number(runHour),
        run_minute_ist: Number(runMinute),
      });
      setConfig(updated);
      setSuccessMsg("Monthly schedule updated (Asia/Kolkata).");
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to save schedule."
      );
    } finally {
      setIsSaving(false);
    }
  };

  const handleManualRun = async () => {
    if (!token) return;
    setIsRunning(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await triggerManualScheduledRun(token, manualMonth);
      setSuccessMsg(`${res.outcome}: ${res.message}`);
      await loadData();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Manual run failed.");
    } finally {
      setIsRunning(false);
    }
  };

  const handleRetry = async (jobId: string) => {
    if (!token) return;
    setIsRunning(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await retryScheduledJob(token, jobId);
      setSuccessMsg(`${res.outcome}: ${res.message}`);
      await loadData();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Retry failed.");
    } finally {
      setIsRunning(false);
    }
  };

  const fmtIst = (iso: string | null) =>
    iso
      ? new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })
      : "—";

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

      {/* Status Summary Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs text-xs">
          <p className="font-semibold uppercase text-slate-500">
            Scheduler Status
          </p>
          <p className="mt-2 text-lg font-bold text-navy-900">
            {config?.is_enabled ? "Enabled" : "Disabled"}
          </p>
          <p className="mt-1 text-slate-500">
            Timezone: {config?.timezone || "Asia/Kolkata"}
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs text-xs">
          <p className="font-semibold uppercase text-slate-500">
            Next Scheduled Run
          </p>
          <p className="mt-2 text-sm font-bold text-navy-900">
            {fmtIst(config?.next_run_at ?? null)}
          </p>
          <p className="mt-1 text-slate-500">
            1st of month · {String(config?.run_hour_ist ?? 6).padStart(2, "0")}:
            {String(config?.run_minute_ist ?? 0).padStart(2, "0")} IST
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs text-xs">
          <p className="font-semibold uppercase text-slate-500">
            Last Successful Run
          </p>
          <p className="mt-2 text-sm font-bold text-emerald-700">
            {fmtIst(config?.last_success_at ?? null)}
          </p>
          <p className="mt-1 text-slate-500">PDF + QR finalized</p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs text-xs">
          <p className="font-semibold uppercase text-slate-500">
            Last Failed Run
          </p>
          <p className="mt-2 text-sm font-bold text-red-600">
            {fmtIst(config?.last_failure_at ?? null)}
          </p>
          <p className="mt-1 truncate text-slate-500">
            {config?.last_error || "No recent errors"}
          </p>
        </div>
      </div>

      {/* Configuration & Manual Backup Run */}
      <div className="grid gap-6 lg:grid-cols-2">
        <form
          onSubmit={(e) => void handleSaveConfig(e)}
          className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs"
        >
          <div className="flex items-center gap-2">
            <CalendarClock className="h-5 w-5 text-navy-700" />
            <h2 className="text-base font-semibold text-navy-900">
              Automatic Monthly Schedule (1st of Month)
            </h2>
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Runs automatically in the backend worker on the 1st day of every
            month for the previous completed month.
          </p>

          <div className="mt-4 space-y-4 text-xs">
            <label className="flex items-center gap-2.5 font-medium text-navy-900">
              <input
                type="checkbox"
                checked={isEnabled}
                onChange={(e) => setIsEnabled(e.target.checked)}
              />
              <span>Enable automatic monthly report & QR generation</span>
            </label>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block font-semibold text-slate-600">
                  Hour (IST, 0–23)
                </label>
                <input
                  type="number"
                  min="0"
                  max="23"
                  value={runHour}
                  onChange={(e) => setRunHour(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-600">
                  Minute (IST, 0–59)
                </label>
                <input
                  type="number"
                  min="0"
                  max="59"
                  value={runMinute}
                  onChange={(e) => setRunMinute(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={isSaving}
              className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-xs font-semibold text-white hover:bg-navy-800 disabled:bg-slate-400"
            >
              {isSaving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              <span>Save Schedule</span>
            </button>
          </div>
        </form>

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
          <h3 className="text-base font-semibold text-navy-900">
            Manual Backup Execution
          </h3>
          <p className="mt-1 text-xs text-slate-500">
            Trigger idempotent PDF + QR generation for a completed month using
            the exact same duplicate-prevention safeguards.
          </p>

          <div className="mt-5 flex flex-wrap items-end gap-3">
            <div className="flex-1 min-w-[180px]">
              <label className="block text-xs font-semibold text-slate-600">
                Completed Month
              </label>
              <input
                type="month"
                value={manualMonth}
                onChange={(e) => setManualMonth(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-xs text-navy-900"
              />
            </div>
            <button
              type="button"
              disabled={isRunning || !manualMonth}
              onClick={() => void handleManualRun()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-navy-900 px-4 py-2.5 text-xs font-semibold text-white hover:bg-navy-800 disabled:bg-slate-400"
            >
              {isRunning ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Play className="h-3.5 w-3.5" />
              )}
              <span>Run Monthly Generation</span>
            </button>
          </div>
        </div>
      </div>

      {/* Job Execution History */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <h3 className="text-base font-semibold text-navy-900">
          Monthly Job Execution History
        </h3>
        {isLoading ? (
          <p className="mt-3 text-xs text-slate-500">Loading job history...</p>
        ) : jobs.length === 0 ? (
          <p className="mt-3 text-xs text-slate-500">
            No scheduled or manual jobs executed yet.
          </p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 uppercase tracking-wider text-slate-500">
                  <th className="py-2.5 pr-3">Month</th>
                  <th className="py-2.5 pr-3">Trigger</th>
                  <th className="py-2.5 pr-3">Job Status</th>
                  <th className="py-2.5 pr-3">Attempts</th>
                  <th className="py-2.5 pr-3">Report</th>
                  <th className="py-2.5 pr-3">QR</th>
                  <th className="py-2.5 pr-3">Completed (IST)</th>
                  <th className="py-2.5 pr-3">Error</th>
                  <th className="py-2.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {jobs.map((job) => (
                  <tr key={job.id}>
                    <td className="py-3 pr-3 font-semibold text-navy-900">
                      {job.scheduled_month}
                    </td>
                    <td className="py-3 pr-3 capitalize">{job.trigger_type}</td>
                    <td className="py-3 pr-3">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                          job.status === "completed"
                            ? "bg-emerald-100 text-emerald-800"
                            : job.status === "failed"
                              ? "bg-red-100 text-red-700"
                              : "bg-amber-100 text-amber-800"
                        }`}
                      >
                        {job.status}
                      </span>
                    </td>
                    <td className="py-3 pr-3">
                      {job.attempt_count}/{job.max_attempts}
                    </td>
                    <td className="py-3 pr-3">{job.report_status || "—"}</td>
                    <td className="py-3 pr-3">{job.qr_status || "—"}</td>
                    <td className="py-3 pr-3 text-slate-500">
                      {fmtIst(job.completed_at)}
                    </td>
                    <td className="py-3 pr-3 max-w-[180px] truncate text-red-600">
                      {job.last_error || "—"}
                    </td>
                    <td className="py-3 text-right">
                      {job.status !== "completed" && (
                        <button
                          type="button"
                          disabled={isRunning}
                          onClick={() => void handleRetry(job.id)}
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-[11px] font-semibold text-navy-900 hover:bg-slate-50"
                        >
                          <RefreshCw className="h-3 w-3" />
                          <span>Retry</span>
                        </button>
                      )}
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

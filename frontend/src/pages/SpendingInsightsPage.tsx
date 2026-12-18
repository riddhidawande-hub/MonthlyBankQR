import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Bot,
  BrainCircuit,
  Calendar,
  CheckCircle2,
  Loader2,
  Plus,
  Send,
  Sparkles,
  Trash2,
  TrendingUp,
  Wallet,
  X,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useAuth } from "../context/AuthContext";
import {
  applyCategorizerPredictions,
  askAssistantQuestion,
  createBudget,
  deleteBudget,
  dismissAnomalyAlert,
  fetchAnomalies,
  fetchAssistantHistory,
  fetchBudgets,
  fetchModelStatus,
  fetchObservations,
  fetchOverviewAnalytics,
  fetchRecommendations,
  fetchRecurringExpenses,
  fetchSpendingForecast,
  predictCategorySingle,
  runAnomalyDetectionApi,
  trainCategorizerModel,
} from "../lib/api";
import { OverviewAnalyticsResponse } from "../types/analytics";
import {
  AnomalyAlertItem,
  ModelStatusResponse,
  ObservationsResponse,
  PredictCategoryResponse,
} from "../types/insights";
import {
  AssistantHistoryItem,
  BudgetsOverviewResponse,
  RecommendationItem,
  RecurringExpensesResponse,
  SpendingForecastResponse,
} from "../types/stage7";
import { TRANSACTION_CATEGORIES } from "../types/transaction";

const SUGGESTED_QUESTIONS = [
  "How much did I spend this month?",
  "What are my recurring expenses?",
  "Compare this month to last month",
  "What is my spending forecast?",
  "How are my budgets doing?",
  "Which merchant did I spend the most on?",
];

export const SpendingInsightsPage: React.FC = () => {
  const { token } = useAuth();
  const [selectedMonth, setSelectedMonth] = useState<string>(() =>
    new Date().toISOString().slice(0, 7)
  );
  const [modelStatus, setModelStatus] = useState<ModelStatusResponse | null>(
    null
  );
  const [anomalies, setAnomalies] = useState<AnomalyAlertItem[]>([]);
  const [observations, setObservations] =
    useState<ObservationsResponse | null>(null);
  const [analytics, setAnalytics] = useState<OverviewAnalyticsResponse | null>(
    null
  );
  const [forecast, setForecast] = useState<SpendingForecastResponse | null>(
    null
  );
  const [budgets, setBudgets] = useState<BudgetsOverviewResponse | null>(null);
  const [recommendations, setRecommendations] = useState<RecommendationItem[]>(
    []
  );
  const [dismissedRecTitles, setDismissedRecTitles] = useState<string[]>([]);
  const [recurring, setRecurring] = useState<RecurringExpensesResponse | null>(null);
  const [chatHistory, setChatHistory] = useState<AssistantHistoryItem[]>([]);

  // Assistant state
  const [question, setQuestion] = useState("");
  const [allowExternalLlm, setAllowExternalLlm] = useState(false);
  const [isAsking, setIsAsking] = useState(false);

  // Budget form state
  const [budgetCat, setBudgetCat] = useState("Overall");
  const [budgetLimit, setBudgetLimit] = useState("");
  const [budgetThreshold, setBudgetThreshold] = useState("80");
  const [isSavingBudget, setIsSavingBudget] = useState(false);

  // ML state
  const [isTraining, setIsTraining] = useState(false);
  const [isDetecting, setIsDetecting] = useState(false);
  const [isApplying, setIsApplying] = useState(false);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [testDesc, setTestDesc] = useState("");
  const [testMerchant, setTestMerchant] = useState("");
  const [prediction, setPrediction] = useState<PredictCategoryResponse | null>(
    null
  );

  const loadAll = useCallback(async () => {
    if (!token) return;
    try {
      const [
        statusData,
        anomalyList,
        obsData,
        anaData,
        forecastData,
        budgetData,
        recData,
        historyData,
        recurringData,
      ] = await Promise.all([
        fetchModelStatus(token),
        fetchAnomalies(token),
        fetchObservations(token, selectedMonth),
        fetchOverviewAnalytics(token, selectedMonth),
        fetchSpendingForecast(token, selectedMonth),
        fetchBudgets(token, selectedMonth),
        fetchRecommendations(token, selectedMonth),
        fetchAssistantHistory(token),
        fetchRecurringExpenses(token),
      ]);
      setModelStatus(statusData);
      setAnomalies(anomalyList);
      setObservations(obsData);
      setAnalytics(anaData);
      setForecast(forecastData);
      setBudgets(budgetData);
      setRecommendations(recData.recommendations);
      setChatHistory(historyData);
      setRecurring(recurringData);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to load insights."
      );
    }
  }, [token, selectedMonth]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleAsk = async (promptText?: string) => {
    const q = (promptText ?? question).trim();
    if (!token || q.length < 2) return;
    setIsAsking(true);
    setErrorMsg(null);
    if (!promptText) setQuestion("");
    try {
      await askAssistantQuestion(token, q, selectedMonth, allowExternalLlm);
      const updated = await fetchAssistantHistory(token);
      setChatHistory(updated);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Assistant request failed."
      );
    } finally {
      setIsAsking(false);
    }
  };

  const handleCreateBudget = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !budgetLimit) return;
    setIsSavingBudget(true);
    setErrorMsg(null);
    try {
      await createBudget(token, {
        category: budgetCat,
        monthly_limit: budgetLimit,
        alert_threshold_pct: Number(budgetThreshold) || 80,
        month_year: selectedMonth,
      });
      setBudgetLimit("");
      await loadAll();
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to save budget."
      );
    } finally {
      setIsSavingBudget(false);
    }
  };

  const handleDeleteBudget = async (id: string) => {
    if (!token) return;
    await deleteBudget(token, id);
    await loadAll();
  };

  const handleTrain = async () => {
    if (!token) return;
    setIsTraining(true);
    setErrorMsg(null);
    try {
      const res = await trainCategorizerModel(token);
      setModelStatus(res);
      setActionMsg(res.message);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Training failed.");
    } finally {
      setIsTraining(false);
    }
  };

  const handleApplyPredictions = async () => {
    if (!token) return;
    setIsApplying(true);
    try {
      const res = await applyCategorizerPredictions(token);
      setActionMsg(
        `Evaluated ${res.total_evaluated} txns: updated ${res.updated_categories}, preserved ${res.preserved_locked} locked.`
      );
      await loadAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Apply failed.");
    } finally {
      setIsApplying(false);
    }
  };

  const handlePredictSingle = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !testDesc.trim()) return;
    const res = await predictCategorySingle(
      token,
      testDesc.trim(),
      testMerchant.trim() || undefined
    );
    setPrediction(res);
  };

  const handleDetectAnomalies = async () => {
    if (!token) return;
    setIsDetecting(true);
    try {
      const res = await runAnomalyDetectionApi(token, selectedMonth);
      setActionMsg(res.message);
      await loadAll();
    } finally {
      setIsDetecting(false);
    }
  };

  const handleDismiss = async (id: string) => {
    if (!token) return;
    await dismissAnomalyAlert(token, id);
    setAnomalies((prev) => prev.filter((a) => a.id !== id));
  };

  const fmt = (v: number | null | undefined) =>
    v === null || v === undefined
      ? "—"
      : `₹${v.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

  return (
    <div className="space-y-6">
      {/* Period Selector */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-200 bg-white px-5 py-4 shadow-xs">
        <div>
          <h2 className="text-sm font-semibold text-navy-900">
            AI Financial Assistant, Spending Forecasts & Budgets
          </h2>
          <p className="text-xs text-slate-500">
            All answers and predictions are grounded strictly in your
            authenticated PostgreSQL records.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Calendar className="h-4 w-4 text-navy-700" />
          <input
            type="month"
            value={selectedMonth}
            onChange={(e) => setSelectedMonth(e.target.value)}
            className="rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-medium text-navy-900"
          />
        </div>
      </div>

      {errorMsg && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700">
          {errorMsg}
        </div>
      )}
      {actionMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-800">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{actionMsg}</span>
        </div>
      )}

      {/* AI Financial Assistant Chat */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-3">
          <div className="flex items-center gap-2">
            <Bot className="h-5 w-5 text-navy-800" />
            <h3 className="text-base font-semibold text-navy-900">
              AI Financial Assistant
            </h3>
          </div>
          <label className="inline-flex items-center gap-2 text-xs text-slate-600">
            <input
              type="checkbox"
              checked={allowExternalLlm}
              onChange={(e) => setAllowExternalLlm(e.target.checked)}
            />
            <span>Allow optional external LLM phrasing (summary only)</span>
          </label>
        </div>

        <div className="mt-3 flex flex-wrap gap-2">
          {SUGGESTED_QUESTIONS.map((sq) => (
            <button
              key={sq}
              type="button"
              disabled={isAsking}
              onClick={() => void handleAsk(sq)}
              className="rounded-full border border-navy-200 bg-navy-50 px-3 py-1 text-[11px] font-medium text-navy-900 hover:bg-navy-100"
            >
              {sq}
            </button>
          ))}
        </div>

        <div className="mt-4 max-h-72 space-y-2.5 overflow-y-auto rounded-xl bg-slate-50 p-4">
          {chatHistory.length === 0 ? (
            <p className="text-xs text-slate-500">
              Ask a question about your monthly spending, savings, categories,
              merchants, forecasts, or budgets.
            </p>
          ) : (
            chatHistory.map((msg) => (
              <div
                key={msg.id}
                className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
              >
                <div
                  className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed ${
                    msg.role === "user"
                      ? "bg-navy-900 text-white"
                      : "border border-slate-200 bg-white text-navy-900"
                  }`}
                >
                  <p>{msg.content}</p>
                </div>
              </div>
            ))
          )}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void handleAsk();
          }}
          className="mt-3 flex gap-2"
        >
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask about spending, categories, comparisons, predictions, or budgets..."
            className="flex-1 rounded-xl border border-slate-200 px-3.5 py-2.5 text-xs focus:border-navy-700 focus:outline-none"
          />
          <button
            type="submit"
            disabled={isAsking || question.trim().length < 2}
            className="inline-flex items-center gap-1.5 rounded-xl bg-navy-900 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-800 disabled:bg-slate-400"
          >
            {isAsking ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Send className="h-3.5 w-3.5" />
            )}
            <span>Ask</span>
          </button>
        </form>
      </div>

      {/* Spending Forecast & Prediction Chart */}
      {forecast && (
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <TrendingUp className="h-5 w-5 text-navy-700" />
              <div>
                <h3 className="text-base font-semibold text-navy-900">
                  Spending Prediction Engine ({forecast.selected_month})
                </h3>
                <p className="text-xs text-slate-500">{forecast.message}</p>
              </div>
            </div>
            <span className="rounded-full bg-navy-50 px-3 py-1 text-xs font-semibold text-navy-900">
              {forecast.status} · {forecast.model_version}
            </span>
          </div>

          <div className="mt-4 grid gap-3 sm:grid-cols-4">
            <div className="rounded-xl bg-slate-50 p-3.5 text-xs">
              <p className="text-slate-500">Actual Spend (To Date)</p>
              <p className="mt-1 text-base font-bold text-navy-900">
                {fmt(forecast.actual_expenses)}
              </p>
            </div>
            <div className="rounded-xl bg-navy-50 p-3.5 text-xs">
              <p className="text-navy-700">Predicted Month-End</p>
              <p className="mt-1 text-base font-bold text-navy-900">
                {fmt(forecast.predicted_month_end_expenses)}
              </p>
            </div>
            <div className="rounded-xl bg-slate-50 p-3.5 text-xs">
              <p className="text-slate-500">Predicted Next Month</p>
              <p className="mt-1 text-base font-bold text-navy-900">
                {fmt(forecast.predicted_next_month_expenses)}
              </p>
              {forecast.next_month_confidence_interval && (
                <p className="mt-1 text-[11px] text-slate-500">
                  95% CI: {fmt(forecast.next_month_confidence_interval.lower)} –{" "}
                  {fmt(forecast.next_month_confidence_interval.upper)}
                </p>
              )}
            </div>
            <div className="rounded-xl bg-emerald-50 p-3.5 text-xs">
              <p className="text-emerald-700">Predicted Net Savings</p>
              <p className="mt-1 text-base font-bold text-emerald-800">
                {fmt(forecast.predicted_savings)}
              </p>
            </div>
          </div>

          {forecast.category_forecasts.length > 0 && (
            <div className="mt-5 h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={forecast.category_forecasts}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="category" stroke="#64748b" fontSize={11} />
                  <YAxis stroke="#64748b" fontSize={11} />
                  <Tooltip />
                  <Legend />
                  <Bar
                    dataKey="actual"
                    name="Actual (₹)"
                    fill="#0a192f"
                    radius={[4, 4, 0, 0]}
                  />
                  <Bar
                    dataKey="predicted"
                    name="Predicted (₹)"
                    fill="#4f77aa"
                    radius={[4, 4, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      )}

      {/* Monthly Budgets & Recommendations */}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
          <div className="flex items-center gap-2">
            <Wallet className="h-5 w-5 text-navy-700" />
            <h3 className="text-base font-semibold text-navy-900">
              Monthly Budgets ({selectedMonth})
            </h3>
          </div>

          <form
            onSubmit={(e) => void handleCreateBudget(e)}
            className="mt-4 flex flex-wrap gap-2"
          >
            <select
              value={budgetCat}
              onChange={(e) => setBudgetCat(e.target.value)}
              className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs"
            >
              <option value="Overall">Overall</option>
              {TRANSACTION_CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
            <input
              type="number"
              min="1"
              step="0.01"
              required
              value={budgetLimit}
              onChange={(e) => setBudgetLimit(e.target.value)}
              placeholder="Limit (₹)"
              className="w-28 rounded-xl border border-slate-200 px-3 py-2 text-xs"
            />
            <input
              type="number"
              min="10"
              max="100"
              value={budgetThreshold}
              onChange={(e) => setBudgetThreshold(e.target.value)}
              placeholder="Alert %"
              className="w-20 rounded-xl border border-slate-200 px-3 py-2 text-xs"
            />
            <button
              type="submit"
              disabled={isSavingBudget}
              className="inline-flex items-center gap-1 rounded-xl bg-navy-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-navy-800"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Set</span>
            </button>
          </form>

          <div className="mt-4 space-y-3">
            {!budgets || budgets.budgets.length === 0 ? (
              <p className="text-xs text-slate-500">
                No budgets configured for {selectedMonth}.
              </p>
            ) : (
              budgets.budgets.map((b) => (
                <div
                  key={b.id}
                  className="rounded-xl border border-slate-100 bg-slate-50 p-3.5 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-navy-900">
                      {b.category}
                    </span>
                    <div className="flex items-center gap-2">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                          b.status === "exceeded"
                            ? "bg-red-100 text-red-700"
                            : b.status === "approaching"
                              ? "bg-amber-100 text-amber-800"
                              : "bg-emerald-100 text-emerald-800"
                        }`}
                      >
                        {b.status} ({b.utilization_pct.toFixed(0)}%)
                      </span>
                      <button
                        type="button"
                        onClick={() => void handleDeleteBudget(b.id)}
                        className="text-slate-400 hover:text-red-600"
                        title="Delete budget"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                  <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-slate-200">
                    <div
                      className={`h-full ${
                        b.status === "exceeded"
                          ? "bg-red-600"
                          : b.status === "approaching"
                            ? "bg-amber-500"
                            : "bg-navy-900"
                      }`}
                      style={{
                        width: `${Math.min(100, b.utilization_pct)}%`,
                      }}
                    />
                  </div>
                  <p className="mt-1.5 text-[11px] text-slate-600">
                    Spent {fmt(b.actual_spent)} of {fmt(b.monthly_limit)} ·
                    Remaining {fmt(b.remaining)}
                  </p>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
          <div className="flex items-center gap-2">
            <Sparkles className="h-5 w-5 text-navy-700" />
            <h3 className="text-base font-semibold text-navy-900">
              Data-Based Recommendations & Observations
            </h3>
          </div>
          <div className="mt-4 space-y-2.5">
            {recommendations
              .filter((rec) => !dismissedRecTitles.includes(rec.title))
              .map((rec) => (
                <div
                  key={rec.title}
                  className="rounded-xl border border-navy-100 bg-navy-50/50 p-3 text-xs"
                >
                  <p className="font-semibold text-navy-900">{rec.title}</p>
                  <p className="mt-1 text-slate-700">{rec.detail}</p>
                  {rec.category && rec.suggested_limit && (
                    <div className="mt-2.5 flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() => {
                          if (!token) return;
                          void createBudget(token, {
                            category: rec.category!,
                            month_year: selectedMonth,
                            monthly_limit: String(rec.suggested_limit!),
                            alert_threshold_pct: 80,
                          }).then(() => {
                            setActionMsg(
                              `Accepted budget ₹${rec.suggested_limit!.toLocaleString()} for ${rec.category}.`
                            );
                            return loadAll();
                          });
                        }}
                        className="rounded-lg bg-navy-900 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-navy-800"
                      >
                        Accept Budget (₹{rec.suggested_limit.toLocaleString()})
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setBudgetCat(rec.category!);
                          setBudgetLimit(String(rec.suggested_limit!));
                        }}
                        className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-navy-900 hover:bg-slate-100"
                      >
                        Customize
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          setDismissedRecTitles((prev) => [...prev, rec.title])
                        }
                        className="rounded-lg border border-slate-200 px-2.5 py-1 text-[11px] text-slate-500 hover:bg-slate-100"
                      >
                        Dismiss
                      </button>
                    </div>
                  )}
                </div>
              ))}
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs">
              {recurring && recurring.recurring_expenses.length > 0 ? (
                <>
                  <p className="font-semibold text-navy-900">
                    Recurring Expenses ({recurring.count} detected · ~
                    {fmt(recurring.estimated_monthly_total)}/mo)
                  </p>
                  <ul className="mt-1.5 space-y-1 text-slate-700">
                    {recurring.recurring_expenses.slice(0, 5).map((r) => (
                      <li key={r.merchant} className="flex justify-between">
                        <span>
                          {r.merchant} ({r.distinct_months} mos)
                        </span>
                        <span className="font-semibold">{fmt(r.average_amount)}</span>
                      </li>
                    ))}
                  </ul>
                </>
              ) : (
                <>
                  <p className="font-semibold text-navy-900">
                    Recurring Expenses
                  </p>
                  <p className="mt-1 text-slate-600">
                    No recurring expenses detected yet. Recurring pattern
                    detection requires consistent merchant transactions across
                    multiple months.
                  </p>
                </>
              )}
            </div>
            {observations?.observations.map((obs) => (
              <div
                key={obs.title}
                className="rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs"
              >
                <p className="font-semibold text-navy-900">{obs.title}</p>
                <p className="mt-1 text-slate-600">{obs.detail}</p>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Stage 6 ML Categorizer & Anomaly Detection */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <BrainCircuit className="h-5 w-5 text-navy-700" />
            <div>
              <h3 className="text-base font-semibold text-navy-900">
                ML Categorization & Anomaly Detection
              </h3>
              <p className="text-xs text-slate-500">
                {modelStatus?.message || "Checking model status..."}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold text-navy-900">
              {modelStatus?.status || "Not Trained"} (v
              {modelStatus?.version ?? 0})
            </span>
            <button
              type="button"
              disabled={isTraining}
              onClick={() => void handleTrain()}
              className="rounded-xl bg-navy-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-navy-800"
            >
              {isTraining ? "Training..." : "Train Model"}
            </button>
            <button
              type="button"
              disabled={isApplying}
              onClick={() => void handleApplyPredictions()}
              className="rounded-xl border border-navy-200 bg-navy-50 px-3.5 py-2 text-xs font-semibold text-navy-900"
            >
              {isApplying ? "Applying..." : "Categorize Unlocked"}
            </button>
            <button
              type="button"
              disabled={isDetecting}
              onClick={() => void handleDetectAnomalies()}
              className="rounded-xl border border-amber-300 bg-amber-50 px-3.5 py-2 text-xs font-semibold text-amber-900"
            >
              {isDetecting ? "Scanning..." : "Detect Anomalies"}
            </button>
          </div>
        </div>

        <form
          onSubmit={(e) => void handlePredictSingle(e)}
          className="mt-4 flex flex-wrap items-end gap-3 border-t border-slate-100 pt-4"
        >
          <input
            type="text"
            value={testDesc}
            onChange={(e) => setTestDesc(e.target.value)}
            placeholder="Test categorization: e.g. UPI/SWIGGY/Lunch"
            className="flex-1 min-w-[200px] rounded-xl border border-slate-200 px-3 py-2 text-xs"
          />
          <input
            type="text"
            value={testMerchant}
            onChange={(e) => setTestMerchant(e.target.value)}
            placeholder="Merchant (optional)"
            className="w-40 rounded-xl border border-slate-200 px-3 py-2 text-xs"
          />
          <button
            type="submit"
            className="rounded-xl bg-navy-900 px-4 py-2 text-xs font-semibold text-white"
          >
            Predict
          </button>
          {prediction && (
            <span className="rounded-xl bg-navy-50 px-3 py-2 text-xs text-navy-900">
              <strong>{prediction.predicted_category}</strong> (
              {(prediction.confidence * 100).toFixed(0)}%)
            </span>
          )}
        </form>

        {anomalies.length > 0 && (
          <ul className="mt-4 space-y-2">
            {anomalies.map((a) => (
              <li
                key={a.id}
                className="flex items-start justify-between gap-2 rounded-xl border border-amber-200 bg-amber-50/60 p-3 text-xs"
              >
                <div className="flex items-start gap-2">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                  <div>
                    <p className="font-semibold text-navy-900">{a.title}</p>
                    <p className="text-slate-700">{a.summary}</p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => void handleDismiss(a.id)}
                  className="text-slate-400 hover:text-navy-900"
                >
                  <X className="h-4 w-4" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {analytics && (
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
          <h3 className="text-base font-semibold text-navy-900">
            6-Month Historical Spending Trend
          </h3>
          <div className="mt-4 h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={analytics.six_month_series}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="month" stroke="#64748b" fontSize={11} />
                <YAxis stroke="#64748b" fontSize={11} />
                <Tooltip />
                <Area
                  type="monotone"
                  dataKey="expense"
                  name="Expenses (₹)"
                  stroke="#0a192f"
                  strokeWidth={2}
                  fill="#0a192f"
                  fillOpacity={0.12}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}
    </div>
  );
};

import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  BarChart3,
  Bot,
  BrainCircuit,
  CheckCircle2,
  FlaskConical,
  Loader2,
  Play,
  ShieldAlert,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useAuth } from "../context/AuthContext";
import {
  AILabOverviewResponse,
  AnomalyLabResponse,
  AnomalyLabSample,
  CategorizerTestResponse,
  fetchAILabOverview,
  fetchForecastLab,
  fetchSyntheticBenchmark,
  ForecastLabResponse,
  SyntheticBenchmarkResponse,
  testAnomalyLab,
  testCategorizerLab,
  trainCategorizerModel,
} from "../lib/api";

interface AIModelLabPageProps {
  onBackToDashboard?: () => void;
}

const SAMPLE_TEST_CASES = [
  { label: "Zomato", description: "UPI/ZOMATO/Dinner Order", amount: "485" },
  { label: "Uber", description: "UPI/UBER/Airport Cab Ride", amount: "620" },
  { label: "Amazon", description: "POS/AMAZON/Electronics Purchase", amount: "2499" },
  { label: "Netflix", description: "NETFLIX/Monthly Streaming Plan", amount: "649" },
  { label: "College Fees", description: "UPI/UNIVERSITY/College Tuition Fees", amount: "25000" },
];

const DEFAULT_ANOMALY_SAMPLES: AnomalyLabSample[] = [
  { description: "UPI/SWIGGY/Lunch Order", category: "Food & Dining", amount: 320, day_of_month: 4, weekday: 1 },
  { description: "UPI/ZOMATO/Dinner", category: "Food & Dining", amount: 480, day_of_month: 7, weekday: 4 },
  { description: "UPI/UBER/Office Commute", category: "Transport", amount: 260, day_of_month: 10, weekday: 0 },
  { description: "POS/BIGBASKET/Groceries", category: "Food & Dining", amount: 1450, day_of_month: 12, weekday: 2 },
  { description: "UPI/AIRTEL/Mobile Bill", category: "Bills & Utilities", amount: 799, day_of_month: 15, weekday: 5 },
  { description: "NETFLIX/Monthly Plan", category: "Entertainment", amount: 649, day_of_month: 17, weekday: 1 },
  { description: "POS/STARBUCKS/Coffee", category: "Food & Dining", amount: 410, day_of_month: 19, weekday: 3 },
  { description: "UPI/APOLLO/Pharmacy", category: "Healthcare", amount: 620, day_of_month: 21, weekday: 4 },
  { description: "POS/ELECTRONICS/Large Purchase", category: "Shopping", amount: 48500, day_of_month: 24, weekday: 6 },
  { description: "NEFT/UNUSUAL/High Value Outflow", category: "Shopping", amount: 72000, day_of_month: 27, weekday: 2 },
];

export const AIModelLabPage: React.FC<AIModelLabPageProps> = ({ onBackToDashboard }) => {
  const { token } = useAuth();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [overview, setOverview] = useState<AILabOverviewResponse | null>(null);
  const [benchmarkData, setBenchmarkData] = useState<SyntheticBenchmarkResponse | null>(null);
  const [anomalyData, setAnomalyData] = useState<AnomalyLabResponse | null>(null);
  const [forecastMode, setForecastMode] = useState<"synthetic" | "user">("synthetic");
  const [forecastData, setForecastData] = useState<ForecastLabResponse | null>(null);

  const [testDesc, setTestDesc] = useState("UPI/ZOMATO/Dinner Order");
  const [testAmount, setTestAmount] = useState("485");
  const [catResult, setCatResult] = useState<CategorizerTestResponse | null>(null);
  const [testingCat, setTestingCat] = useState(false);

  const [trainingBusy, setTrainingBusy] = useState(false);
  const [trainNotice, setTrainNotice] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const [ov, bm, anom, fc] = await Promise.all([
        fetchAILabOverview(token),
        fetchSyntheticBenchmark(token),
        testAnomalyLab(token, DEFAULT_ANOMALY_SAMPLES),
        fetchForecastLab(token, forecastMode),
      ]);
      setOverview(ov);
      setBenchmarkData(bm);
      setAnomalyData(anom);
      setForecastData(fc);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load AI Model Lab.");
    } finally {
      setLoading(false);
    }
  }, [token, forecastMode]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleRunCategorizerTest = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (!token || !testDesc.trim()) return;
    setTestingCat(true);
    setError(null);
    try {
      const amtNum = testAmount ? Number(testAmount) : null;
      const res = await testCategorizerLab(token, {
        description: testDesc.trim(),
        amount: amtNum !== null && !Number.isNaN(amtNum) ? amtNum : null,
      });
      setCatResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Categorizer test failed.");
    } finally {
      setTestingCat(false);
    }
  };

  const handleTrainModel = async () => {
    if (!token) return;
    setTrainingBusy(true);
    setTrainNotice(null);
    setError(null);
    try {
      const res = await trainCategorizerModel(token);
      setTrainNotice(`${res.status}: ${res.message}`);
      const ov = await fetchAILabOverview(token);
      setOverview(ov);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Training request failed.");
    } finally {
      setTrainingBusy(false);
    }
  };

  const handleForecastModeChange = async (mode: "synthetic" | "user") => {
    setForecastMode(mode);
    if (!token) return;
    try {
      const fc = await fetchForecastLab(token, mode);
      setForecastData(fc);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load forecast comparison.");
    }
  };

  if (loading && !overview) {
    return (
      <div className="flex min-h-[320px] items-center justify-center rounded-2xl border border-slate-200 bg-white">
        <div className="flex items-center gap-3 text-sm font-medium text-navy-900">
          <Loader2 className="h-5 w-5 animate-spin" />
          <span>Loading AI Model Testing & Evaluation Lab...</span>
        </div>
      </div>
    );
  }

  const catModel = overview?.models.find((m) => m.id === "categorization");
  const userCatMetrics = catModel?.metrics as
    | {
        accuracy?: number;
        precision_weighted?: number;
        recall_weighted?: number;
        f1_weighted?: number;
        train_size?: number;
        test_size?: number;
      }
    | null
    | undefined;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-navy-900 text-white">
            <FlaskConical className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-lg font-bold text-navy-900">
              AI Model Testing & Evaluation Lab
            </h2>
            <p className="text-xs text-slate-500">
              Inspect model status, run isolated synthetic tests, review held-out evaluation metrics, and inspect improvement recommendations.
            </p>
          </div>
        </div>
        {onBackToDashboard && (
          <button
            type="button"
            onClick={onBackToDashboard}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-navy-900 hover:bg-slate-50"
          >
            <ArrowLeft className="h-4 w-4" />
            <span>Back to Dashboard</span>
          </button>
        )}
      </div>

      {error && (
        <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* PART 1: AI MODEL DASHBOARD */}
      <section className="space-y-3">
        <h3 className="text-sm font-bold uppercase tracking-wider text-slate-600">
          1. AI & ML Model Dashboard
        </h3>
        <div className="grid gap-4 md:grid-cols-2">
          {overview?.models.map((model) => {
            const isTrained =
              model.training_status === "Trained" ||
              model.training_status.startsWith("Active") ||
              model.training_status === "Ready";
            const badgeClass = isTrained && !model.uses_fallback
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : model.uses_fallback
                ? "border-amber-200 bg-amber-50 text-amber-800"
                : "border-slate-200 bg-slate-100 text-slate-700";

            return (
              <div
                key={model.id}
                className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-5 shadow-xs"
              >
                <div className="space-y-2.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2">
                      {model.id === "assistant" ? (
                        <Bot className="h-4 w-4 text-navy-800" />
                      ) : model.id === "forecasting" ? (
                        <TrendingUp className="h-4 w-4 text-navy-800" />
                      ) : model.id === "anomaly_detection" ? (
                        <ShieldAlert className="h-4 w-4 text-navy-800" />
                      ) : (
                        <BrainCircuit className="h-4 w-4 text-navy-800" />
                      )}
                      <h4 className="font-semibold text-navy-900">{model.name}</h4>
                    </div>
                    <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${badgeClass}`}>
                      {model.training_status}
                    </span>
                  </div>

                  <p className="text-xs text-slate-600">
                    <span className="font-semibold text-slate-800">Algorithm:</span> {model.algorithm}
                  </p>
                  <div className="grid grid-cols-3 gap-2 rounded-xl bg-slate-50 p-2.5 text-xs">
                    <div>
                      <span className="block text-[11px] text-slate-500">Version</span>
                      <span className="font-semibold text-navy-900">{model.version}</span>
                    </div>
                    <div>
                      <span className="block text-[11px] text-slate-500">Dataset Size</span>
                      <span className="font-semibold text-navy-900">{model.dataset_size}</span>
                    </div>
                    <div>
                      <span className="block text-[11px] text-slate-500">Last Trained</span>
                      <span className="font-semibold text-navy-900">
                        {model.last_trained_at ? model.last_trained_at.slice(0, 10) : "N/A"}
                      </span>
                    </div>
                  </div>
                </div>
                <p className="mt-3 border-t border-slate-100 pt-2.5 text-[11px] text-slate-500">
                  <span className="font-semibold text-slate-700">Limitations:</span> {model.limitations}
                </p>
              </div>
            );
          })}
        </div>
      </section>

      {/* PART 2 & PART 3: CATEGORIZATION TESTER & MODEL TRAINING */}
      <section className="grid gap-6 lg:grid-cols-3">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs lg:col-span-2">
          <h3 className="text-sm font-bold uppercase tracking-wider text-slate-600">
            2. Transaction Categorization Tester
          </h3>
          <p className="mt-1 text-xs text-slate-500">
            Test any transaction description and amount. Model confidence is shown only when a trained ML model is active; otherwise rule-based fallback is clearly indicated.
          </p>

          <div className="mt-3 flex flex-wrap gap-2">
            {SAMPLE_TEST_CASES.map((s) => (
              <button
                key={s.label}
                type="button"
                onClick={() => {
                  setTestDesc(s.description);
                  setTestAmount(s.amount);
                }}
                className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-navy-900 hover:bg-slate-100"
              >
                Sample: {s.label}
              </button>
            ))}
          </div>

          <form onSubmit={(e) => void handleRunCategorizerTest(e)} className="mt-4 grid gap-3 sm:grid-cols-4">
            <input
              type="text"
              value={testDesc}
              onChange={(e) => setTestDesc(e.target.value)}
              placeholder="Transaction description"
              className="rounded-xl border border-slate-300 px-3 py-2 text-sm sm:col-span-2"
              required
            />
            <input
              type="number"
              min="0"
              step="0.01"
              value={testAmount}
              onChange={(e) => setTestAmount(e.target.value)}
              placeholder="Amount (₹)"
              className="rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              disabled={testingCat}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-navy-900 px-4 py-2 text-sm font-semibold text-white hover:bg-navy-800 disabled:opacity-60"
            >
              {testingCat ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
              <span>Predict</span>
            </button>
          </form>

          {catResult && (
            <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="text-xs text-slate-500">Predicted Category</span>
                  <p className="text-base font-bold text-navy-900">{catResult.predicted_category}</p>
                </div>
                <div className="text-right">
                  <span className="text-xs text-slate-500">Actual Model Confidence</span>
                  <p className="font-semibold text-navy-900">
                    {catResult.model_confidence !== null
                      ? `${(catResult.model_confidence * 100).toFixed(1)}%`
                      : "N/A (Untrained — Rule-Based Fallback)"}
                  </p>
                </div>
                <span
                  className={`rounded-full px-2.5 py-1 text-xs font-semibold ${
                    catResult.fallback_used
                      ? "bg-amber-100 text-amber-800"
                      : "bg-emerald-100 text-emerald-800"
                  }`}
                >
                  {catResult.fallback_used ? "Rule-Based Fallback Used" : "ML Model Used"}
                </span>
              </div>
              {catResult.alternatives.length > 0 && (
                <div className="mt-3 border-t border-slate-200 pt-2.5 text-xs text-slate-600">
                  <span className="font-semibold text-slate-700">Alternative Predictions: </span>
                  {catResult.alternatives
                    .map((a) => `${a.category} (${(a.confidence * 100).toFixed(1)}%)`)
                    .join(" · ")}
                </div>
              )}
            </div>
          )}
        </div>

        <div className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="space-y-3">
            <h3 className="text-sm font-bold uppercase tracking-wider text-slate-600">
              3. Model Training (Secure API)
            </h3>
            <p className="text-xs text-slate-600">
              Minimum requirements: <strong>{overview?.training_requirements.min_labeled_transactions ?? 15} labeled transactions</strong> across at least{" "}
              <strong>{overview?.training_requirements.min_distinct_categories ?? 2} categories</strong>.
            </p>
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-[11px] text-amber-900">
              Use a dedicated demo/test account for synthetic experiments. Never mix synthetic transactions with real financial records. Manually locked categories (<code>is_category_locked</code>) are always preserved.
            </div>
            {trainNotice && (
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-2.5 text-xs text-navy-900">
                {trainNotice}
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={() => void handleTrainModel()}
            disabled={trainingBusy}
            className="mt-4 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-xs font-semibold text-white hover:bg-navy-800 disabled:opacity-60"
          >
            {trainingBusy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
            <span>Train User Model via /insights/train</span>
          </button>
        </div>
      </section>

      {/* PART 4: MODEL EVALUATION (USER + SYNTHETIC BENCHMARK) */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-bold uppercase tracking-wider text-slate-600">
              4. Model Evaluation (Stratified Split & Data Leakage Check)
            </h3>
            <p className="text-xs text-slate-500">
              Synthetic benchmark metrics are computed strictly on held-out synthetic test samples and are never presented as real-user production accuracy.
            </p>
          </div>
          {benchmarkData && (
            <span className="rounded-full border border-indigo-200 bg-indigo-50 px-3 py-1 text-xs font-semibold text-indigo-800">
              Synthetic Benchmark · Leakage Overlap: {benchmarkData.benchmark.data_leakage_overlap_count}
            </span>
          )}
        </div>

        {userCatMetrics && userCatMetrics.accuracy !== undefined && (
          <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-4 text-xs">
            <p className="font-semibold text-emerald-900">
              Authenticated User Model Evaluation ({catModel?.version})
            </p>
            <p className="mt-1 text-emerald-800">
              Accuracy: {(userCatMetrics.accuracy * 100).toFixed(1)}% · Precision:{" "}
              {((userCatMetrics.precision_weighted ?? 0) * 100).toFixed(1)}% · Recall:{" "}
              {((userCatMetrics.recall_weighted ?? 0) * 100).toFixed(1)}% · F1:{" "}
              {((userCatMetrics.f1_weighted ?? 0) * 100).toFixed(1)}% (Train {userCatMetrics.train_size} / Test{" "}
              {userCatMetrics.test_size})
            </p>
          </div>
        )}

        {benchmarkData && (
          <>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-6">
              <div className="rounded-xl bg-slate-50 p-3">
                <span className="text-[11px] text-slate-500">Synthetic Accuracy</span>
                <p className="text-base font-bold text-navy-900">
                  {(benchmarkData.benchmark.accuracy * 100).toFixed(2)}%
                </p>
              </div>
              <div className="rounded-xl bg-slate-50 p-3">
                <span className="text-[11px] text-slate-500">Precision (W)</span>
                <p className="text-base font-bold text-navy-900">
                  {(benchmarkData.benchmark.precision_weighted * 100).toFixed(2)}%
                </p>
              </div>
              <div className="rounded-xl bg-slate-50 p-3">
                <span className="text-[11px] text-slate-500">Recall (W)</span>
                <p className="text-base font-bold text-navy-900">
                  {(benchmarkData.benchmark.recall_weighted * 100).toFixed(2)}%
                </p>
              </div>
              <div className="rounded-xl bg-slate-50 p-3">
                <span className="text-[11px] text-slate-500">F1-Score (W)</span>
                <p className="text-base font-bold text-navy-900">
                  {(benchmarkData.benchmark.f1_weighted * 100).toFixed(2)}%
                </p>
              </div>
              <div className="rounded-xl bg-slate-50 p-3">
                <span className="text-[11px] text-slate-500">Train Samples</span>
                <p className="text-base font-bold text-navy-900">
                  {benchmarkData.benchmark.train_size}
                </p>
              </div>
              <div className="rounded-xl bg-slate-50 p-3">
                <span className="text-[11px] text-slate-500">Test Samples</span>
                <p className="text-base font-bold text-navy-900">
                  {benchmarkData.benchmark.test_size}
                </p>
              </div>
            </div>

            <div className="overflow-x-auto">
              <p className="mb-2 text-xs font-semibold text-slate-700">
                Confusion Matrix (13 Categories · Held-Out Synthetic Test Set)
              </p>
              <table className="min-w-full border-collapse text-[11px]">
                <thead>
                  <tr>
                    <th className="border border-slate-200 bg-slate-50 px-2 py-1 text-left">Actual \ Pred</th>
                    {benchmarkData.benchmark.confusion_matrix.labels.map((lbl) => (
                      <th key={lbl} className="border border-slate-200 bg-slate-50 px-1.5 py-1 text-center">
                        {lbl.split(" ")[0]}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {benchmarkData.benchmark.confusion_matrix.labels.map((rowLbl, rIdx) => (
                    <tr key={rowLbl}>
                      <td className="border border-slate-200 bg-slate-50 px-2 py-1 font-medium text-navy-900">
                        {rowLbl}
                      </td>
                      {benchmarkData.benchmark.confusion_matrix.matrix[rIdx].map((val, cIdx) => (
                        <td
                          key={cIdx}
                          className={`border border-slate-200 px-1.5 py-1 text-center ${
                            rIdx === cIdx && val > 0
                              ? "bg-emerald-50 font-bold text-emerald-800"
                              : val > 0
                                ? "bg-rose-50 font-semibold text-rose-700"
                                : "text-slate-400"
                          }`}
                        >
                          {val}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>

      {/* PART 5: ANOMALY DETECTION TESTER */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-bold uppercase tracking-wider text-slate-600">
              5. Anomaly Detection Tester (In-Memory Synthetic Samples)
            </h3>
            <p className="text-xs text-slate-500">
              {anomalyData?.fraud_disclaimer ?? "Anomaly flags indicate statistical outliers only, not confirmed fraud."}
            </p>
          </div>
          {anomalyData && (
            <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold text-navy-900">
              Flagged {anomalyData.flagged_count} / {anomalyData.sample_count}
            </span>
          )}
        </div>

        <div className="overflow-x-auto">
          <table className="min-w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-slate-500">
                <th className="py-2 pr-3">Description</th>
                <th className="py-2 pr-3">Category</th>
                <th className="py-2 pr-3 text-right">Amount (₹)</th>
                <th className="py-2 pr-3 text-right">IForest Score</th>
                <th className="py-2 pr-3">Status</th>
                <th className="py-2">Reasons</th>
              </tr>
            </thead>
            <tbody>
              {anomalyData?.results.map((row, idx) => (
                <tr key={idx} className="border-b border-slate-100">
                  <td className="py-2 pr-3 font-medium text-navy-900">{row.description}</td>
                  <td className="py-2 pr-3 text-slate-600">{row.category}</td>
                  <td className="py-2 pr-3 text-right font-semibold">{row.amount.toLocaleString()}</td>
                  <td className="py-2 pr-3 text-right font-mono">
                    {row.iforest_score !== null ? row.iforest_score.toFixed(4) : "N/A"}
                  </td>
                  <td className="py-2 pr-3">
                    <span
                      className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                        row.combined_flagged
                          ? "bg-amber-100 text-amber-800"
                          : "bg-emerald-50 text-emerald-700"
                      }`}
                    >
                      {row.combined_flagged ? "Outlier Flagged" : "Normal"}
                    </span>
                  </td>
                  <td className="py-2 text-slate-500">
                    {row.reasons.length ? row.reasons.join("; ") : "Within baseline"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* PART 6: FORECAST TESTER */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-bold uppercase tracking-wider text-slate-600">
              6. Forecast Model Comparison & Backtest
            </h3>
            <p className="text-xs text-slate-500">{forecastData?.disclaimer}</p>
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => void handleForecastModeChange("synthetic")}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                forecastMode === "synthetic"
                  ? "bg-navy-900 text-white"
                  : "border border-slate-200 bg-white text-navy-900"
              }`}
            >
              Synthetic 8-Month Series
            </button>
            <button
              type="button"
              onClick={() => void handleForecastModeChange("user")}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                forecastMode === "user"
                  ? "bg-navy-900 text-white"
                  : "border border-slate-200 bg-white text-navy-900"
              }`}
            >
              My Historical Months
            </button>
          </div>
        </div>

        {forecastData && forecastData.comparison_series.length > 0 ? (
          <>
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={forecastData.comparison_series}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="month" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Line type="monotone" dataKey="actual" name="Actual" stroke="#0f172a" strokeWidth={2.5} />
                  <Line type="monotone" dataKey="moving_average" name="Moving Avg" stroke="#2563eb" strokeDasharray="4 4" />
                  <Line type="monotone" dataKey="exponential_smoothing" name="Exp Smoothing" stroke="#059669" />
                  <Line type="monotone" dataKey="linear_regression" name="Linear Reg" stroke="#d97706" />
                </LineChart>
              </ResponsiveContainer>
            </div>

            {forecastData.evaluation.evaluated ? (
              <div className="grid gap-3 sm:grid-cols-3">
                {Object.entries(forecastData.evaluation.methods).map(([name, m]) => (
                  <div key={name} className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold capitalize text-navy-900">
                        {name.replace("_", " ")}
                      </span>
                      {forecastData.evaluation.best_method === name && (
                        <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-bold text-emerald-800">
                          Best MAE
                        </span>
                      )}
                    </div>
                    <p className="mt-1 text-slate-600">
                      MAE: ₹{m.mae.toLocaleString()} · RMSE: ₹{m.rmse.toLocaleString()} · MAPE:{" "}
                      {m.mape_pct !== null ? `${m.mape_pct}%` : "N/A"}
                    </p>
                  </div>
                ))}
              </div>
            ) : (
              <p className="rounded-xl bg-slate-50 p-3 text-xs text-slate-600">
                {forecastData.evaluation.message}
              </p>
            )}
          </>
        ) : (
          <p className="rounded-xl bg-slate-50 p-3 text-xs text-slate-600">
            Not enough historical months in this account yet. Switch to &quot;Synthetic 8-Month Series&quot; to inspect method comparison.
          </p>
        )}
      </section>

      {/* PART 7: IMPROVEMENT REPORT */}
      {benchmarkData && (
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs space-y-3">
          <div className="flex items-center gap-2">
            <BarChart3 className="h-4 w-4 text-navy-900" />
            <h3 className="text-sm font-bold uppercase tracking-wider text-slate-600">
              7. Improvement Report & Error Analysis
            </h3>
          </div>
          <p className="text-xs text-slate-500">{benchmarkData.improvement_report.note}</p>

          {benchmarkData.improvement_report.weak_categories.length > 0 && (
            <div>
              <p className="mb-1.5 text-xs font-semibold text-slate-700">
                Weak Categories (F1 or Recall &lt; 0.60 on Held-Out Synthetic Split)
              </p>
              <div className="flex flex-wrap gap-2">
                {benchmarkData.improvement_report.weak_categories.map((wc) => (
                  <span
                    key={wc.category}
                    className="rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1 text-xs text-rose-800"
                  >
                    {wc.category}: F1={(wc.f1_score * 100).toFixed(0)}%, Recall={(wc.recall * 100).toFixed(0)}%
                  </span>
                ))}
              </div>
            </div>
          )}

          <div className="grid gap-3 md:grid-cols-3">
            {benchmarkData.improvement_report.recommendations.map((rec) => (
              <div key={rec.area} className="rounded-xl border border-slate-200 bg-slate-50 p-3.5 text-xs">
                <div className="flex items-center gap-1.5 font-semibold text-navy-900">
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                  <span>{rec.area}</span>
                </div>
                <p className="mt-1.5 text-slate-700">{rec.recommendation}</p>
                <p className="mt-1.5 text-[11px] text-slate-500">Evidence: {rec.evidence}</p>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
};

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  ArrowDownRight,
  ArrowUpRight,
  Calendar,
  Eye,
  Landmark,
  Pencil,
  PiggyBank,
  RotateCcw,
  Search,
  Trash2,
  TrendingUp,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { StatCard } from "../components/common/StatCard";
import { TransactionDetailsModal } from "../components/transactions/TransactionDetailsModal";
import { TransactionEditModal } from "../components/transactions/TransactionEditModal";
import { useAuth } from "../context/AuthContext";
import {
  createSavingsGoal,
  deleteSavingsGoal,
  fetchOverviewAnalytics,
  fetchPaymentSources,
  fetchRecommendations,
  fetchRecurringExpenses,
  fetchSavingsGoals,
  fetchSpendingForecast,
  fetchTransactions,
  restoreTransaction,
  SavingsGoalItem,
  softDeleteTransaction,
  updateSavingsGoal,
  updateTransaction,
} from "../lib/api";
import { OverviewAnalyticsResponse } from "../types/analytics";
import {
  RecommendationItem,
  RecurringExpensesResponse,
  SpendingForecastResponse,
} from "../types/stage7";
import {
  PaymentSourceItem,
  TRANSACTION_CATEGORIES,
  TransactionItem,
  TransactionUpdatePayload,
} from "../types/transaction";

const CHART_COLORS = [
  "#0a192f",
  "#1b365d",
  "#254b80",
  "#4f77aa",
  "#64748b",
  "#94a3b8",
];

function formatINR(value: number | string | null | undefined): string {
  if (value === null || value === undefined) return "Unavailable";
  return `₹${Number(value).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function formatPct(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toFixed(1)}%`;
}

export const OverviewPage: React.FC = () => {
  const { token } = useAuth();
  const historyRef = useRef<HTMLDivElement | null>(null);

  const [selectedMonth, setSelectedMonth] = useState<string>(() =>
    new Date().toISOString().slice(0, 7)
  );
  const [analyticsDateFrom, setAnalyticsDateFrom] = useState("");
  const [analyticsDateTo, setAnalyticsDateTo] = useState("");
  const [analyticsCategory, setAnalyticsCategory] = useState("");
  const [analyticsSource, setAnalyticsSource] = useState("");
  const [analytics, setAnalytics] = useState<OverviewAnalyticsResponse | null>(
    null
  );
  const [analyticsLoading, setAnalyticsLoading] = useState(true);
  const [analyticsError, setAnalyticsError] = useState<string | null>(null);

  // Stage 18: Savings Goals & Smart Insights
  const [goals, setGoals] = useState<SavingsGoalItem[]>([]);
  const [goalTitle, setGoalTitle] = useState("");
  const [goalTarget, setGoalTarget] = useState("");
  const [goalSaved, setGoalSaved] = useState("0");
  const [goalDate, setGoalDate] = useState("");
  const [goalBusy, setGoalBusy] = useState(false);
  const [recurringSummary, setRecurringSummary] = useState<RecurringExpensesResponse | null>(null);
  const [forecastSummary, setForecastSummary] = useState<SpendingForecastResponse | null>(null);
  const [recsSummary, setRecsSummary] = useState<RecommendationItem[]>([]);

  // Full transaction history state
  const [transactions, setTransactions] = useState<TransactionItem[]>([]);
  const [paymentSources, setPaymentSources] = useState<PaymentSourceItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [search, setSearch] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [txnType, setTxnType] = useState<"" | "debit" | "credit">("");
  const [category, setCategory] = useState("");
  const [paymentSourceId, setPaymentSourceId] = useState("");
  const [nature, setNature] = useState("");
  const [includeDeleted, setIncludeDeleted] = useState(false);
  const [sortBy, setSortBy] = useState<"date" | "amount">("date");
  const [sortOrder, setSortOrder] = useState<"asc" | "desc">("desc");

  const [editingTxn, setEditingTxn] = useState<TransactionItem | null>(null);
  const [detailsTxn, setDetailsTxn] = useState<TransactionItem | null>(null);

  const loadAnalytics = useCallback(async () => {
    if (!token) return;
    setAnalyticsLoading(true);
    setAnalyticsError(null);
    try {
      const [data, goalList, recExp, fcData, recData] = await Promise.all([
        fetchOverviewAnalytics(token, selectedMonth, {
          date_from: analyticsDateFrom || undefined,
          date_to: analyticsDateTo || undefined,
          category: analyticsCategory || undefined,
          source_origin: analyticsSource || undefined,
        }),
        fetchSavingsGoals(token),
        fetchRecurringExpenses(token),
        fetchSpendingForecast(token, selectedMonth),
        fetchRecommendations(token, selectedMonth),
      ]);
      setAnalytics(data);
      setGoals(goalList);
      setRecurringSummary(recExp);
      setForecastSummary(fcData);
      setRecsSummary(recData.recommendations);
    } catch (err) {
      setAnalyticsError(
        err instanceof Error ? err.message : "Failed to load analytics."
      );
    } finally {
      setAnalyticsLoading(false);
    }
  }, [token, selectedMonth, analyticsDateFrom, analyticsDateTo, analyticsCategory, analyticsSource]);

  const loadHistory = useCallback(async () => {
    if (!token) return;
    try {
      const [listData, sources] = await Promise.all([
        fetchTransactions(token, {
          search,
          date_from: dateFrom,
          date_to: dateTo,
          transaction_type: txnType,
          category,
          payment_source_id: paymentSourceId,
          transaction_nature: nature,
          include_deleted: includeDeleted,
          sort_by: sortBy,
          sort_order: sortOrder,
          page,
          page_size: 10,
        }),
        fetchPaymentSources(token),
      ]);
      setTransactions(listData.items);
      setTotal(listData.total);
      setTotalPages(listData.total_pages);
      setPaymentSources(sources);
    } catch {
      // Handled gracefully
    }
  }, [
    token,
    search,
    dateFrom,
    dateTo,
    txnType,
    category,
    paymentSourceId,
    nature,
    includeDeleted,
    sortBy,
    sortOrder,
    page,
  ]);

  useEffect(() => {
    void loadAnalytics();
  }, [loadAnalytics]);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  const refreshAll = async () => {
    await Promise.all([loadAnalytics(), loadHistory()]);
  };

  const handleSaveEdit = async (
    id: string,
    payload: TransactionUpdatePayload
  ) => {
    if (!token) return;
    await updateTransaction(token, id, payload);
    await refreshAll();
  };

  const handleSoftDelete = async (id: string) => {
    if (!token) return;
    await softDeleteTransaction(token, id);
    await refreshAll();
  };

  const handleRestore = async (id: string) => {
    if (!token) return;
    await restoreTransaction(token, id);
    await refreshAll();
  };

  const scrollToHistory = () => {
    historyRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  const s = analytics?.summary;
  const cmp = analytics?.comparison;
  const elapsed = analytics?.elapsed_comparison;

  return (
    <div className="space-y-6">
      {/* Month Selector Bar */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-200 bg-white px-5 py-4 shadow-xs">
        <div>
          <h2 className="text-sm font-semibold text-navy-900">
            Financial Analytics Period
          </h2>
          <p className="text-xs text-slate-500">
            {analytics?.is_incomplete_month
              ? `Current incomplete month (comparing ${analytics.elapsed_days} elapsed days vs ${analytics.previous_month})`
              : `Comparing ${analytics?.selected_month ?? selectedMonth} vs ${analytics?.previous_month ?? "previous month"}`}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Calendar className="h-4 w-4 text-navy-700" />
          <input
            type="month"
            value={selectedMonth}
            onChange={(e) => setSelectedMonth(e.target.value)}
            aria-label="Select analytics month"
            className="rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-medium text-navy-900 focus:border-navy-700 focus:outline-none"
          />
          <input
            type="date"
            value={analyticsDateFrom}
            onChange={(e) => setAnalyticsDateFrom(e.target.value)}
            aria-label="Filter from date"
            className="rounded-xl border border-slate-200 px-2.5 py-1.5 text-xs text-slate-700"
          />
          <input
            type="date"
            value={analyticsDateTo}
            onChange={(e) => setAnalyticsDateTo(e.target.value)}
            aria-label="Filter to date"
            className="rounded-xl border border-slate-200 px-2.5 py-1.5 text-xs text-slate-700"
          />
          <select
            value={analyticsCategory}
            onChange={(e) => setAnalyticsCategory(e.target.value)}
            aria-label="Filter analytics by category"
            className="rounded-xl border border-slate-200 px-2.5 py-1.5 text-xs text-slate-700"
          >
            <option value="">All Categories</option>
            {TRANSACTION_CATEGORIES.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
          <select
            value={analyticsSource}
            onChange={(e) => setAnalyticsSource(e.target.value)}
            aria-label="Filter analytics by source"
            className="rounded-xl border border-slate-200 px-2.5 py-1.5 text-xs text-slate-700"
          >
            <option value="">All Sources</option>
            <option value="statement_upload">Bank Statement</option>
            <option value="phonepe_export">PhonePe Export</option>
            <option value="gpay_export">Google Pay Export</option>
            <option value="aa_bank_sync">AA Bank Sync</option>
            <option value="manual">Manual Entry</option>
          </select>
        </div>
      </div>

      {analyticsError && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{analyticsError}</span>
        </div>
      )}

      {/* Loading Skeletons or Summary Cards */}
      {analyticsLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {[1, 2, 3, 4].map((n) => (
            <div
              key={n}
              className="h-28 animate-pulse rounded-2xl border border-slate-200 bg-white p-5"
            >
              <div className="h-3 w-24 rounded bg-slate-200" />
              <div className="mt-4 h-6 w-32 rounded bg-slate-200" />
              <div className="mt-2 h-3 w-28 rounded bg-slate-100" />
            </div>
          ))}
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard
            title="Monthly Income"
            value={formatINR(s?.total_income)}
            subtitle={`MoM: ${formatPct(cmp?.income_change_pct)} · Excl. transfers`}
            icon={<ArrowUpRight className="h-5 w-5" />}
            accent="emerald"
          />
          <StatCard
            title="Monthly Expenditure"
            value={formatINR(s?.total_expenses)}
            subtitle={`MoM: ${formatPct(cmp?.expense_change_pct)} · Net of ${formatINR(s?.refunds_total)} refunds`}
            icon={<ArrowDownRight className="h-5 w-5" />}
            accent="navy"
          />
          <StatCard
            title="Net Savings"
            value={formatINR(s?.net_savings)}
            subtitle={
              s?.savings_percentage !== null && s?.savings_percentage !== undefined
                ? `Savings rate: ${s.savings_percentage.toFixed(1)}%`
                : "Savings rate: — (zero income)"
            }
            icon={<PiggyBank className="h-5 w-5" />}
            accent="emerald"
          />
          <StatCard
            title="Closing Balance"
            value={formatINR(s?.closing_balance)}
            subtitle={`${s?.transaction_count ?? 0} active txns · Top: ${s?.highest_expense_category ?? "None"}`}
            icon={<Landmark className="h-5 w-5" />}
            accent="slate"
          />
        </div>
      )}

      {/* Month Comparison & Debit/Credit Summary */}
      {analytics && (
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs lg:col-span-2">
            <h3 className="text-base font-semibold text-navy-900">
              Month-over-Month & Elapsed Period Comparison
            </h3>
            <p className="text-xs text-slate-500">
              {analytics.selected_month} vs {analytics.previous_month}
            </p>
            <div className="mt-4 grid gap-3 sm:grid-cols-3">
              <div className="rounded-xl bg-slate-50 p-3.5 text-xs">
                <p className="font-semibold text-slate-500">Previous Income</p>
                <p className="mt-1 text-base font-bold text-navy-900">
                  {formatINR(cmp?.previous_income)}
                </p>
                <p className="mt-1 text-[11px] text-slate-500">
                  First {elapsed?.elapsed_days}d:{" "}
                  {formatINR(elapsed?.current_income)} vs{" "}
                  {formatINR(elapsed?.previous_income)}
                </p>
              </div>
              <div className="rounded-xl bg-slate-50 p-3.5 text-xs">
                <p className="font-semibold text-slate-500">Previous Expense</p>
                <p className="mt-1 text-base font-bold text-navy-900">
                  {formatINR(cmp?.previous_expenses)}
                </p>
                <p className="mt-1 text-[11px] text-slate-500">
                  First {elapsed?.elapsed_days}d:{" "}
                  {formatINR(elapsed?.current_expenses)} vs{" "}
                  {formatINR(elapsed?.previous_expenses)}
                </p>
              </div>
              <div className="rounded-xl bg-slate-50 p-3.5 text-xs">
                <p className="font-semibold text-slate-500">Debit vs Credit</p>
                <p className="mt-1 text-sm font-bold text-navy-900">
                  Dr {formatINR(analytics.debit_vs_credit.debit_total)} (
                  {analytics.debit_vs_credit.debit_count})
                </p>
                <p className="mt-0.5 text-sm font-bold text-emerald-700">
                  Cr {formatINR(analytics.debit_vs_credit.credit_total)} (
                  {analytics.debit_vs_credit.credit_count})
                </p>
              </div>
            </div>

            {cmp && cmp.category_differences.length > 0 && (
              <div className="mt-4 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 text-slate-500">
                      <th className="py-2 pr-3">Category</th>
                      <th className="py-2 pr-3">Current</th>
                      <th className="py-2 pr-3">Previous</th>
                      <th className="py-2">Change</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {cmp.category_differences.slice(0, 5).map((diff) => (
                      <tr key={diff.category}>
                        <td className="py-2 pr-3 font-medium text-navy-900">
                          {diff.category}
                        </td>
                        <td className="py-2 pr-3">{formatINR(diff.current)}</td>
                        <td className="py-2 pr-3">{formatINR(diff.previous)}</td>
                        <td
                          className={`py-2 font-semibold ${
                            diff.difference > 0
                              ? "text-amber-700"
                              : "text-emerald-700"
                          }`}
                        >
                          {diff.difference > 0 ? "+" : ""}
                          {formatINR(diff.difference)} (
                          {formatPct(diff.change_pct)})
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Top Merchants */}
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <h3 className="text-base font-semibold text-navy-900">
              Merchant-Wise Spending
            </h3>
            <p className="text-xs text-slate-500">
              Top outflow counterparties in {analytics.selected_month}
            </p>
            {analytics.merchant_breakdown.length === 0 ? (
              <p className="mt-6 text-xs text-slate-500">
                No merchant spending recorded for this month.
              </p>
            ) : (
              <ul className="mt-4 space-y-2.5 text-xs">
                {analytics.merchant_breakdown.map((m) => (
                  <li
                    key={m.merchant}
                    className="flex items-center justify-between border-b border-slate-100 pb-2"
                  >
                    <span className="truncate pr-3 font-medium text-navy-900">
                      {m.merchant}
                    </span>
                    <span className="font-semibold text-slate-700">
                      {formatINR(m.total)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}

      {/* 4 Recharts Visualizations */}
      {analytics && (
        <div className="grid gap-6 lg:grid-cols-2">
          {/* 1. Monthly Income vs Expense Bar Chart */}
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <h3 className="text-base font-semibold text-navy-900">
              Monthly Income vs. Expense
            </h3>
            <p className="text-xs text-slate-500">6-month bar comparison</p>
            <div className="mt-4 h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={analytics.six_month_series}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="month" stroke="#64748b" fontSize={11} />
                  <YAxis stroke="#64748b" fontSize={11} />
                  <Tooltip />
                  <Legend />
                  <Bar
                    dataKey="income"
                    name="Income (₹)"
                    fill="#0a192f"
                    radius={[4, 4, 0, 0]}
                  />
                  <Bar
                    dataKey="expense"
                    name="Expense (₹)"
                    fill="#4f77aa"
                    radius={[4, 4, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* 2. Category Expense Donut Chart */}
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <h3 className="text-base font-semibold text-navy-900">
              Category Expense Distribution
            </h3>
            <p className="text-xs text-slate-500">
              {analytics.selected_month} breakdown
            </p>
            {analytics.category_breakdown.length > 0 ? (
              <div className="mt-4 h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={analytics.category_breakdown}
                      dataKey="total"
                      nameKey="category"
                      innerRadius={52}
                      outerRadius={84}
                      paddingAngle={3}
                    >
                      {analytics.category_breakdown.map((entry, idx) => (
                        <Cell
                          key={entry.category}
                          fill={CHART_COLORS[idx % CHART_COLORS.length]}
                        />
                      ))}
                    </Pie>
                    <Tooltip />
                    <Legend />
                  </PieChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="mt-4 flex h-64 items-center justify-center rounded-xl bg-slate-50 text-xs text-slate-500">
                No expenses recorded in {analytics.selected_month}.
              </div>
            )}
          </div>

          {/* 3. 6-Month Spending Trend */}
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-base font-semibold text-navy-900">
                  6-Month Spending Trend
                </h3>
                <p className="text-xs text-slate-500">
                  Net monthly expenditure trajectory
                </p>
              </div>
              <TrendingUp className="h-4 w-4 text-navy-700" />
            </div>
            <div className="mt-4 h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={analytics.six_month_series}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="month" stroke="#64748b" fontSize={11} />
                  <YAxis stroke="#64748b" fontSize={11} />
                  <Tooltip />
                  <Area
                    type="monotone"
                    dataKey="expense"
                    name="Spending (₹)"
                    stroke="#1b365d"
                    strokeWidth={2.5}
                    fill="#1b365d"
                    fillOpacity={0.14}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* 4. Monthly Savings Chart */}
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <h3 className="text-base font-semibold text-navy-900">
              Monthly Net Savings
            </h3>
            <p className="text-xs text-slate-500">
              Income minus net expenses over 6 months
            </p>
            <div className="mt-4 h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={analytics.six_month_series}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="month" stroke="#64748b" fontSize={11} />
                  <YAxis stroke="#64748b" fontSize={11} />
                  <Tooltip />
                  <Bar
                    dataKey="savings"
                    name="Net Savings (₹)"
                    fill="#059669"
                    radius={[4, 4, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* 5. Daily Expenditure Chart */}
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs lg:col-span-2">
            <h3 className="text-base font-semibold text-navy-900">
              Daily Expenditure ({analytics.selected_month})
            </h3>
            <p className="text-xs text-slate-500">
              Day-by-day net spending and income across the active period
            </p>
            {analytics.daily_series && analytics.daily_series.length > 0 ? (
              <div className="mt-4 h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={analytics.daily_series}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="date" stroke="#64748b" fontSize={11} />
                    <YAxis stroke="#64748b" fontSize={11} />
                    <Tooltip />
                    <Legend />
                    <Bar dataKey="expense" name="Daily Expense (₹)" fill="#ea580c" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="income" name="Daily Income (₹)" fill="#0a192f" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <p className="mt-4 text-xs text-slate-500">No daily expenditure entries for the selected filters.</p>
            )}
          </div>
        </div>
      )}

      {/* Stage 18: Savings Goals & Smart Insights */}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs space-y-4">
          <div>
            <h3 className="text-base font-semibold text-navy-900">Savings Goals</h3>
            <p className="text-xs text-slate-500">Track personal targets, saved amounts, and progress</p>
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!token || !goalTitle.trim() || !goalTarget) return;
              setGoalBusy(true);
              void createSavingsGoal(token, {
                title: goalTitle.trim(),
                target_amount: Number(goalTarget),
                saved_amount: Number(goalSaved || 0),
                target_date: goalDate || null,
              })
                .then(() => {
                  setGoalTitle("");
                  setGoalTarget("");
                  setGoalSaved("0");
                  setGoalDate("");
                  return loadAnalytics();
                })
                .finally(() => setGoalBusy(false));
            }}
            className="grid gap-2.5 sm:grid-cols-4"
          >
            <input
              type="text"
              value={goalTitle}
              onChange={(e) => setGoalTitle(e.target.value)}
              placeholder="Goal title"
              className="rounded-xl border border-slate-200 px-3 py-2 text-xs sm:col-span-2"
              required
            />
            <input
              type="number"
              min="1"
              step="0.01"
              value={goalTarget}
              onChange={(e) => setGoalTarget(e.target.value)}
              placeholder="Target (₹)"
              className="rounded-xl border border-slate-200 px-3 py-2 text-xs"
              required
            />
            <input
              type="number"
              min="0"
              step="0.01"
              value={goalSaved}
              onChange={(e) => setGoalSaved(e.target.value)}
              placeholder="Saved (₹)"
              className="rounded-xl border border-slate-200 px-3 py-2 text-xs"
            />
            <input
              type="date"
              value={goalDate}
              onChange={(e) => setGoalDate(e.target.value)}
              className="rounded-xl border border-slate-200 px-3 py-2 text-xs sm:col-span-2"
            />
            <button
              type="submit"
              disabled={goalBusy}
              className="rounded-xl bg-navy-900 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-800 disabled:opacity-60 sm:col-span-2"
            >
              Add Savings Goal
            </button>
          </form>

          {goals.length > 0 ? (
            <div className="space-y-3">
              {goals.map((g) => (
                <div key={g.id} className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-navy-900">
                      {g.title} {g.target_date ? `(by ${g.target_date})` : ""}
                    </span>
                    <span className="font-bold text-navy-900">{g.progress_pct}%</span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
                    <div
                      className="h-full bg-orange-500"
                      style={{ width: `${Math.min(100, g.progress_pct)}%` }}
                    />
                  </div>
                  <div className="flex items-center justify-between text-[11px] text-slate-600">
                    <span>
                      {formatINR(g.saved_amount)} / {formatINR(g.target_amount)}
                    </span>
                    <div className="space-x-2">
                      <button
                        type="button"
                        onClick={() => {
                          if (!token) return;
                          void updateSavingsGoal(token, g.id, {
                            saved_amount: Number(g.saved_amount) + 1000,
                          }).then(() => loadAnalytics());
                        }}
                        className="font-semibold text-navy-800 hover:underline"
                      >
                        +₹1,000
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          if (!token) return;
                          void deleteSavingsGoal(token, g.id).then(() => loadAnalytics());
                        }}
                        className="font-semibold text-rose-700 hover:underline"
                      >
                        Delete
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-slate-500">No savings goals added yet.</p>
          )}
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs space-y-3">
          <div>
            <h3 className="text-base font-semibold text-navy-900">Smart Insights Summary</h3>
            <p className="text-xs text-slate-500">
              Grounded forecasts, recurring expenses, and saving recommendations (forecasts are clearly separated from actuals)
            </p>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 text-xs">
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
              <span className="text-slate-500">Forecasted Next Month (Estimate)</span>
              <p className="mt-1 text-base font-bold text-navy-900">
                {forecastSummary?.predicted_next_month_expenses !== null &&
                forecastSummary?.predicted_next_month_expenses !== undefined
                  ? formatINR(forecastSummary.predicted_next_month_expenses)
                  : "Insufficient History"}
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
              <span className="text-slate-500">Detected Recurring Expenses</span>
              <p className="mt-1 text-base font-bold text-navy-900">
                {recurringSummary ? `${recurringSummary.count} (~${formatINR(recurringSummary.estimated_monthly_total)}/mo)` : "0"}
              </p>
            </div>
          </div>
          {recsSummary.slice(0, 3).map((r) => (
            <div key={r.title} className="rounded-xl border border-orange-200 bg-orange-50/50 p-3 text-xs">
              <p className="font-semibold text-navy-900">{r.title}</p>
              <p className="mt-0.5 text-slate-700">{r.detail}</p>
            </div>
          ))}
        </div>
      </div>

      {/* Latest 10 Transactions */}
      {analytics && (
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-base font-semibold text-navy-900">
                Latest 10 Transactions ({analytics.selected_month})
              </h3>
              <p className="text-xs text-slate-500">
                Most recent active activity for the selected month
              </p>
            </div>
            <button
              type="button"
              onClick={scrollToHistory}
              className="rounded-xl border border-navy-200 bg-navy-50 px-3.5 py-1.5 text-xs font-semibold text-navy-900 hover:bg-navy-100"
            >
              View All
            </button>
          </div>
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 uppercase tracking-wider text-slate-500">
                  <th className="py-2 pr-3">Date</th>
                  <th className="py-2 pr-3">Description</th>
                  <th className="py-2 pr-3">Category</th>
                  <th className="py-2 pr-3">Type</th>
                  <th className="py-2 text-right">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {analytics.latest_transactions.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-6 text-center text-slate-500">
                      No transactions recorded for {analytics.selected_month}.
                    </td>
                  </tr>
                ) : (
                  analytics.latest_transactions.map((txn) => (
                    <tr key={txn.id}>
                      <td className="py-2.5 pr-3 text-navy-900">
                        {txn.transaction_date.slice(0, 10)}
                      </td>
                      <td className="py-2.5 pr-3 font-medium text-navy-900">
                        {txn.description}
                      </td>
                      <td className="py-2.5 pr-3">{txn.category}</td>
                      <td className="py-2.5 pr-3 uppercase">
                        {txn.transaction_type}
                      </td>
                      <td
                        className={`py-2.5 text-right font-semibold ${
                          txn.transaction_type === "credit"
                            ? "text-emerald-700"
                            : "text-navy-900"
                        }`}
                      >
                        {formatINR(txn.amount)}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Full Transaction History (Stage 4) */}
      <div
        ref={historyRef}
        className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs"
      >
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold text-navy-900">
              All Transaction History
            </h2>
            <p className="text-xs text-slate-500">
              {total} matching transactions · Search, filter, edit, or
              soft-delete/restore
            </p>
          </div>
          <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-600">
            <input
              type="checkbox"
              checked={includeDeleted}
              onChange={(e) => {
                setIncludeDeleted(e.target.checked);
                setPage(1);
              }}
            />
            <span>Show Soft-Deleted</span>
          </label>
        </div>

        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              placeholder="Search merchant or description..."
              className="w-full rounded-xl border border-slate-200 py-2 pl-9 pr-3 text-xs"
            />
          </div>
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => {
              setDateFrom(e.target.value);
              setPage(1);
            }}
            aria-label="Date from"
            className="rounded-xl border border-slate-200 px-3 py-2 text-xs"
          />
          <input
            type="date"
            value={dateTo}
            onChange={(e) => {
              setDateTo(e.target.value);
              setPage(1);
            }}
            aria-label="Date to"
            className="rounded-xl border border-slate-200 px-3 py-2 text-xs"
          />
          <select
            value={txnType}
            onChange={(e) => {
              setTxnType(e.target.value as "" | "debit" | "credit");
              setPage(1);
            }}
            className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs"
          >
            <option value="">All Debit / Credit</option>
            <option value="debit">Debit Only</option>
            <option value="credit">Credit Only</option>
          </select>
          <select
            value={category}
            onChange={(e) => {
              setCategory(e.target.value);
              setPage(1);
            }}
            className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs"
          >
            <option value="">All Categories</option>
            {TRANSACTION_CATEGORIES.map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </select>
          <select
            value={paymentSourceId}
            onChange={(e) => {
              setPaymentSourceId(e.target.value);
              setPage(1);
            }}
            className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs"
          >
            <option value="">All Payment Sources</option>
            {paymentSources.map((src) => (
              <option key={src.id} value={src.id}>
                {src.source_name}
              </option>
            ))}
          </select>
          <select
            value={nature}
            onChange={(e) => {
              setNature(e.target.value);
              setPage(1);
            }}
            className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs"
          >
            <option value="">All Transaction Natures</option>
            <option value="standard">Standard</option>
            <option value="manual">Manual</option>
            <option value="refund">Refund</option>
            <option value="reversal">Reversal</option>
            <option value="transfer">Transfer</option>
          </select>
          <div className="flex gap-2">
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as "date" | "amount")}
              className="flex-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs"
            >
              <option value="date">Sort: Date</option>
              <option value="amount">Sort: Amount</option>
            </select>
            <select
              value={sortOrder}
              onChange={(e) => setSortOrder(e.target.value as "asc" | "desc")}
              className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs"
            >
              <option value="desc">Desc</option>
              <option value="asc">Asc</option>
            </select>
          </div>
        </div>

        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 uppercase tracking-wider text-slate-500">
                <th className="py-2.5 pr-3">Date</th>
                <th className="py-2.5 pr-3">Description</th>
                <th className="py-2.5 pr-3">Merchant</th>
                <th className="py-2.5 pr-3">Category</th>
                <th className="py-2.5 pr-3">Debit</th>
                <th className="py-2.5 pr-3">Credit</th>
                <th className="py-2.5 pr-3">Balance</th>
                <th className="py-2.5 pr-3">Source</th>
                <th className="py-2.5 pr-3">Nature</th>
                <th className="py-2.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {transactions.length === 0 ? (
                <tr>
                  <td colSpan={10} className="py-8 text-center text-slate-500">
                    No transactions match the current filters.
                  </td>
                </tr>
              ) : (
                transactions.map((txn) => (
                  <tr
                    key={txn.id}
                    className={txn.is_deleted ? "bg-red-50/50 opacity-75" : ""}
                  >
                    <td className="py-3 pr-3 whitespace-nowrap text-navy-900">
                      {txn.transaction_date.slice(0, 10)}
                    </td>
                    <td className="py-3 pr-3 max-w-[220px] truncate font-medium text-navy-900">
                      {txn.description}
                    </td>
                    <td className="py-3 pr-3 text-slate-600">
                      {txn.merchant_name || "—"}
                    </td>
                    <td className="py-3 pr-3">
                      <span className="rounded-full bg-navy-50 px-2.5 py-0.5 font-medium text-navy-800">
                        {txn.category}
                      </span>
                    </td>
                    <td className="py-3 pr-3 font-medium text-navy-900">
                      {txn.transaction_type === "debit"
                        ? formatINR(txn.amount)
                        : "—"}
                    </td>
                    <td className="py-3 pr-3 font-medium text-emerald-700">
                      {txn.transaction_type === "credit"
                        ? formatINR(txn.amount)
                        : "—"}
                    </td>
                    <td className="py-3 pr-3 text-slate-600">
                      {txn.balance ? formatINR(txn.balance) : "—"}
                    </td>
                    <td className="py-3 pr-3 text-slate-500">
                      {txn.payment_source_name || txn.import_source}
                    </td>
                    <td className="py-3 pr-3 capitalize text-slate-600">
                      {txn.transaction_nature}
                    </td>
                    <td className="py-3 text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => setDetailsTxn(txn)}
                          title="View details"
                          className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-navy-900"
                        >
                          <Eye className="h-3.5 w-3.5" />
                        </button>
                        {!txn.is_deleted ? (
                          <>
                            <button
                              type="button"
                              onClick={() => setEditingTxn(txn)}
                              title="Edit transaction"
                              className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-navy-900"
                            >
                              <Pencil className="h-3.5 w-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleSoftDelete(txn.id)}
                              title="Soft delete"
                              className="rounded-lg p-1.5 text-slate-500 hover:bg-red-50 hover:text-red-700"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </>
                        ) : (
                          <button
                            type="button"
                            onClick={() => void handleRestore(txn.id)}
                            title="Restore transaction"
                            className="inline-flex items-center gap-1 rounded-lg bg-emerald-50 px-2 py-1 text-[11px] font-semibold text-emerald-700 hover:bg-emerald-100"
                          >
                            <RotateCcw className="h-3 w-3" />
                            Restore
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3 text-xs text-slate-500">
          <span>
            Page {page} of {totalPages}
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="rounded-lg border border-slate-200 px-3 py-1.5 font-medium text-navy-900 disabled:opacity-40"
            >
              Previous
            </button>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="rounded-lg border border-slate-200 px-3 py-1.5 font-medium text-navy-900 disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      </div>

      {editingTxn && (
        <TransactionEditModal
          transaction={editingTxn}
          onClose={() => setEditingTxn(null)}
          onSave={handleSaveEdit}
        />
      )}

      {detailsTxn && (
        <TransactionDetailsModal
          transaction={detailsTxn}
          onClose={() => setDetailsTxn(null)}
        />
      )}
    </div>
  );
};

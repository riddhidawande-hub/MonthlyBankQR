import { TransactionItem } from "./transaction";

export interface OverviewSummaryMetrics {
  total_income: number;
  total_expenses: number;
  net_savings: number;
  savings_percentage: number | null;
  refunds_total: number;
  transfers_total: number;
  transaction_count: number;
  closing_balance: number | null;
  highest_expense_category: string | null;
}

export interface CategoryDiffItem {
  category: string;
  current: number;
  previous: number;
  difference: number;
  change_pct: number | null;
}

export interface MonthComparisonMetrics {
  previous_income: number;
  previous_expenses: number;
  previous_savings: number;
  income_change_pct: number | null;
  expense_change_pct: number | null;
  savings_change_pct: number | null;
  category_differences: CategoryDiffItem[];
}

export interface ElapsedComparisonMetrics {
  elapsed_days: number;
  current_income: number;
  previous_income: number;
  current_expenses: number;
  previous_expenses: number;
  current_savings: number;
  previous_savings: number;
  income_change_pct: number | null;
  expense_change_pct: number | null;
}

export interface OverviewAnalyticsResponse {
  selected_month: string;
  previous_month: string;
  is_incomplete_month: boolean;
  elapsed_days: number;
  summary: OverviewSummaryMetrics;
  comparison: MonthComparisonMetrics;
  elapsed_comparison: ElapsedComparisonMetrics;
  category_breakdown: Array<{ category: string; total: number }>;
  merchant_breakdown: Array<{ merchant: string; total: number }>;
  debit_vs_credit: {
    debit_total: number;
    credit_total: number;
    debit_count: number;
    credit_count: number;
  };
  six_month_series: Array<{
    month: string;
    income: number;
    expense: number;
    savings: number;
  }>;
  daily_series?: Array<{
    date: string;
    income: number;
    expense: number;
  }>;
  latest_transactions: TransactionItem[];
}

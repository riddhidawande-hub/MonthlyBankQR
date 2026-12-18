export interface AssistantHistoryItem {
  id: string;
  role: "user" | "assistant" | string;
  content: string;
  selected_month: string | null;
  llm_used: boolean;
  created_at: string;
}

export interface AssistantAskResponse {
  message_id: string;
  answer: string;
  selected_month: string;
  llm_used: boolean;
  created_at: string;
}

export interface ForecastCategoryItem {
  category: string;
  actual: number;
  predicted: number;
}

export interface SpendingForecastResponse {
  status: string;
  model_version: string;
  selected_month: string;
  is_incomplete_month: boolean;
  elapsed_days: number;
  days_in_month: number;
  actual_income: number;
  actual_expenses: number;
  actual_savings: number;
  predicted_month_end_expenses: number | null;
  predicted_next_month_expenses: number | null;
  next_month_confidence_interval?: {
    lower: number;
    upper: number;
    confidence_level: number;
  } | null;
  predicted_savings: number | null;
  method_used: string | null;
  evaluation: {
    evaluated: boolean;
    best_method: string;
    methods: Record<
      string,
      { mae: number | null; rmse: number | null; mape_pct: number | null }
    >;
    message: string;
  };
  category_forecasts: ForecastCategoryItem[];
  budget_overruns: Array<{
    category: string;
    monthly_limit: number;
    projected_spend: number;
    projected_overrun: number;
  }>;
  message: string;
}

export interface BudgetItemResponse {
  id: string;
  category: string;
  monthly_limit: number;
  alert_threshold_pct: number;
  month_year: string;
  currency: string;
  actual_spent: number;
  remaining: number;
  over_by: number;
  utilization_pct: number;
  status: "ok" | "approaching" | "exceeded" | string;
}

export interface BudgetsOverviewResponse {
  month_year: string;
  budgets: BudgetItemResponse[];
  alerts: Array<{
    budget_id: string;
    category: string;
    status: string;
    utilization_pct: number;
    message: string;
  }>;
}

export interface RecommendationItem {
  id?: string;
  category?: string;
  suggested_limit?: number;
  estimated_monthly_savings?: number;
  title: string;
  detail: string;
  priority: string;
}

export interface RecurringExpenseItem {
  merchant: string;
  category: string;
  average_amount: number;
  occurrence_count: number;
  distinct_months: number;
  cadence: string;
  last_date: string;
}

export interface RecurringExpensesResponse {
  recurring_expenses: RecurringExpenseItem[];
  estimated_monthly_total: number;
  count: number;
  message: string;
}

export const TRANSACTION_CATEGORIES = [
  "Shopping",
  "Food & Dining",
  "Transport",
  "Bills & Utilities",
  "Entertainment",
  "Healthcare",
  "Education",
  "Travel",
  "Rent & Housing",
  "Salary & Income",
  "Transfers",
  "Cash Withdrawal",
  "Other",
] as const;

export interface TransactionItem {
  id: string;
  user_id: string;
  statement_id: string | null;
  payment_source_id: string | null;
  payment_source_name: string | null;
  import_source: string;
  transaction_date: string;
  description: string;
  original_description: string | null;
  merchant_name: string | null;
  amount: string;
  balance: string | null;
  transaction_type: "debit" | "credit";
  transaction_nature: string;
  currency: string;
  category: string;
  is_category_locked: boolean;
  reference_id: string | null;
  is_deleted: boolean;
  deleted_at: string | null;
  last_modified_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface TransactionListResponse {
  items: TransactionItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface TransactionQueryParams {
  search?: string;
  date_from?: string;
  date_to?: string;
  transaction_type?: "" | "debit" | "credit";
  category?: string;
  payment_source_id?: string;
  transaction_nature?: string;
  include_deleted?: boolean;
  sort_by?: "date" | "amount";
  sort_order?: "asc" | "desc";
  page?: number;
  page_size?: number;
}

export interface TransactionUpdatePayload {
  transaction_date?: string;
  description?: string;
  merchant_name?: string;
  amount?: string;
  transaction_type?: "debit" | "credit";
  transaction_nature?: string;
  category?: string;
}

export interface TransactionSummary {
  total_income: string;
  total_expenses: string;
  net_savings: string;
  refunds_total: string;
  transfers_total: string;
  active_count: number;
  deleted_count: number;
  category_breakdown: Array<{ category: string; total: string }>;
  monthly_series: Array<{ month: string; income: number; expense: number }>;
}

export interface PaymentSourceItem {
  id: string;
  source_name: string;
  source_type: string;
}

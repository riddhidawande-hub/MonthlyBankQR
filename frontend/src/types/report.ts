export interface ReportItem {
  id: string;
  report_month: string;
  version: number;
  title: string;
  total_income: string;
  total_expense: string;
  net_savings: string;
  savings_percentage: number | null;
  transaction_count: number;
  is_incomplete_month: boolean;
  status: string;
  summary_text: string | null;
  error_message: string | null;
  generated_at: string | null;
  created_at: string;
}

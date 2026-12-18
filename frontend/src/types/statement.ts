export interface PreviewTransactionItem {
  row_index: number;
  transaction_date: string | null;
  description: string;
  merchant_name: string | null;
  debit: string | null;
  credit: string | null;
  amount: string | null;
  transaction_type: string | null;
  transaction_nature: string;
  balance: string | null;
  reference_id: string | null;
  category: string;
  is_valid: boolean;
  validation_errors: string[];
  is_duplicate: boolean;
  duplicate_reason: string | null;
  dedup_hash: string | null;
  include: boolean;
}

export interface StatementValidationReport {
  file_type: string;
  detected_bank_format: string;
  real_format_verified: boolean;
  total_rows: number;
  valid_count: number;
  invalid_count: number;
  duplicate_count: number;
  missing_reference_count: number;
  balance_available: boolean;
  opening_balance: string | null;
  closing_balance: string | null;
  balance_checks_passed: boolean;
  balance_mismatches_count: number;
  warnings: string[];
}

export interface StatementUploadResponse {
  statement_id: string;
  original_filename: string;
  file_type: string;
  parser_strategy: string;
  status: string;
  ocr_required: boolean;
  ocr_message: string | null;
  row_count: number;
  valid_count: number;
  invalid_count: number;
  duplicate_count: number;
  validation_report?: StatementValidationReport | null;
  preview_rows: PreviewTransactionItem[];
}

export interface StatementHistoryItem {
  id: string;
  original_filename: string;
  file_type: string;
  parser_strategy: string | null;
  status: string;
  row_count: number;
  imported_count: number;
  duplicate_count: number;
  invalid_count: number;
  error_message: string | null;
  created_at: string;
  processed_at: string | null;
}

export interface ManualTransactionPayload {
  transaction_date: string;
  description: string;
  merchant_name?: string;
  debit?: string;
  credit?: string;
  balance?: string;
  category: string;
}

export interface TransactionRecord {
  id: string;
  transaction_date: string;
  description: string;
  merchant_name: string | null;
  amount: string;
  balance: string | null;
  transaction_type: string;
  transaction_nature: string;
  category: string;
  reference_id: string | null;
}

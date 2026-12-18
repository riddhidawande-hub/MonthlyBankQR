import {
  LoginPayload,
  RegisterPayload,
  TokenResponse,
  User,
} from "../types/auth";
import { OverviewAnalyticsResponse } from "../types/analytics";
import {
  AnomalyAlertItem,
  ModelStatusResponse,
  ObservationsResponse,
  PredictCategoryResponse,
} from "../types/insights";
import {
  AssistantAskResponse,
  AssistantHistoryItem,
  BudgetItemResponse,
  BudgetsOverviewResponse,
  RecommendationItem,
  SpendingForecastResponse,
} from "../types/stage7";
import { ReportItem } from "../types/report";
import { PublicQRVerifyResponse, QRTokenItem } from "../types/qr";
import {
  JobExecutionActionResponse,
  ScheduleConfigItem,
  ScheduledJobRunItem,
} from "../types/scheduler";
import {
  ManualTransactionPayload,
  PreviewTransactionItem,
  StatementHistoryItem,
  StatementUploadResponse,
  TransactionRecord,
} from "../types/statement";
import {
  PaymentSourceItem,
  TransactionItem,
  TransactionListResponse,
  TransactionQueryParams,
  TransactionSummary,
  TransactionUpdatePayload,
} from "../types/transaction";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "/api/v1";
const TOKEN_STORAGE_KEY = "monthlybankqr_access_token";

export interface HealthStatus {
  status: string;
  app_name: string;
  environment: string;
  database_connected: boolean;
}

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string): void {
  localStorage.setItem(TOKEN_STORAGE_KEY, token);
}

export function clearStoredToken(): void {
  localStorage.removeItem(TOKEN_STORAGE_KEY);
}

async function parseErrorMessage(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as {
      detail?: string | Array<{ msg?: string }>;
    };
    if (typeof data.detail === "string") {
      return data.detail;
    }
    if (Array.isArray(data.detail) && data.detail.length > 0) {
      return data.detail[0]?.msg || "Validation failed.";
    }
  } catch {
    // Fall through to status text
  }
  return `Request failed (${response.status})`;
}

export async function fetchHealthStatus(): Promise<HealthStatus> {
  const response = await fetch(`${API_BASE_URL}/health`, {
    method: "GET",
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    throw new Error(`Health check failed with status ${response.status}`);
  }
  return response.json() as Promise<HealthStatus>;
}

export async function registerUser(
  payload: RegisterPayload
): Promise<TokenResponse> {
  const response = await fetch(`${API_BASE_URL}/auth/register`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<TokenResponse>;
}

export async function loginUser(payload: LoginPayload): Promise<TokenResponse> {
  const response = await fetch(`${API_BASE_URL}/auth/login`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<TokenResponse>;
}

export async function fetchCurrentUser(token: string): Promise<User> {
  const response = await fetch(`${API_BASE_URL}/auth/me`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<User>;
}

export async function logoutUser(token: string): Promise<void> {
  await fetch(`${API_BASE_URL}/auth/logout`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
}

export async function uploadStatementFile(
  token: string,
  file: File,
  parserStrategy: string
): Promise<StatementUploadResponse> {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("parser_strategy", parserStrategy);

  const response = await fetch(`${API_BASE_URL}/statements/upload`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
    body: formData,
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<StatementUploadResponse>;
}

export async function confirmStatementImport(
  token: string,
  statementId: string,
  rows: PreviewTransactionItem[]
): Promise<StatementHistoryItem> {
  const response = await fetch(
    `${API_BASE_URL}/statements/${statementId}/confirm`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify({ rows }),
    }
  );
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<StatementHistoryItem>;
}

export async function fetchStatementHistory(
  token: string
): Promise<StatementHistoryItem[]> {
  const response = await fetch(`${API_BASE_URL}/statements`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<StatementHistoryItem[]>;
}

export async function createManualTransaction(
  token: string,
  payload: ManualTransactionPayload
): Promise<TransactionRecord> {
  const response = await fetch(`${API_BASE_URL}/transactions/manual`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<TransactionRecord>;
}

export async function fetchTransactions(
  token: string,
  params: TransactionQueryParams
): Promise<TransactionListResponse> {
  const qs = new URLSearchParams();
  if (params.search) qs.set("search", params.search);
  if (params.date_from) qs.set("date_from", `${params.date_from}T00:00:00Z`);
  if (params.date_to) qs.set("date_to", `${params.date_to}T23:59:59Z`);
  if (params.transaction_type) qs.set("transaction_type", params.transaction_type);
  if (params.category) qs.set("category", params.category);
  if (params.payment_source_id) qs.set("payment_source_id", params.payment_source_id);
  if (params.transaction_nature) qs.set("transaction_nature", params.transaction_nature);
  if (params.include_deleted) qs.set("include_deleted", "true");
  if (params.sort_by) qs.set("sort_by", params.sort_by);
  if (params.sort_order) qs.set("sort_order", params.sort_order);
  qs.set("page", String(params.page ?? 1));
  qs.set("page_size", String(params.page_size ?? 15));

  const response = await fetch(`${API_BASE_URL}/transactions?${qs.toString()}`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<TransactionListResponse>;
}

export async function fetchTransactionSummary(
  token: string
): Promise<TransactionSummary> {
  const response = await fetch(`${API_BASE_URL}/transactions/summary`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<TransactionSummary>;
}

export async function updateTransaction(
  token: string,
  transactionId: string,
  payload: TransactionUpdatePayload
): Promise<TransactionItem> {
  const response = await fetch(`${API_BASE_URL}/transactions/${transactionId}`, {
    method: "PATCH",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<TransactionItem>;
}

export async function softDeleteTransaction(
  token: string,
  transactionId: string
): Promise<TransactionItem> {
  const response = await fetch(`${API_BASE_URL}/transactions/${transactionId}`, {
    method: "DELETE",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<TransactionItem>;
}

export async function restoreTransaction(
  token: string,
  transactionId: string
): Promise<TransactionItem> {
  const response = await fetch(
    `${API_BASE_URL}/transactions/${transactionId}/restore`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: "application/json",
      },
    }
  );
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<TransactionItem>;
}

export async function fetchOverviewAnalytics(
  token: string,
  month?: string,
  filters?: {
    date_from?: string;
    date_to?: string;
    category?: string;
    source_origin?: string;
  }
): Promise<OverviewAnalyticsResponse> {
  const params = new URLSearchParams();
  if (month) params.set("month", month);
  if (filters?.date_from) params.set("date_from", filters.date_from);
  if (filters?.date_to) params.set("date_to", filters.date_to);
  if (filters?.category) params.set("category", filters.category);
  if (filters?.source_origin) params.set("source_origin", filters.source_origin);
  const qs = params.toString() ? `?${params.toString()}` : "";
  const response = await fetch(`${API_BASE_URL}/analytics/overview${qs}`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<OverviewAnalyticsResponse>;
}

export async function fetchPaymentSources(
  token: string
): Promise<PaymentSourceItem[]> {
  const response = await fetch(`${API_BASE_URL}/payment-sources`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<PaymentSourceItem[]>;
}

export async function fetchModelStatus(
  token: string
): Promise<ModelStatusResponse> {
  const response = await fetch(`${API_BASE_URL}/insights/model-status`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<ModelStatusResponse>;
}

export async function trainCategorizerModel(
  token: string
): Promise<ModelStatusResponse> {
  const response = await fetch(`${API_BASE_URL}/insights/train`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<ModelStatusResponse>;
}

export async function applyCategorizerPredictions(
  token: string
): Promise<{ total_evaluated: number; updated_categories: number; preserved_locked: number }> {
  const response = await fetch(`${API_BASE_URL}/insights/predict/apply`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json();
}

export async function predictCategorySingle(
  token: string,
  description: string,
  merchant_name?: string
): Promise<PredictCategoryResponse> {
  const response = await fetch(`${API_BASE_URL}/insights/predict`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify({ description, merchant_name }),
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<PredictCategoryResponse>;
}

export async function runAnomalyDetectionApi(
  token: string,
  month?: string
): Promise<{ status: string; analyzed_count: number; anomalies_detected: number; message: string }> {
  const qs = month ? `?month=${encodeURIComponent(month)}` : "";
  const response = await fetch(`${API_BASE_URL}/insights/anomalies/detect${qs}`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json();
}

export async function fetchAnomalies(
  token: string
): Promise<AnomalyAlertItem[]> {
  const response = await fetch(`${API_BASE_URL}/insights/anomalies`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<AnomalyAlertItem[]>;
}

export async function dismissAnomalyAlert(
  token: string,
  insightId: string
): Promise<AnomalyAlertItem> {
  const response = await fetch(
    `${API_BASE_URL}/insights/anomalies/${insightId}/dismiss`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: "application/json",
      },
    }
  );
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<AnomalyAlertItem>;
}

export async function fetchObservations(
  token: string,
  month?: string
): Promise<ObservationsResponse> {
  const qs = month ? `?month=${encodeURIComponent(month)}` : "";
  const response = await fetch(`${API_BASE_URL}/insights/observations${qs}`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<ObservationsResponse>;
}

export async function askAssistantQuestion(
  token: string,
  question: string,
  month?: string,
  allowExternalLlm = false
): Promise<AssistantAskResponse> {
  const response = await fetch(`${API_BASE_URL}/assistant/ask`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify({
      question,
      month,
      allow_external_llm: allowExternalLlm,
    }),
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<AssistantAskResponse>;
}

export async function fetchAssistantHistory(
  token: string
): Promise<AssistantHistoryItem[]> {
  const response = await fetch(`${API_BASE_URL}/assistant/history`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<AssistantHistoryItem[]>;
}

export async function fetchSpendingForecast(
  token: string,
  month?: string
): Promise<SpendingForecastResponse> {
  const qs = month ? `?month=${encodeURIComponent(month)}` : "";
  const response = await fetch(`${API_BASE_URL}/forecasts/spending${qs}`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<SpendingForecastResponse>;
}

export async function fetchBudgets(
  token: string,
  month?: string
): Promise<BudgetsOverviewResponse> {
  const qs = month ? `?month=${encodeURIComponent(month)}` : "";
  const response = await fetch(`${API_BASE_URL}/budgets${qs}`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<BudgetsOverviewResponse>;
}

export async function createBudget(
  token: string,
  payload: {
    category: string;
    monthly_limit: string;
    alert_threshold_pct: number;
    month_year: string;
  }
): Promise<BudgetItemResponse> {
  const response = await fetch(`${API_BASE_URL}/budgets`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<BudgetItemResponse>;
}

export async function deleteBudget(
  token: string,
  budgetId: string
): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/budgets/${budgetId}`, {
    method: "DELETE",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
}

export async function fetchRecommendations(
  token: string,
  month?: string
): Promise<{ month_year: string; recommendations: RecommendationItem[] }> {
  const qs = month ? `?month=${encodeURIComponent(month)}` : "";
  const response = await fetch(`${API_BASE_URL}/budgets/recommendations${qs}`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json();
}

export async function generateMonthlyReport(
  token: string,
  month: string
): Promise<ReportItem> {
  const response = await fetch(`${API_BASE_URL}/reports/generate`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify({ month }),
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<ReportItem>;
}

export async function fetchReportsList(token: string): Promise<ReportItem[]> {
  const response = await fetch(`${API_BASE_URL}/reports`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<ReportItem[]>;
}

export async function regenerateMonthlyReport(
  token: string,
  reportId: string
): Promise<ReportItem> {
  const response = await fetch(
    `${API_BASE_URL}/reports/${reportId}/regenerate`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: "application/json",
      },
    }
  );
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<ReportItem>;
}

export async function downloadReportPdf(
  token: string,
  report: ReportItem
): Promise<void> {
  const response = await fetch(
    `${API_BASE_URL}/reports/${report.id}/download`,
    {
      method: "GET",
      headers: {
        Authorization: `Bearer ${token}`,
      },
    }
  );
  if (!response.ok) throw new Error(await parseErrorMessage(response));

  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `MonthlyBankQR_${report.report_month}_v${report.version}.pdf`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export async function fetchQRTokens(token: string): Promise<QRTokenItem[]> {
  const response = await fetch(`${API_BASE_URL}/qr`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<QRTokenItem[]>;
}

export async function generateQRForReport(
  token: string,
  reportId: string
): Promise<QRTokenItem> {
  const response = await fetch(`${API_BASE_URL}/qr/generate`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify({ report_id: reportId }),
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<QRTokenItem>;
}

export async function revokeQRToken(
  token: string,
  qrId: string
): Promise<QRTokenItem> {
  const response = await fetch(`${API_BASE_URL}/qr/${qrId}/revoke`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<QRTokenItem>;
}

export async function regenerateQRToken(
  token: string,
  qrId: string
): Promise<QRTokenItem> {
  const response = await fetch(`${API_BASE_URL}/qr/${qrId}/regenerate`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<QRTokenItem>;
}

export async function fetchQRImageBlobUrl(
  token: string,
  qrId: string
): Promise<string> {
  const response = await fetch(`${API_BASE_URL}/qr/${qrId}/image`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
    },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  const blob = await response.blob();
  return URL.createObjectURL(blob);
}

export async function verifyPublicQR(
  rawToken: string
): Promise<PublicQRVerifyResponse> {
  const response = await fetch(
    `${API_BASE_URL}/qr/verify/${encodeURIComponent(rawToken)}`,
    {
      method: "GET",
      headers: { Accept: "application/json" },
    }
  );
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<PublicQRVerifyResponse>;
}

export async function fetchSchedulerConfig(
  token: string
): Promise<ScheduleConfigItem> {
  const response = await fetch(`${API_BASE_URL}/scheduler/config`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<ScheduleConfigItem>;
}

export async function updateSchedulerConfig(
  token: string,
  payload: {
    is_enabled?: boolean;
    run_hour_ist?: number;
    run_minute_ist?: number;
    max_retries?: number;
    include_pdf_report?: boolean;
    include_anomaly_digest?: boolean;
  }
): Promise<ScheduleConfigItem> {
  const response = await fetch(`${API_BASE_URL}/scheduler/config`, {
    method: "PATCH",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<ScheduleConfigItem>;
}

export async function fetchSchedulerJobs(
  token: string
): Promise<ScheduledJobRunItem[]> {
  const response = await fetch(`${API_BASE_URL}/scheduler/jobs`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<ScheduledJobRunItem[]>;
}

export async function triggerManualScheduledRun(
  token: string,
  month: string
): Promise<JobExecutionActionResponse> {
  const response = await fetch(`${API_BASE_URL}/scheduler/run`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify({ month }),
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<JobExecutionActionResponse>;
}

export async function retryScheduledJob(
  token: string,
  jobId: string
): Promise<JobExecutionActionResponse> {
  const response = await fetch(`${API_BASE_URL}/scheduler/jobs/${jobId}/retry`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<JobExecutionActionResponse>;
}

// --- Stage 14: AI Model Lab ---

export interface LabModelCardInfo {
  id: string;
  name: string;
  algorithm: string;
  training_status: string;
  uses_fallback: boolean;
  version: string;
  dataset_size: number;
  locked_records?: number;
  last_trained_at: string | null;
  metrics: Record<string, unknown> | null;
  limitations: string;
}

export interface AILabOverviewResponse {
  models: LabModelCardInfo[];
  training_requirements: {
    min_labeled_transactions: number;
    min_distinct_categories: number;
    confidence_threshold: number;
  };
}

export interface CategorizerTestResponse {
  predicted_category: string;
  confidence: number | null;
  model_confidence: number | null;
  source: string;
  fallback_used: boolean;
  alternatives: { category: string; confidence: number }[];
  model_version: number;
  amount: number | null;
}

export interface SyntheticBenchmarkResponse {
  benchmark: {
    is_synthetic_benchmark: boolean;
    disclaimer: string;
    total_samples: number;
    train_size: number;
    test_size: number;
    distinct_categories: number;
    data_leakage_overlap_count: number;
    accuracy: number;
    precision_weighted: number;
    recall_weighted: number;
    f1_weighted: number;
    confusion_matrix: { labels: string[]; matrix: number[][] };
  };
  improvement_report: {
    weak_categories: {
      category: string;
      precision: number;
      recall: number;
      f1_score: number;
      support: number;
    }[];
    top_confusions: { actual: string; predicted: string; count: number }[];
    recommendations: { area: string; recommendation: string; evidence: string }[];
    auto_replaced: boolean;
    note: string;
  };
}

export interface AnomalyLabSample {
  description: string;
  category: string;
  amount: number;
  day_of_month: number;
  weekday: number;
}

export interface AnomalyLabResponse {
  is_synthetic: boolean;
  status: string;
  sample_count: number;
  flagged_count: number;
  fraud_disclaimer: string;
  results: {
    description: string;
    category: string;
    amount: number;
    iforest_score: number | null;
    iforest_flagged: boolean;
    statistical_flagged: boolean;
    combined_flagged: boolean;
    reasons: string[];
  }[];
}

export interface ForecastLabResponse {
  is_synthetic: boolean;
  disclaimer: string;
  months_count: number;
  comparison_series: {
    month: string;
    actual: number;
    moving_average: number | null;
    exponential_smoothing: number | null;
    linear_regression: number | null;
  }[];
  evaluation: {
    evaluated: boolean;
    best_method: string;
    backtest_months?: number;
    message: string;
    methods: Record<string, { mae: number; rmse: number; mape_pct: number | null }>;
  };
}

export async function fetchAILabOverview(token: string): Promise<AILabOverviewResponse> {
  const response = await fetch(`${API_BASE_URL}/ai-lab/overview`, {
    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<AILabOverviewResponse>;
}

export async function testCategorizerLab(
  token: string,
  payload: { description: string; amount?: number | null; merchant_name?: string }
): Promise<CategorizerTestResponse> {
  const response = await fetch(`${API_BASE_URL}/ai-lab/categorizer/test`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<CategorizerTestResponse>;
}

export async function fetchSyntheticBenchmark(
  token: string
): Promise<SyntheticBenchmarkResponse> {
  const response = await fetch(`${API_BASE_URL}/ai-lab/synthetic-benchmark`, {
    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<SyntheticBenchmarkResponse>;
}

export async function testAnomalyLab(
  token: string,
  samples: AnomalyLabSample[]
): Promise<AnomalyLabResponse> {
  const response = await fetch(`${API_BASE_URL}/ai-lab/anomaly/test`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify({ samples }),
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<AnomalyLabResponse>;
}

export async function fetchForecastLab(
  token: string,
  mode: "user" | "synthetic"
): Promise<ForecastLabResponse> {
  const response = await fetch(`${API_BASE_URL}/ai-lab/forecast/test?mode=${mode}`, {
    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<ForecastLabResponse>;
}

// --- Stage 15B: Secure Bank Connections ---

export interface BankConnectionItem {
  id: string;
  provider: string;
  fip_id: string | null;
  institution_name: string;
  masked_account: string | null;
  status: string;
  consent_status: string | null;
  consent_valid_until: string | null;
  last_synced_at: string | null;
  next_sync_at: string | null;
  last_sync_status: string | null;
  last_sync_error: string | null;
  is_sync_paused: boolean;
  retry_count: number;
  created_at: string;
}

export interface SyncAuditLogItem {
  id: string;
  connection_id: string;
  trigger_type: string;
  status: string;
  fetched_count: number;
  imported_count: number;
  duplicate_count: number;
  failed_count: number;
  error_category: string | null;
  retry_count: number;
  error_summary: string | null;
  created_at: string;
}

export interface BankConnectionsOverviewResponse {
  provider_configured: boolean;
  provider_status: string;
  connections: BankConnectionItem[];
}

export interface BankConnectionActionResponse {
  connection_id: string;
  status: string;
  consent_status: string | null;
  message: string;
}

export async function fetchBankConnections(
  token: string
): Promise<BankConnectionsOverviewResponse> {
  const response = await fetch(`${API_BASE_URL}/bank-connections`, {
    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<BankConnectionsOverviewResponse>;
}

export async function initiateBankConsent(
  token: string,
  payload: { institution_name: string; consent_days?: number }
): Promise<unknown> {
  const response = await fetch(`${API_BASE_URL}/bank-connections/consent`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json();
}

export async function syncBankConnection(
  token: string,
  connectionId: string
): Promise<BankConnectionActionResponse> {
  const response = await fetch(`${API_BASE_URL}/bank-connections/${connectionId}/sync`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<BankConnectionActionResponse>;
}

export async function revokeBankConnection(
  token: string,
  connectionId: string
): Promise<BankConnectionActionResponse> {
  const response = await fetch(`${API_BASE_URL}/bank-connections/${connectionId}/revoke`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<BankConnectionActionResponse>;
}

export async function pauseBankSync(
  token: string,
  connectionId: string
): Promise<BankConnectionActionResponse> {
  const response = await fetch(`${API_BASE_URL}/bank-connections/${connectionId}/pause`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<BankConnectionActionResponse>;
}

export async function resumeBankSync(
  token: string,
  connectionId: string
): Promise<BankConnectionActionResponse> {
  const response = await fetch(`${API_BASE_URL}/bank-connections/${connectionId}/resume`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<BankConnectionActionResponse>;
}

export async function fetchBankSyncHistory(
  token: string,
  connectionId: string
): Promise<SyncAuditLogItem[]> {
  const response = await fetch(`${API_BASE_URL}/bank-connections/${connectionId}/audit`, {
    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<SyncAuditLogItem[]>;
}

export async function fetchRecurringExpenses(
  token: string
): Promise<import("../types/stage7").RecurringExpensesResponse> {
  const response = await fetch(`${API_BASE_URL}/insights/recurring`, {
    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<import("../types/stage7").RecurringExpensesResponse>;
}

// --- Stage 18: Savings Goals ---

export interface SavingsGoalItem {
  id: string;
  title: string;
  target_amount: number;
  saved_amount: number;
  progress_pct: number;
  target_date: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export async function fetchSavingsGoals(token: string): Promise<SavingsGoalItem[]> {
  const response = await fetch(`${API_BASE_URL}/goals`, {
    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<SavingsGoalItem[]>;
}

export async function createSavingsGoal(
  token: string,
  payload: { title: string; target_amount: number; saved_amount?: number; target_date?: string | null }
): Promise<SavingsGoalItem> {
  const response = await fetch(`${API_BASE_URL}/goals`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<SavingsGoalItem>;
}

export async function updateSavingsGoal(
  token: string,
  goalId: string,
  payload: { title?: string; target_amount?: number; saved_amount?: number; target_date?: string | null }
): Promise<SavingsGoalItem> {
  const response = await fetch(`${API_BASE_URL}/goals/${goalId}`, {
    method: "PATCH",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<SavingsGoalItem>;
}

export async function deleteSavingsGoal(token: string, goalId: string): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/goals/${goalId}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
}

// --- Stage 15C: Bank-to-UPI Reconciliation ---

export interface ReconciliationTxnSummary {
  id: string;
  transaction_date: string;
  description: string;
  merchant_name: string | null;
  amount: number;
  transaction_type: string;
  source_origin: string;
  reference_id: string | null;
}

export interface PendingReconciliationItem {
  id: string;
  match_confidence: number;
  match_reason: string;
  status: string;
  bank_transaction: ReconciliationTxnSummary;
  upi_transaction: ReconciliationTxnSummary;
}

export async function runReconciliationApi(
  token: string
): Promise<{
  bank_candidates: number;
  upi_candidates: number;
  auto_linked_count: number;
  pending_review_count: number;
}> {
  const response = await fetch(`${API_BASE_URL}/reconciliation/run`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json();
}

export async function fetchPendingReconciliations(
  token: string
): Promise<PendingReconciliationItem[]> {
  const response = await fetch(`${API_BASE_URL}/reconciliation/pending`, {
    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json() as Promise<PendingReconciliationItem[]>;
}

export async function resolveReconciliationApi(
  token: string,
  matchId: string,
  action: "confirm_duplicate" | "keep_separate"
): Promise<{ id: string; status: string; resolved_at: string | null }> {
  const response = await fetch(`${API_BASE_URL}/reconciliation/${matchId}/resolve`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify({ action }),
  });
  if (!response.ok) throw new Error(await parseErrorMessage(response));
  return response.json();
}

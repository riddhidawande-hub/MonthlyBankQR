export interface ModelEvaluationMetrics {
  accuracy: number;
  precision_weighted: number;
  recall_weighted: number;
  f1_weighted: number;
  test_size: number;
  train_size: number;
  confusion_matrix: {
    labels: string[];
    matrix: number[][];
  };
}

export interface ModelStatusResponse {
  status:
    | "Not Trained"
    | "Insufficient Data"
    | "Training"
    | "Trained"
    | "Evaluation Failed"
    | string;
  version: number;
  trained_at: string | null;
  sample_count: number;
  classes: string[];
  metrics: ModelEvaluationMetrics | null;
  message: string;
}

export interface PredictCategoryResponse {
  predicted_category: string;
  confidence: number;
  source: string;
}

export interface AnomalyAlertItem {
  id: string;
  insight_type: string;
  title: string;
  summary: string;
  severity: string;
  period_month: string | null;
  transaction_id: string | null;
  is_dismissed: boolean;
  dismissed_at: string | null;
  metrics_json: Record<string, unknown> | null;
  created_at: string;
}

export interface ObservationItem {
  title: string;
  detail: string;
  category: string;
  supporting_values: Record<string, unknown>;
}

export interface ObservationsResponse {
  selected_month: string;
  previous_month: string;
  observations: ObservationItem[];
}

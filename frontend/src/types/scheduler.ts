export interface ScheduleConfigItem {
  id: string;
  task_name: string;
  frequency: string;
  day_of_month: number;
  timezone: string;
  run_hour_ist: number;
  run_minute_ist: number;
  max_retries: number;
  is_enabled: boolean;
  include_pdf_report: boolean;
  include_anomaly_digest: boolean;
  last_run_at: string | null;
  last_success_at: string | null;
  last_failure_at: string | null;
  last_error: string | null;
  next_run_at: string | null;
}

export interface ScheduledJobRunItem {
  id: string;
  scheduled_month: string;
  trigger_type: string;
  status: string;
  attempt_count: number;
  max_attempts: number;
  started_at: string | null;
  completed_at: string | null;
  next_retry_at: string | null;
  last_error: string | null;
  report_id: string | null;
  qr_token_id: string | null;
  report_status: string | null;
  qr_status: string | null;
  created_at: string;
}

export interface JobExecutionActionResponse {
  outcome: string;
  message: string;
  job: ScheduledJobRunItem;
}

export interface QRTokenItem {
  id: string;
  report_id: string | null;
  report_month: string | null;
  report_version: number | null;
  status: "active" | "revoked" | string;
  is_development_only: boolean;
  revoked_at: string | null;
  last_verified_at: string | null;
  created_at: string;
  verification_url?: string | null;
}

export interface PublicQRVerifyResponse {
  status: "valid" | "revoked" | "invalid" | string;
  report_month: string | null;
  report_type: string | null;
  report_version: number | null;
  integrity_passed: boolean;
  verified_at: string;
  is_development_only: boolean | null;
  message: string;
}

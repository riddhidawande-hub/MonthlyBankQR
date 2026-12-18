import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { verifyPublicQR } from "../lib/api";
import { PublicQRVerifyResponse } from "../types/qr";

interface PublicVerifyPageProps {
  token: string;
}

export const PublicVerifyPage: React.FC<PublicVerifyPageProps> = ({
  token,
}) => {
  const [result, setResult] = useState<PublicQRVerifyResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setIsLoading(true);
    verifyPublicQR(token)
      .then((data) => {
        if (!cancelled) {
          setResult(data);
          setError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(
            err instanceof Error
              ? err.message
              : "Verification service unavailable."
          );
        }
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [token]);

  return (
    <div className="flex min-h-screen items-center justify-center bg-navy-950 px-4 py-12">
      <div className="w-full max-w-md rounded-2xl border border-navy-800 bg-white p-8 shadow-2xl">
        <div className="flex items-center gap-3 border-b border-slate-100 pb-4">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-navy-900 text-sm font-bold text-white">
            MB
          </div>
          <div>
            <h1 className="text-lg font-bold text-navy-900">
              Report Verification
            </h1>
            <p className="text-xs text-slate-500">
              MonthlyBankQR Cryptographic Integrity Check
            </p>
          </div>
        </div>

        {isLoading ? (
          <div className="flex items-center justify-center gap-2 py-10 text-sm text-slate-600">
            <Loader2 className="h-5 w-5 animate-spin text-navy-800" />
            <span>Verifying report signature...</span>
          </div>
        ) : error ? (
          <div className="mt-5 rounded-xl border border-red-200 bg-red-50 p-4 text-xs text-red-700">
            {error}
          </div>
        ) : result ? (
          <div className="mt-5 space-y-4">
            <div
              className={`flex items-start gap-3 rounded-xl border p-4 ${
                result.status === "valid" && result.integrity_passed
                  ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                  : result.status === "revoked"
                    ? "border-amber-200 bg-amber-50 text-amber-900"
                    : "border-red-200 bg-red-50 text-red-800"
              }`}
            >
              {result.status === "valid" && result.integrity_passed ? (
                <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" />
              ) : result.status === "revoked" ? (
                <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
              ) : (
                <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-red-600" />
              )}
              <div>
                <p className="text-sm font-bold uppercase">{result.status}</p>
                <p className="mt-1 text-xs">{result.message}</p>
              </div>
            </div>

            <dl className="space-y-2.5 rounded-xl bg-slate-50 p-4 text-xs">
              <div className="flex justify-between">
                <dt className="font-semibold text-slate-500">Report Month</dt>
                <dd className="font-medium text-navy-900">
                  {result.report_month || "—"}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="font-semibold text-slate-500">Report Type</dt>
                <dd className="font-medium text-navy-900">
                  {result.report_type || "—"}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="font-semibold text-slate-500">Version</dt>
                <dd className="font-medium text-navy-900">
                  {result.report_version ? `v${result.report_version}` : "—"}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="font-semibold text-slate-500">
                  SHA-256 Integrity
                </dt>
                <dd
                  className={`font-semibold ${
                    result.integrity_passed
                      ? "text-emerald-700"
                      : "text-red-600"
                  }`}
                >
                  {result.integrity_passed ? "Passed" : "Failed"}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="font-semibold text-slate-500">Verified At</dt>
                <dd className="text-slate-600">
                  {new Date(result.verified_at).toLocaleString()}
                </dd>
              </div>
            </dl>

            {result.is_development_only && (
              <p className="text-center text-[11px] font-medium text-amber-700">
                Development-Only Verification Token
              </p>
            )}
          </div>
        ) : null}

        <div className="mt-6 flex items-center gap-2 border-t border-slate-100 pt-4 text-[11px] text-slate-500">
          <ShieldCheck className="h-4 w-4 shrink-0 text-navy-700" />
          <span>
            Privacy-preserving verification: no personal or financial figures
            are exposed.
          </span>
        </div>
      </div>
    </div>
  );
};

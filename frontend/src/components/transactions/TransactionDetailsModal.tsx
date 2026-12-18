import React from "react";
import { Lock, X } from "lucide-react";
import { TransactionItem } from "../../types/transaction";

interface TransactionDetailsModalProps {
  transaction: TransactionItem;
  onClose: () => void;
}

export const TransactionDetailsModal: React.FC<TransactionDetailsModalProps> = ({
  transaction,
  onClose,
}) => {
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-navy-950/60 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-label="Transaction details"
    >
      <div className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <h3 className="text-base font-bold text-navy-900">
            Transaction Details
          </h3>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-navy-900"
            aria-label="Close"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <dl className="mt-4 space-y-3 text-xs">
          <div className="flex justify-between gap-4">
            <dt className="font-semibold text-slate-500">Date</dt>
            <dd className="text-navy-900">
              {transaction.transaction_date.slice(0, 10)}
            </dd>
          </div>
          <div className="flex justify-between gap-4">
            <dt className="font-semibold text-slate-500">Description</dt>
            <dd className="text-right text-navy-900">
              {transaction.description}
            </dd>
          </div>
          {transaction.original_description &&
            transaction.original_description !== transaction.description && (
              <div className="flex justify-between gap-4">
                <dt className="font-semibold text-slate-500">
                  Original Imported Description
                </dt>
                <dd className="text-right text-slate-600">
                  {transaction.original_description}
                </dd>
              </div>
            )}
          <div className="flex justify-between gap-4">
            <dt className="font-semibold text-slate-500">Merchant</dt>
            <dd className="text-navy-900">
              {transaction.merchant_name || "—"}
            </dd>
          </div>
          <div className="flex justify-between gap-4">
            <dt className="font-semibold text-slate-500">
              {transaction.transaction_type === "debit" ? "Debit" : "Credit"}
            </dt>
            <dd
              className={`font-bold ${
                transaction.transaction_type === "debit"
                  ? "text-navy-900"
                  : "text-emerald-700"
              }`}
            >
              ₹{Number(transaction.amount).toLocaleString("en-IN")}
            </dd>
          </div>
          <div className="flex justify-between gap-4">
            <dt className="font-semibold text-slate-500">Balance</dt>
            <dd className="text-navy-900">
              {transaction.balance
                ? `₹${Number(transaction.balance).toLocaleString("en-IN")}`
                : "—"}
            </dd>
          </div>
          <div className="flex justify-between gap-4">
            <dt className="font-semibold text-slate-500">Category</dt>
            <dd className="inline-flex items-center gap-1.5 font-medium text-navy-900">
              <span>{transaction.category}</span>
              {transaction.is_category_locked && (
                <span
                  title="Manually locked"
                  className="inline-flex items-center gap-0.5 rounded-full bg-navy-50 px-2 py-0.5 text-[10px] text-navy-800"
                >
                  <Lock className="h-3 w-3" />
                  Locked
                </span>
              )}
            </dd>
          </div>
          <div className="flex justify-between gap-4">
            <dt className="font-semibold text-slate-500">Nature</dt>
            <dd className="capitalize text-navy-900">
              {transaction.transaction_nature}
            </dd>
          </div>
          <div className="flex justify-between gap-4">
            <dt className="font-semibold text-slate-500">Reference ID</dt>
            <dd className="font-mono text-navy-900">
              {transaction.reference_id || "—"}
            </dd>
          </div>
          <div className="flex justify-between gap-4">
            <dt className="font-semibold text-slate-500">Statement Source</dt>
            <dd className="text-navy-900">{transaction.import_source}</dd>
          </div>
          <div className="flex justify-between gap-4">
            <dt className="font-semibold text-slate-500">Payment Source</dt>
            <dd className="text-navy-900">
              {transaction.payment_source_name || "—"}
            </dd>
          </div>
          <div className="flex justify-between gap-4">
            <dt className="font-semibold text-slate-500">Status</dt>
            <dd
              className={
                transaction.is_deleted
                  ? "font-semibold text-red-600"
                  : "font-semibold text-emerald-700"
              }
            >
              {transaction.is_deleted ? "Soft Deleted" : "Active"}
            </dd>
          </div>
          {transaction.deleted_at && (
            <div className="flex justify-between gap-4">
              <dt className="font-semibold text-slate-500">Deleted At</dt>
              <dd className="text-slate-600">
                {new Date(transaction.deleted_at).toLocaleString()}
              </dd>
            </div>
          )}
          <div className="flex justify-between gap-4">
            <dt className="font-semibold text-slate-500">Last Modified</dt>
            <dd className="text-slate-600">
              {transaction.last_modified_at
                ? new Date(transaction.last_modified_at).toLocaleString()
                : "Not modified"}
            </dd>
          </div>
        </dl>
      </div>
    </div>
  );
};

import React, { useState } from "react";
import { Loader2, Lock, X } from "lucide-react";
import {
  TRANSACTION_CATEGORIES,
  TransactionItem,
  TransactionUpdatePayload,
} from "../../types/transaction";

interface TransactionEditModalProps {
  transaction: TransactionItem;
  onClose: () => void;
  onSave: (id: string, payload: TransactionUpdatePayload) => Promise<void>;
}

export const TransactionEditModal: React.FC<TransactionEditModalProps> = ({
  transaction,
  onClose,
  onSave,
}) => {
  const [date, setDate] = useState(transaction.transaction_date.slice(0, 10));
  const [description, setDescription] = useState(transaction.description);
  const [merchant, setMerchant] = useState(transaction.merchant_name || "");
  const [amount, setAmount] = useState(transaction.amount);
  const [txnType, setTxnType] = useState<"debit" | "credit">(
    transaction.transaction_type
  );
  const [nature, setNature] = useState(transaction.transaction_nature);
  const [category, setCategory] = useState(transaction.category);
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const numAmt = Number(amount);
    if (!description.trim()) {
      setError("Description cannot be empty.");
      return;
    }
    if (!Number.isFinite(numAmt) || numAmt <= 0) {
      setError("Amount must be greater than zero.");
      return;
    }

    setIsSaving(true);
    try {
      await onSave(transaction.id, {
        transaction_date: `${date}T00:00:00Z`,
        description: description.trim(),
        merchant_name: merchant.trim(),
        amount: numAmt.toFixed(2),
        transaction_type: txnType,
        transaction_nature: nature,
        category,
      });
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update.");
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-navy-950/60 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-label="Edit transaction"
    >
      <div className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <h3 className="text-base font-bold text-navy-900">Edit Transaction</h3>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-navy-900"
            aria-label="Close"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {error && (
          <div className="mt-4 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
            {error}
          </div>
        )}

        <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-semibold text-slate-600">
                Date
              </label>
              <input
                type="date"
                required
                value={date}
                onChange={(e) => setDate(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-600">
                Amount ({transaction.currency})
              </label>
              <input
                type="number"
                step="0.01"
                min="0.01"
                required
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-600">
              Description
            </label>
            <input
              type="text"
              required
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-semibold text-slate-600">
                Merchant
              </label>
              <input
                type="text"
                value={merchant}
                onChange={(e) => setMerchant(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-600">
                Type
              </label>
              <select
                value={txnType}
                onChange={(e) =>
                  setTxnType(e.target.value as "debit" | "credit")
                }
                className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
              >
                <option value="debit">Debit (Expense)</option>
                <option value="credit">Credit (Inflow)</option>
              </select>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-semibold text-slate-600">
                Category
              </label>
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
              >
                {TRANSACTION_CATEGORIES.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-600">
                Nature
              </label>
              <select
                value={nature}
                onChange={(e) => setNature(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
              >
                <option value="standard">Standard</option>
                <option value="manual">Manual</option>
                <option value="refund">Refund</option>
                <option value="reversal">Reversal</option>
                <option value="transfer">Transfer</option>
              </select>
            </div>
          </div>

          <div className="flex items-center gap-2 rounded-xl bg-navy-50 px-3 py-2 text-[11px] text-navy-800">
            <Lock className="h-3.5 w-3.5 shrink-0" />
            <span>
              Saving a category locks it against future automated
              recategorization. Original imported text is preserved.
            </span>
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSaving}
              className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-800 disabled:bg-slate-400"
            >
              {isSaving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              <span>Save Changes</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};

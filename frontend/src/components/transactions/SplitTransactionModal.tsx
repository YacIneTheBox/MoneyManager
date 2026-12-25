import React, { useState } from 'react';
import { Loader2, Split, Users, X } from 'lucide-react';
import { api } from '../../services/api';
import { Transaction } from '../../types';
import { useBudget } from '../../context/BudgetContext';

interface SplitTransactionModalProps {
  tx: Transaction;
  onClose: () => void;
}

export const SplitTransactionModal: React.FC<SplitTransactionModalProps> = ({ tx, onClose }) => {
  const { refreshAll, showNotification } = useBudget();
  const total = Math.abs(tx.amount);
  const [myShare, setMyShare] = useState((total / 2).toFixed(2));
  const [personNote, setPersonNote] = useState('');
  const [busy, setBusy] = useState(false);

  const parsedShare = Math.max(0, parseFloat(myShare.replace(',', '.')) || 0);
  const advancedAmount = Math.max(0, +(total - parsedShare).toFixed(2));

  const applyPreset = (divisor: number) => {
    setMyShare((total / divisor).toFixed(2));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (parsedShare >= total) {
      showNotification('Ta part doit être inférieure au montant total payé.', 'error');
      return;
    }
    try {
      setBusy(true);
      const res = await api.splitTransaction(tx.id, {
        my_share: parsedShare,
        person_or_note: personNote.trim() || undefined,
      });
      await refreshAll();
      showNotification(
        `Opération partagée : ${parsedShare.toFixed(2)} € dans ton budget · ${res.advanced_amount.toFixed(2)} € en avance à récupérer.`,
        'success'
      );
      onClose();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Impossible de partager cette dépense.', 'error');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-[65] flex items-center justify-center bg-obsidian-950/70 backdrop-blur-sm p-4 animate-fade-in"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <form
        onSubmit={handleSubmit}
        role="dialog"
        aria-modal="true"
        aria-label="Partager une dépense / Avance de frais"
        className="w-full max-w-md bg-obsidian-900 border border-obsidian-800 rounded-3xl p-6 shadow-2xl space-y-4 text-xs"
      >
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Split className="w-4 h-4 text-gold-400" />
            <h3 className="text-sm font-bold text-white">Partager la dépense (Avance)</h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-full text-slate-400 hover:text-white hover:bg-obsidian-850"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-3.5 rounded-2xl bg-obsidian-850 border border-obsidian-800 flex items-center justify-between">
          <div>
            <p className="font-bold text-white">{tx.clean_merchant}</p>
            <p className="text-[11px] text-slate-400">{tx.date} · Total débité en banque</p>
          </div>
          <span className="font-mono text-base font-extrabold text-white">{total.toFixed(2)} €</span>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-slate-400">Découpage rapide :</span>
          {[
            { label: '50 / 50', div: 2 },
            { label: 'À 3 (1/3)', div: 3 },
            { label: 'À 4 (1/4)', div: 4 },
          ].map((p) => (
            <button
              key={p.label}
              type="button"
              onClick={() => applyPreset(p.div)}
              className="px-2.5 py-1 rounded-full bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 font-semibold text-slate-200 transition"
            >
              {p.label}
            </button>
          ))}
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block font-semibold text-slate-200 mb-1">Ma part personnelle (€)</label>
            <input
              type="number"
              min="0"
              step="0.01"
              max={(total - 0.01).toFixed(2)}
              value={myShare}
              onChange={(e) => setMyShare(e.target.value)}
              className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-sm font-mono font-bold text-white outline-none focus:border-gold-400"
            />
          </div>
          <div>
            <label className="block font-semibold text-slate-200 mb-1">Avance à récupérer</label>
            <div className="w-full bg-obsidian-850 border border-obsidian-800 rounded-xl px-3 py-2 text-sm font-mono font-bold text-gold-400">
              {advancedAmount.toFixed(2)} €
            </div>
          </div>
        </div>

        <div>
          <label className="block font-semibold text-slate-200 mb-1 flex items-center gap-1.5">
            <Users className="w-3.5 h-3.5 text-slate-400" />
            Pour qui ? (optionnel)
          </label>
          <input
            type="text"
            maxLength={60}
            value={personNote}
            onChange={(e) => setPersonNote(e.target.value)}
            placeholder="Ex : Lucas & Emma, note de frais pro…"
            className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-xs text-white outline-none focus:border-gold-400"
          />
        </div>

        <p className="text-[11px] text-slate-400 leading-relaxed">
          Seule ta part ({parsedShare.toFixed(2)} €) comptera dans ton budget quotidien. Les{' '}
          <strong>{advancedAmount.toFixed(2)} €</strong> avancés apparaîtront dans tes avances à récupérer jusqu'au remboursement.
        </p>

        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-full text-slate-400 hover:text-white font-semibold"
          >
            Annuler
          </button>
          <button
            type="submit"
            disabled={busy || advancedAmount <= 0}
            className="btn-ink inline-flex items-center gap-1.5 px-5 py-2 rounded-full bg-gold-500 hover:bg-gold-600 text-white font-bold transition disabled:opacity-40"
          >
            {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Split className="w-3.5 h-3.5" />}
            Valider le partage
          </button>
        </div>
      </form>
    </div>
  );
};

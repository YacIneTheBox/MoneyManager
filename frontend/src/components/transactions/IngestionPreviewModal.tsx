import React, { useState } from 'react';
import { IngestionPreviewResponse, PreviewTransactionItem } from '../../types';
import { api } from '../../services/api';
import { useBudget } from '../../context/BudgetContext';
import { AlertCircle, AlertTriangle, Check, CheckSquare, Square, X } from 'lucide-react';

interface IngestionPreviewModalProps {
  previewData: IngestionPreviewResponse;
  onClose: () => void;
  onSuccess: () => void;
}

export const IngestionPreviewModal: React.FC<IngestionPreviewModalProps> = ({
  previewData,
  onClose,
  onSuccess,
}) => {
  const { syncBudget, showNotification, accounts, importAccountId, setImportAccountId } = useBudget();
  const [items, setItems] = useState<PreviewTransactionItem[]>(previewData.items);
  // Par défaut, désélectionner les doublons et les lignes suspectes
  const [selectedIndices, setSelectedIndices] = useState<Set<number>>(
    new Set(
      previewData.items
        .map((it, idx) => (!it.is_duplicate && !it.is_suspicious ? idx : -1))
        .filter((idx) => idx !== -1)
    )
  );
  const [isSubmitting, setIsSubmitting] = useState(false);

  const toggleSelect = (idx: number) => {
    setSelectedIndices((prev) => {
      const next = new Set(prev);
      if (next.has(idx)) {
        next.delete(idx);
      } else {
        next.add(idx);
      }
      return next;
    });
  };

  const toggleSelectAll = () => {
    if (selectedIndices.size === items.length) {
      setSelectedIndices(new Set());
    } else {
      setSelectedIndices(new Set(items.map((_, idx) => idx)));
    }
  };

  const handleConfirm = async () => {
    const selectedItems = items.filter((_, idx) => selectedIndices.has(idx));
    if (selectedItems.length === 0) {
      showNotification('Veuillez sélectionner au moins une transaction à importer', 'error');
      return;
    }

    try {
      setIsSubmitting(true);
      const res = await api.confirmIngest(previewData.source_type, selectedItems, importAccountId);
      showNotification(
        `Import réussi : ${res.imported_count} transaction(s) ajoutée(s)`,
        'success'
      );
      await syncBudget();
      onSuccess();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : "Échec de l'import", 'error');
    } finally {
      setIsSubmitting(false);
    }
  };

  const totalSelectedAmount = items
    .filter((_, idx) => selectedIndices.has(idx))
    .reduce((sum, item) => sum + item.amount, 0);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-obsidian-950/80 backdrop-blur-sm">
      <div className="bg-obsidian-900 border border-obsidian-750 w-full max-w-4xl rounded-2xl shadow-2xl flex flex-col max-h-[90vh] overflow-hidden animate-scale-up">
        {/* HEADER */}
        <div className="p-5 border-b border-obsidian-800 flex items-center justify-between">
          <div>
            <h3 className="text-base font-bold text-white flex items-center gap-2">
              Prévisualisation des Transactions Détectées
              <span className="text-xs font-mono uppercase px-2 py-0.5 rounded bg-gold-400/10 text-gold-300 border border-gold-400/20">
                {previewData.source_type === 'text' ? 'TEXTE COLLÉ' : previewData.source_type}
              </span>
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">
              Vérifiez les opérations avant intégration définitive à votre solde bancaire.
            </p>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg hover:bg-obsidian-800 text-slate-400 hover:text-white transition"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* STATS & NOTES */}
        <div className="p-4 bg-obsidian-950/40 border-b border-obsidian-800 flex flex-wrap gap-3 text-xs">
          <div className="flex items-center gap-2 px-3 py-1.5 rounded-xl bg-obsidian-850 border border-obsidian-750">
            <span className="text-slate-400">Total détecté :</span>
            <span className="font-bold font-mono text-white">{items.length}</span>
          </div>

          {accounts.length > 1 && (
            <label className="flex items-center gap-2 px-3 py-1.5 rounded-xl bg-obsidian-850 border border-gold-400/30">
              <span className="text-slate-400">Compte débité :</span>
              <select
                value={importAccountId ?? ''}
                onChange={(e) => setImportAccountId(e.target.value ? Number(e.target.value) : null)}
                className="bg-transparent font-bold text-white outline-none"
              >
                {accounts.map((a) => (
                  <option key={a.id} value={a.is_primary ? '' : a.id} className="bg-obsidian-900">
                    {a.name}
                    {a.is_primary ? ' (principal)' : ''}
                  </option>
                ))}
              </select>
            </label>
          )}

          {previewData.duplicate_count > 0 && (
            <div className="flex items-center gap-2 px-3 py-1.5 rounded-xl bg-amber-950/40 border border-amber-500/30 text-amber-300">
              <AlertTriangle className="w-3.5 h-3.5" />
              <span>{previewData.duplicate_count} doublon(s) identifié(s)</span>
            </div>
          )}

          {previewData.suspicious_count > 0 && (
            <div className="flex items-center gap-2 px-3 py-1.5 rounded-xl bg-rose-950/40 border border-rose-500/30 text-rose-300">
              <AlertCircle className="w-3.5 h-3.5" />
              <span>{previewData.suspicious_count} ligne(s) suspecte(s)</span>
            </div>
          )}

          {previewData.notes.map((note, idx) => (
            <div
              key={idx}
              className="px-3 py-1.5 rounded-xl bg-obsidian-850 text-slate-400 border border-obsidian-750 italic"
            >
              {note}
            </div>
          ))}
        </div>

        {/* ITEMS TABLE */}
        <div className="flex-1 overflow-y-auto p-4 space-y-2">
          <div className="flex items-center justify-between mb-2 px-2 text-xs text-slate-400">
            <button
              onClick={toggleSelectAll}
              className="flex items-center gap-2 hover:text-gold-400 transition"
            >
              {selectedIndices.size === items.length ? (
                <CheckSquare className="w-4 h-4 text-gold-400" />
              ) : (
                <Square className="w-4 h-4" />
              )}
              <span>Sélectionner tout</span>
            </button>
            <span className="font-mono">
              {selectedIndices.size} sélectionné(s) &bull; Total : -{totalSelectedAmount.toFixed(2)} €
            </span>
          </div>

          {items.map((item, idx) => {
            const isSelected = selectedIndices.has(idx);
            return (
              <div
                key={idx}
                onClick={() => toggleSelect(idx)}
                className={`p-3.5 rounded-xl border transition flex items-center justify-between gap-3 cursor-pointer text-xs ${
                  isSelected
                    ? 'bg-obsidian-850 border-gold-400/40'
                    : 'bg-obsidian-950/60 border-obsidian-800 opacity-60'
                }`}
              >
                <div className="flex items-center gap-3">
                  <input
                    type="checkbox"
                    checked={isSelected}
                    onChange={() => {}}
                    className="w-4 h-4 rounded text-gold-400 bg-obsidian-900 border-obsidian-700 pointer-events-none"
                  />
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-slate-200">{item.clean_merchant}</span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-obsidian-750 text-slate-400 font-mono">
                        {item.category}
                      </span>
                      {item.is_duplicate && (
                        <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-amber-950 border border-amber-500/30 text-amber-300">
                          Doublon détecté
                        </span>
                      )}
                      {item.is_suspicious && (
                        <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-rose-950 border border-rose-500/30 text-rose-300">
                          {item.suspicion_reason || 'Suspect'}
                        </span>
                      )}
                    </div>
                    <span className="text-[11px] text-slate-500 font-mono block mt-0.5">
                      {item.date} &bull; {item.raw_text}
                    </span>
                  </div>
                </div>

                <span className="font-mono font-bold text-sm text-slate-100 shrink-0">
                  -{item.amount.toFixed(2)} €
                </span>
              </div>
            );
          })}
        </div>

        {/* FOOTER */}
        <div className="p-4 border-t border-obsidian-800 bg-obsidian-900 flex items-center justify-between">
          <button
            onClick={onClose}
            className="px-4 py-2 rounded-xl text-xs font-semibold text-slate-400 hover:text-white hover:bg-obsidian-800 transition"
          >
            Annuler
          </button>
          <button
            onClick={handleConfirm}
            disabled={isSubmitting || selectedIndices.size === 0}
            className="px-6 py-2.5 rounded-xl bg-gradient-to-r from-gold-500 to-gold-400 hover:from-gold-400 hover:to-amber-300 text-obsidian-950 font-bold text-xs flex items-center gap-2 shadow-lg shadow-gold-500/20 transition disabled:opacity-50"
          >
            <Check className="w-4 h-4" />
            <span>
              {isSubmitting
                ? 'Importation...'
                : `Confirmer l'import (${selectedIndices.size} op. • -${totalSelectedAmount.toFixed(2)} €)`}
            </span>
          </button>
        </div>
      </div>
    </div>
  );
};

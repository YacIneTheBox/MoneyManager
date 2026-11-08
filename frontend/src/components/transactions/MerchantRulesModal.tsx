import React, { useState } from 'react';
import { useBudget } from '../../context/BudgetContext';
import { api } from '../../services/api';
import { CATEGORIES, CategoryType } from '../../types';
import { Plus, Trash2, X, BookmarkCheck } from 'lucide-react';

export const MerchantRulesModal: React.FC<{ onClose: () => void }> = ({ onClose }) => {
  const { merchantRules, refreshAll, showNotification } = useBudget();
  const [newKey, setNewKey] = useState('');
  const [newCleanMerchant, setNewCleanMerchant] = useState('');
  const [newCategory, setNewCategory] = useState<CategoryType>('Groceries');
  const [newRecurring, setNewRecurring] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleAddRule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newKey.trim() || !newCleanMerchant.trim()) return;

    try {
      setIsSubmitting(true);
      await api.upsertMerchantRule({
        merchant_key: newKey.trim(),
        clean_merchant: newCleanMerchant.trim(),
        category: newCategory,
        is_recurring: newRecurring,
      });
      showNotification('Règle marchand enregistrée', 'success');
      setNewKey('');
      setNewCleanMerchant('');
      await refreshAll();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur', 'error');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleDeleteRule = async (id: number) => {
    try {
      await api.deleteMerchantRule(id);
      showNotification('Règle supprimée', 'info');
      await refreshAll();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur', 'error');
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-obsidian-950/80 backdrop-blur-sm">
      <div className="bg-obsidian-900 border border-obsidian-750 w-full max-w-2xl rounded-2xl shadow-2xl flex flex-col max-h-[85vh] overflow-hidden animate-scale-up">
        {/* HEADER */}
        <div className="p-5 border-b border-obsidian-800 flex items-center justify-between">
          <div>
            <h3 className="text-base font-bold text-white flex items-center gap-2">
              <BookmarkCheck className="w-4 h-4 text-gold-400" />
              Règles d'Attribution Commerçants
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">
              Nettoyage automatique et catégorisation instantanée lors des futurs imports.
            </p>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg hover:bg-obsidian-800 text-slate-400 hover:text-white transition"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* AJOUT NOUVELLE RÈGLE */}
        <form onSubmit={handleAddRule} className="p-4 bg-obsidian-950/60 border-b border-obsidian-800 space-y-3">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <input
              type="text"
              value={newKey}
              onChange={(e) => setNewKey(e.target.value)}
              placeholder="Mot-clé brut (ex: carrefour city 75012)"
              className="bg-obsidian-900 border border-obsidian-750 text-xs text-white rounded-xl px-3 py-2.5 outline-none focus:border-gold-400 font-mono"
            />
            <input
              type="text"
              value={newCleanMerchant}
              onChange={(e) => setNewCleanMerchant(e.target.value)}
              placeholder="Nom propre (ex: Carrefour)"
              className="bg-obsidian-900 border border-obsidian-750 text-xs text-white rounded-xl px-3 py-2.5 outline-none focus:border-gold-400"
            />
          </div>

          <div className="flex items-center justify-between gap-3">
            <select
              value={newCategory}
              onChange={(e) => setNewCategory(e.target.value as CategoryType)}
              className="bg-obsidian-900 border border-obsidian-750 text-xs text-slate-200 rounded-xl px-3 py-2 outline-none focus:border-gold-400"
            >
              {CATEGORIES.map((cat) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </select>

            <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={newRecurring}
                onChange={(e) => setNewRecurring(e.target.checked)}
                className="w-4 h-4 rounded text-gold-400 bg-obsidian-900 border-obsidian-700"
              />
              <span>Dépense récurrente</span>
            </label>

            <button
              type="submit"
              disabled={isSubmitting || !newKey.trim() || !newCleanMerchant.trim()}
              className="px-4 py-2 rounded-xl bg-gold-400 hover:bg-gold-300 text-obsidian-950 font-bold text-xs flex items-center gap-1.5 transition disabled:opacity-50"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Ajouter</span>
            </button>
          </div>
        </form>

        {/* LISTE DES RÈGLES */}
        <div className="flex-1 overflow-y-auto p-4 space-y-2">
          {merchantRules.map((rule) => (
            <div
              key={rule.id}
              className="flex items-center justify-between p-3 rounded-xl bg-obsidian-850/60 border border-obsidian-800 text-xs"
            >
              <div>
                <span className="font-mono text-gold-400 font-bold block">{rule.merchant_key}</span>
                <div className="flex items-center gap-2 text-[11px] text-slate-400 mt-0.5">
                  <span className="text-white font-semibold">{rule.clean_merchant}</span>
                  <span>&bull;</span>
                  <span>{rule.category}</span>
                  {rule.is_recurring && (
                    <span className="text-[10px] text-amber-300 bg-amber-950/60 px-1.5 py-0.2 rounded border border-amber-500/20">
                      Récurrent
                    </span>
                  )}
                </div>
              </div>

              <button
                onClick={() => handleDeleteRule(rule.id)}
                className="p-1.5 rounded-lg text-slate-500 hover:text-rose-400 hover:bg-rose-950/30 transition"
              >
                <Trash2 className="w-4 h-4" />
              </button>
            </div>
          ))}

          {merchantRules.length === 0 && (
            <p className="text-xs text-slate-500 text-center py-8">
              Aucune règle personnalisée enregistrée. Les règles s'ajoutent automatiquement lors des modifications de commerçants.
            </p>
          )}
        </div>
      </div>
    </div>
  );
};

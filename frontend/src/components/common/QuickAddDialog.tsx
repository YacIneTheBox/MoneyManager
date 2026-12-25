import React, { useEffect, useRef, useState } from 'react';
import { Loader2, Send, X } from 'lucide-react';
import { useBudget } from '../../context/BudgetContext';
import { OPEN_QUICK_ADD_EVENT } from './quickAdd';

const EXAMPLES = ['Boulangerie 4,20', 'Supérette 35 € #courses', '+25 € remboursement'];

/**
 * Saisie rapide d'une opération depuis n'importe quel écran :
 * accessible via les boutons « Ajouter » / « Nouvelle opération » ou Ctrl+N (⌘N sur macOS).
 */
export const QuickAddDialog: React.FC = () => {
  const { addQuickExpense, accounts, importAccountId } = useBudget();
  const [open, setOpen] = useState(false);
  const [openedByKeyboard, setOpenedByKeyboard] = useState(false);
  const [text, setText] = useState('');
  const [isRefund, setIsRefund] = useState(false);
  const [accountId, setAccountId] = useState<number | null>(importAccountId);
  const [submitting, setSubmitting] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const budgetAccounts = accounts.filter((a) => !a.is_archived);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'n') {
        e.preventDefault();
        setOpenedByKeyboard(true);
        setOpen(true);
      } else if (e.key === 'Escape') {
        setOpen(false);
      }
    };
    const onOpenRequest = () => {
      setOpenedByKeyboard(false);
      setOpen(true);
    };
    window.addEventListener('keydown', onKey);
    window.addEventListener(OPEN_QUICK_ADD_EVENT, onOpenRequest);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener(OPEN_QUICK_ADD_EVENT, onOpenRequest);
    };
  }, []);

  useEffect(() => {
    if (open) setAccountId(importAccountId);
  }, [open, importAccountId]);

  if (!open) return null;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!text.trim() || submitting) return;
    setSubmitting(true);
    const ok = await addQuickExpense(text, accountId, isRefund);
    setSubmitting(false);
    if (ok) {
      setText('');
      setIsRefund(false);
      setOpen(false);
    }
  };

  return (
    <div
      className={`fixed inset-0 z-[65] flex items-start justify-center pt-[16vh] bg-obsidian-950/70 backdrop-blur-sm p-4 ${
        openedByKeyboard ? '' : 'animate-fade-in'
      }`}
      onMouseDown={(e) => e.target === e.currentTarget && setOpen(false)}
    >
      <form
        onSubmit={submit}
        role="dialog"
        aria-modal="true"
        aria-labelledby="quick-add-title"
        className={`w-full max-w-lg bg-obsidian-900 border border-obsidian-800 rounded-xl p-5 shadow-2xl space-y-3.5 ${
          openedByKeyboard ? '' : 'animate-toast-in'
        }`}
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5 flex-wrap">
            <h2 id="quick-add-title" className="text-sm font-bold text-white">
              {isRefund ? 'Nouveau remboursement' : 'Nouvelle dépense'}
            </h2>
            <div className="inline-flex rounded-xl bg-obsidian-850 border border-obsidian-800 p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setIsRefund(false)}
                className={`px-2.5 py-1 rounded-lg font-semibold ${
                  !isRefund ? 'btn-ink bg-emerald-500 text-white' : 'text-slate-400 hover:text-white'
                }`}
              >
                Dépense
              </button>
              <button
                type="button"
                onClick={() => setIsRefund(true)}
                className={`px-2.5 py-1 rounded-lg font-semibold ${
                  isRefund ? 'btn-ink bg-emerald-500 text-white' : 'text-slate-400 hover:text-white'
                }`}
              >
                Remboursement
              </button>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setOpen(false)}
            className="min-h-[36px] min-w-[36px] rounded-xl text-slate-400 hover:text-white hover:bg-obsidian-850 flex items-center justify-center"
            aria-label="Fermer la fenêtre"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="space-y-1.5">
          <label htmlFor="quick-add-input" className="block text-xs font-semibold text-slate-300">
            Libellé et montant
          </label>
          <div className="flex flex-col sm:flex-row gap-2">
            <input
              id="quick-add-input"
              ref={inputRef}
              autoFocus
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Ex : Boulangerie 4,20"
              disabled={submitting}
              className="flex-1 min-h-[44px] bg-obsidian-950 border border-obsidian-800 focus:border-emerald-500 text-sm text-white rounded-xl px-3.5 outline-none"
            />
            <button
              type="submit"
              disabled={submitting || !text.trim()}
              className="btn-ink min-h-[44px] px-4 rounded-xl bg-emerald-500 hover:bg-emerald-600 text-white font-semibold text-xs flex items-center justify-center gap-2 disabled:opacity-45 shrink-0"
            >
              {submitting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
              <span>{isRefund ? 'Enregistrer le crédit' : 'Enregistrer la dépense'}</span>
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
          <div className="flex flex-wrap gap-1.5">
            {EXAMPLES.map((ex) => (
              <button
                key={ex}
                type="button"
                onClick={() => {
                  setText(ex);
                  inputRef.current?.focus();
                }}
                className="text-xs px-2.5 py-1 rounded-lg bg-obsidian-850 text-slate-300 hover:text-white border border-obsidian-800"
              >
                {ex}
              </button>
            ))}
          </div>
          {budgetAccounts.length > 1 && (
            <select
              value={accountId ?? ''}
              onChange={(e) => setAccountId(e.target.value ? Number(e.target.value) : null)}
              className="min-h-[36px] text-xs bg-obsidian-950 border border-obsidian-800 rounded-xl px-2.5 text-slate-300"
              aria-label="Compte concerné"
            >
              <option value="">Compte principal</option>
              {budgetAccounts.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </select>
          )}
        </div>

        <p className="text-xs text-slate-400">
          Entrée pour valider · Échap pour fermer · Ctrl+N pour ouvrir instantanément.
        </p>
      </form>
    </div>
  );
};

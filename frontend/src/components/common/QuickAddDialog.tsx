import React, { useEffect, useRef, useState } from 'react';
import { Loader2, Plus, Send, X } from 'lucide-react';
import { useBudget } from '../../context/BudgetContext';
import { OPEN_QUICK_ADD_EVENT } from './quickAdd';

const EXAMPLES = ['Boulangerie 4,20', 'Carrefour 35 € hier', 'Resto 25 € 28/10'];

/**
 * Saisie rapide d'une dépense depuis n'importe quel onglet :
 * bouton flottant « + » ou raccourci Ctrl+N (⌘N sur macOS).
 */
export const QuickAddDialog: React.FC = () => {
  const { addQuickExpense, accounts, importAccountId } = useBudget();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState('');
  const [accountId, setAccountId] = useState<number | null>(importAccountId);
  const [submitting, setSubmitting] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const budgetAccounts = accounts.filter((a) => !a.is_archived);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'n') {
        e.preventDefault();
        setOpen(true);
      } else if (e.key === 'Escape') {
        setOpen(false);
      }
    };
    // Permet aux autres écrans (états vides, tableau de bord) d'ouvrir la saisie rapide
    const onOpenRequest = () => setOpen(true);
    window.addEventListener('keydown', onKey);
    window.addEventListener(OPEN_QUICK_ADD_EVENT, onOpenRequest);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener(OPEN_QUICK_ADD_EVENT, onOpenRequest);
    };
  }, []);

  useEffect(() => {
    // Le curseur est placé par autoFocus dès le montage du champ (aucune frappe perdue)
    if (open) setAccountId(importAccountId);
  }, [open, importAccountId]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!text.trim() || submitting) return;
    setSubmitting(true);
    const ok = await addQuickExpense(text, accountId);
    setSubmitting(false);
    if (ok) {
      setText('');
      setOpen(false);
    }
  };

  return (
    <>
      <button
        onClick={() => setOpen(true)}
        title="Nouvelle dépense (Ctrl+N)"
        aria-label="Nouvelle dépense"
        className="fixed bottom-6 right-6 z-40 w-14 h-14 rounded-2xl bg-gradient-to-tr from-gold-600 via-gold-400 to-amber-200 text-obsidian-950 shadow-lg shadow-gold-500/30 flex items-center justify-center hover:scale-105 active:scale-95 transition"
      >
        <Plus className="w-6 h-6 stroke-[2.75]" />
      </button>

      {open && (
        <div
          className="fixed inset-0 z-[65] flex items-start justify-center pt-[18vh] bg-obsidian-950/70 backdrop-blur-sm p-4 animate-fade-in"
          onMouseDown={(e) => e.target === e.currentTarget && setOpen(false)}
        >
          <form
            onSubmit={submit}
            role="dialog"
            aria-modal="true"
            aria-label="Nouvelle dépense"
            className="w-full max-w-lg bg-obsidian-900 border border-gold-400/25 rounded-2xl p-4 shadow-2xl animate-toast-in"
          >
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-bold uppercase tracking-wider text-gold-400 font-mono">Nouvelle dépense</span>
              <button
                type="button"
                onClick={() => setOpen(false)}
                className="p-1 rounded-lg text-slate-500 hover:text-white hover:bg-obsidian-800"
                aria-label="Fermer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="flex gap-2">
              <input
                ref={inputRef}
                autoFocus
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder="Ex : Boulangerie 4,20"
                disabled={submitting}
                className="flex-1 bg-obsidian-950 border border-obsidian-750 focus:border-gold-400 focus:ring-1 focus:ring-gold-400 text-sm text-slate-100 rounded-xl px-4 py-3 placeholder:text-slate-500 outline-none transition"
              />
              <button
                type="submit"
                disabled={submitting || !text.trim()}
                className="px-4 rounded-xl bg-gold-500 hover:bg-gold-400 text-obsidian-950 font-bold text-xs flex items-center gap-2 transition disabled:opacity-50"
              >
                {submitting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
                <span className="hidden sm:inline">{submitting ? 'Classement…' : 'Enregistrer'}</span>
              </button>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 mt-3">
              <div className="flex flex-wrap gap-1.5">
                {EXAMPLES.map((ex) => (
                  <button
                    key={ex}
                    type="button"
                    onClick={() => {
                      setText(ex);
                      inputRef.current?.focus();
                    }}
                    className="text-[11px] px-2 py-1 rounded-lg bg-obsidian-850 text-slate-400 hover:text-gold-300 border border-obsidian-750"
                  >
                    {ex}
                  </button>
                ))}
              </div>
              {budgetAccounts.length > 1 && (
                <select
                  value={accountId ?? ''}
                  onChange={(e) => setAccountId(e.target.value ? Number(e.target.value) : null)}
                  className="text-[11px] bg-obsidian-950 border border-obsidian-750 rounded-lg px-2 py-1 text-slate-300"
                  aria-label="Compte débité"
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
            <p className="text-[10px] text-slate-500 mt-3">
              L'IA reconnaît le commerçant, le montant, la date et la catégorie. <kbd className="font-mono">Entrée</kbd> pour
              valider, <kbd className="font-mono">Échap</kbd> pour fermer.
            </p>
          </form>
        </div>
      )}
    </>
  );
};

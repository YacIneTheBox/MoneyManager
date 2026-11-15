import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Check, CalendarClock } from 'lucide-react';
import { BudgetScopeMode, Transaction } from '../../types';
import { BUDGET_SCOPE_OPTIONS, budgetScopeOf } from './budgetScope';

interface Props {
  tx: Transaction;
  onSelect: (mode: BudgetScopeMode) => void;
}

/** Bouton + menu pour choisir à quel cycle budgétaire une opération est rattachée. */
export const BudgetScopeMenu: React.FC<Props> = ({ tx, onSelect }) => {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ top: number; right: number } | null>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const current = budgetScopeOf(tx);

  // Le menu est rendu dans <body> en position fixe : il n'est pas rogné par le tableau défilant
  useLayoutEffect(() => {
    if (!open || !buttonRef.current) return;
    const rect = buttonRef.current.getBoundingClientRect();
    const menuHeight = menuRef.current?.offsetHeight ?? 230;
    const below = rect.bottom + 4;
    const top = below + menuHeight > window.innerHeight - 8 ? Math.max(8, rect.top - 4 - menuHeight) : below;
    setPos({ top, right: Math.max(8, window.innerWidth - rect.right) });
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (!menuRef.current?.contains(target) && !buttonRef.current?.contains(target)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false);
    const close = () => setOpen(false);
    window.addEventListener('mousedown', onDown);
    window.addEventListener('keydown', onKey);
    window.addEventListener('resize', close);
    window.addEventListener('scroll', close, true);
    return () => {
      window.removeEventListener('mousedown', onDown);
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('resize', close);
      window.removeEventListener('scroll', close, true);
    };
  }, [open]);

  return (
    <>
      <button
        ref={buttonRef}
        onClick={() => setOpen((o) => !o)}
        title="Rattacher à un autre cycle ou exclure du budget"
        aria-label="Portée budgétaire de l'opération"
        aria-haspopup="menu"
        aria-expanded={open}
        className={`p-1.5 rounded hover:bg-obsidian-800 transition ${
          current !== 'normal' ? 'text-gold-400' : 'text-slate-400 hover:text-gold-400'
        }`}
      >
        <CalendarClock className="w-3.5 h-3.5" />
      </button>

      {open &&
        createPortal(
        <div
          ref={menuRef}
          role="menu"
          style={{ position: 'fixed', top: pos?.top ?? -9999, right: pos?.right ?? 0 }}
          className="z-[55] w-72 bg-obsidian-900 border border-obsidian-750 rounded-xl shadow-2xl p-1.5 text-left animate-toast-in"
        >
          <p className="px-2.5 pt-1.5 pb-2 text-[10px] font-mono uppercase tracking-wider text-slate-500">
            Portée budgétaire
          </p>
          {BUDGET_SCOPE_OPTIONS.map((opt) => (
            <button
              key={opt.mode}
              role="menuitemradio"
              aria-checked={current === opt.mode}
              onClick={() => {
                setOpen(false);
                if (opt.mode !== current) onSelect(opt.mode);
              }}
              className="w-full flex items-start gap-2 px-2.5 py-2 rounded-lg hover:bg-obsidian-800 transition text-left"
            >
              <Check className={`w-3.5 h-3.5 mt-0.5 shrink-0 ${current === opt.mode ? 'text-gold-400' : 'invisible'}`} />
              <span>
                <span className="block text-xs font-semibold text-slate-200">{opt.label}</span>
                <span className="block text-[10px] text-slate-500 leading-snug">{opt.hint}</span>
              </span>
            </button>
          ))}
        </div>,
          document.body
        )}
    </>
  );
};

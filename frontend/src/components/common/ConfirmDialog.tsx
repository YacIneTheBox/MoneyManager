import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { AlertTriangle, HelpCircle } from 'lucide-react';

export interface ConfirmOptions {
  title: string;
  message?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  /** Action destructive : bouton rouge */
  danger?: boolean;
}

type ConfirmFn = (options: ConfirmOptions) => Promise<boolean>;

const ConfirmContext = createContext<ConfirmFn | null>(null);

/** Remplace window.confirm() par une boîte de dialogue au style de l'application. */
export const ConfirmProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [options, setOptions] = useState<ConfirmOptions | null>(null);
  const resolver = useRef<((value: boolean) => void) | null>(null);
  const confirmButton = useRef<HTMLButtonElement>(null);

  const confirm = useCallback<ConfirmFn>((opts) => {
    resolver.current?.(false);
    setOptions(opts);
    return new Promise<boolean>((resolve) => {
      resolver.current = resolve;
    });
  }, []);

  const close = useCallback((value: boolean) => {
    resolver.current?.(value);
    resolver.current = null;
    setOptions(null);
  }, []);

  useEffect(() => {
    if (!options) return;
    confirmButton.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [options, close]);

  return (
    <ConfirmContext.Provider value={confirm}>
      {children}
      {options && (
        <div
          className="fixed inset-0 z-[70] flex items-center justify-center bg-obsidian-950/80 backdrop-blur-sm p-4 animate-fade-in"
          onMouseDown={(e) => e.target === e.currentTarget && close(false)}
        >
          <div
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="confirm-title"
            className="w-full max-w-sm bg-obsidian-900 border border-obsidian-750 rounded-2xl p-5 shadow-2xl animate-toast-in"
          >
            <div className="flex items-start gap-3">
              <div
                className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 ${
                  options.danger ? 'bg-rose-500/15 text-rose-400' : 'bg-gold-400/15 text-gold-400'
                }`}
              >
                {options.danger ? <AlertTriangle className="w-4 h-4" /> : <HelpCircle className="w-4 h-4" />}
              </div>
              <div className="min-w-0">
                <h2 id="confirm-title" className="text-sm font-bold text-white">
                  {options.title}
                </h2>
                {options.message && <p className="text-xs text-slate-400 mt-1 leading-relaxed">{options.message}</p>}
              </div>
            </div>
            <div className="flex justify-end gap-2 mt-5">
              <button
                onClick={() => close(false)}
                className="px-3.5 py-2 rounded-xl text-xs font-semibold text-slate-300 bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 transition"
              >
                {options.cancelLabel ?? 'Annuler'}
              </button>
              <button
                ref={confirmButton}
                onClick={() => close(true)}
                className={`px-3.5 py-2 rounded-xl text-xs font-bold transition ${
                  options.danger
                    ? 'bg-rose-500 hover:bg-rose-400 text-white'
                    : 'bg-gold-500 hover:bg-gold-400 text-obsidian-950'
                }`}
              >
                {options.confirmLabel ?? 'Confirmer'}
              </button>
            </div>
          </div>
        </div>
      )}
    </ConfirmContext.Provider>
  );
};

export const useConfirm = (): ConfirmFn => {
  const ctx = useContext(ConfirmContext);
  if (!ctx) throw new Error('useConfirm doit être utilisé à l’intérieur d’un ConfirmProvider');
  return ctx;
};

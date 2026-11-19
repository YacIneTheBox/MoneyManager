import React from 'react';
import { useBudget } from '../../context/BudgetContext';
import { Lock, RefreshCw, ShieldCheck, Sparkles, Zap } from 'lucide-react';
import { openAssistant } from '../assistant/assistantEvents';

export const Header: React.FC = () => {
  const { budget, syncing, syncBudget, vaultHasPassword, lockVault } = useBudget();

  const cycleText = budget?.cycle_start && budget?.cycle_end
    ? `${budget.cycle_start} → ${budget.cycle_end}`
    : 'Cycle en cours';

  return (
    <header className="sticky top-0 z-40 bg-obsidian-900/90 backdrop-blur-md border-b border-obsidian-800">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
        {/* Brand */}
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-gold-600 via-gold-400 to-amber-200 flex items-center justify-center shadow-lg shadow-gold-500/20 text-obsidian-950 font-black">
            <Zap className="w-5 h-5 fill-obsidian-950 stroke-obsidian-950" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-extrabold text-lg tracking-tight text-white">
                Aura<span className="text-gold-400">Money</span>
              </span>
              <span
                className="hidden sm:inline-block text-[11px] font-mono px-2 py-0.5 rounded-full bg-gold-400/10 text-gold-300 border border-gold-400/20"
              >
                {cycleText}
              </span>
            </div>
            <p className="text-[11px] text-slate-400 hidden sm:block">
              Budget dynamique, Smart Rollover &amp; Prédictions
            </p>
          </div>
        </div>

        {/* Sync & Vault Controls */}
        <div className="flex items-center gap-2 sm:gap-3">
          <button
            onClick={openAssistant}
            title="Poser une question sur ton budget (Ctrl+K)"
            className="text-[11px] px-2.5 py-1.5 rounded-lg bg-gold-400/10 hover:bg-gold-400/20 text-gold-300 border border-gold-400/30 flex items-center gap-1.5 transition"
          >
            <Sparkles className="w-3.5 h-3.5 text-gold-400" />
            <span className="font-semibold">Demander à Aura</span>
            <kbd className="hidden md:inline font-mono text-[10px] text-gold-400/70 ml-0.5">Ctrl K</kbd>
          </button>
          {vaultHasPassword && (
            <button
              onClick={() => lockVault()}
              title="Verrouiller immédiatement la session et masquer vos finances"
              className="text-[11px] px-2.5 py-1.5 rounded-lg bg-amber-500/10 hover:bg-amber-500/20 text-amber-300 border border-amber-500/30 flex items-center gap-1.5 transition cursor-pointer"
            >
              <Lock className="w-3.5 h-3.5 text-amber-400" />
              <span className="font-semibold">Verrouiller l'écran</span>
            </button>
          )}

          <div className="text-[11px] px-2.5 py-1 rounded-full bg-obsidian-850 text-slate-400 border border-obsidian-750 flex items-center gap-1.5">
            <span
              className={`w-1.5 h-1.5 rounded-full ${
                syncing ? 'bg-amber-400 animate-spin' : 'bg-emerald-400 animate-pulse'
              }`}
            />
            <span>{syncing ? 'Synchronisation...' : 'Synchronisé'}</span>
          </div>

          <button
            onClick={() => syncBudget()}
            disabled={syncing}
            title="Actualiser le budget"
            className="p-2 rounded-lg bg-obsidian-850 hover:bg-obsidian-800 text-slate-300 hover:text-gold-400 border border-obsidian-750 transition disabled:opacity-50"
          >
            <RefreshCw className={`w-4 h-4 ${syncing ? 'animate-spin text-gold-400' : ''}`} />
          </button>
        </div>
      </div>
    </header>
  );
};

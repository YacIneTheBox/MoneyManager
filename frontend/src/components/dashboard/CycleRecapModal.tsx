import React, { useEffect, useState } from 'react';
import { Award, Coins, Loader2, Sparkles, TrendingDown, TrendingUp, X } from 'lucide-react';
import { api } from '../../services/api';
import { CycleRecapResponse } from '../../types';

interface CycleRecapModalProps {
  onClose: () => void;
}

export const CycleRecapModal: React.FC<CycleRecapModalProps> = ({ onClose }) => {
  const [offset, setOffset] = useState<0 | -1>(0);
  const [recap, setRecap] = useState<CycleRecapResponse | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    setLoading(true);
    api
      .getCycleRecap(offset)
      .then((res) => active && setRecap(res))
      .catch(() => {})
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [offset]);

  return (
    <div
      className="fixed inset-0 z-[68] flex items-center justify-center bg-obsidian-950/70 backdrop-blur-sm p-4 animate-fade-in"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Bilan du cycle budgétaire"
        className="w-full max-w-2xl bg-obsidian-900 border border-obsidian-800 rounded-3xl p-6 sm:p-7 shadow-2xl space-y-5 text-xs max-h-[90vh] overflow-y-auto"
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-full bg-gold-500 text-white flex items-center justify-center">
              <Sparkles className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-base font-extrabold text-white">Aura Replay — Bilan du cycle</h3>
              {recap && (
                <p className="text-[11px] text-slate-400">
                  Du {recap.cycle_start} au {recap.cycle_end} {recap.is_complete ? '· Clôturé' : '· En cours'}
                </p>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2">
            <div className="inline-flex rounded-full bg-obsidian-850 border border-obsidian-800 p-0.5">
              <button
                type="button"
                onClick={() => setOffset(0)}
                className={`px-3 py-1 rounded-full font-semibold transition ${
                  offset === 0 ? 'bg-obsidian-900 text-white shadow-sm' : 'text-slate-400 hover:text-white'
                }`}
              >
                Ce cycle
              </button>
              <button
                type="button"
                onClick={() => setOffset(-1)}
                className={`px-3 py-1 rounded-full font-semibold transition ${
                  offset === -1 ? 'bg-obsidian-900 text-white shadow-sm' : 'text-slate-400 hover:text-white'
                }`}
              >
                Cycle précédent
              </button>
            </div>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-full text-slate-400 hover:text-white hover:bg-obsidian-850"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {loading || !recap ? (
          <div className="py-16 flex flex-col items-center justify-center gap-2 text-slate-400">
            <Loader2 className="w-6 h-6 animate-spin text-gold-400" />
            <span>Calcul de ton bilan…</span>
          </div>
        ) : (
          <>
            {/* Fait marquant */}
            <div className="p-4 rounded-2xl bg-gold-50 border border-gold-200 text-gold-400 font-semibold flex items-center justify-between gap-4">
              <span>{recap.highlight}</span>
              <span className="shrink-0 inline-flex items-center gap-1 px-3 py-1 rounded-full bg-obsidian-900 border border-obsidian-800 text-white font-mono font-extrabold">
                <Award className="w-3.5 h-3.5 text-gold-400" />
                {recap.regularity_score}/100
              </span>
            </div>

            {/* 4 indicateurs clés */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="p-3.5 rounded-2xl bg-obsidian-850 border border-obsidian-800">
                <span className="text-[11px] text-slate-400 block">Dépenses nettes</span>
                <span className="text-lg font-extrabold text-white font-mono tabular-nums block mt-0.5">
                  {recap.total_spent.toFixed(2)} €
                </span>
                <span className="text-[10px] text-slate-500">{recap.transaction_count} opérations</span>
              </div>

              <div className="p-3.5 rounded-2xl bg-obsidian-850 border border-obsidian-800">
                <span className="text-[11px] text-slate-400 block">Épargne dégagée</span>
                <span
                  className={`text-lg font-extrabold font-mono tabular-nums block mt-0.5 ${
                    recap.net_savings_achieved >= 0 ? 'text-emerald-400' : 'text-rose-400'
                  }`}
                >
                  {recap.net_savings_achieved.toFixed(0)} €
                </span>
                <span className="text-[10px] text-slate-500">{recap.savings_rate_achieved}% du revenu</span>
              </div>

              <div className="p-3.5 rounded-2xl bg-obsidian-850 border border-obsidian-800">
                <span className="text-[11px] text-slate-400 block">Médiane / jour</span>
                <span className="text-lg font-extrabold text-white font-mono tabular-nums block mt-0.5">
                  {recap.median_daily_spend.toFixed(2)} €
                </span>
                <span className="text-[10px] text-slate-500 flex items-center gap-1">
                  <Coins className="w-3 h-3 text-gold-400" />+{recap.round_up_savings.toFixed(2)} € arrondis
                </span>
              </div>

              <div className="p-3.5 rounded-2xl bg-obsidian-850 border border-obsidian-800">
                <span className="text-[11px] text-slate-400 block">Vs cycle précédent</span>
                {recap.vs_previous_percent !== null ? (
                  <>
                    <span
                      className={`text-lg font-extrabold font-mono tabular-nums flex items-center gap-1 mt-0.5 ${
                        recap.vs_previous_percent <= 0 ? 'text-emerald-400' : 'text-amber-400'
                      }`}
                    >
                      {recap.vs_previous_percent <= 0 ? (
                        <TrendingDown className="w-4 h-4" />
                      ) : (
                        <TrendingUp className="w-4 h-4" />
                      )}
                      {recap.vs_previous_percent > 0 ? '+' : ''}
                      {recap.vs_previous_percent}%
                    </span>
                    <span className="text-[10px] text-slate-500">Avant : {recap.previous_cycle_spent.toFixed(0)} €</span>
                  </>
                ) : (
                  <span className="text-sm font-bold text-slate-400 block mt-1">—</span>
                )}
              </div>
            </div>

            {/* Top catégories & Top commerçants */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="p-4 rounded-2xl bg-obsidian-850/60 border border-obsidian-800 space-y-2.5">
                <h4 className="font-bold text-white">Principaux postes</h4>
                {recap.top_categories.length > 0 ? (
                  recap.top_categories.map((c) => (
                    <div key={c.label} className="space-y-1">
                      <div className="flex justify-between">
                        <span className="font-medium text-slate-200">{c.label}</span>
                        <span className="font-mono font-semibold text-white">
                          {c.amount.toFixed(2)} € ({c.share_percent}%)
                        </span>
                      </div>
                      <div className="h-1.5 rounded-full bg-obsidian-800 overflow-hidden">
                        <div className="h-full rounded-full bg-gold-500" style={{ width: `${Math.min(100, c.share_percent)}%` }} />
                      </div>
                    </div>
                  ))
                ) : (
                  <p className="text-slate-400">Aucune donnée sur cette période.</p>
                )}
              </div>

              <div className="p-4 rounded-2xl bg-obsidian-850/60 border border-obsidian-800 space-y-2.5">
                <h4 className="font-bold text-white">Top commerçants</h4>
                {recap.top_merchants.length > 0 ? (
                  recap.top_merchants.map((m, i) => (
                    <div key={m.label} className="flex items-center justify-between py-1 border-b last:border-b-0 border-obsidian-800">
                      <span className="text-slate-200 font-medium truncate pr-2">
                        <span className="text-slate-400 font-mono mr-1.5">{i + 1}.</span>
                        {m.label}
                      </span>
                      <span className="font-mono font-bold text-white shrink-0">{m.amount.toFixed(2)} €</span>
                    </div>
                  ))
                ) : (
                  <p className="text-slate-400">Aucune opération sur cette période.</p>
                )}
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
};

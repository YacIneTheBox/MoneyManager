import React, { useState } from 'react';
import { useBudget } from '../../context/BudgetContext';
import { api } from '../../services/api';
import {
  Wallet,
  TrendingUp,
  Clock,
  Calendar,
  Send,
  PiggyBank,
  CheckCircle,
  AlertTriangle,
  Flame,
} from 'lucide-react';

export const DashboardTab: React.FC<{ onNavigateToTab: (tab: any) => void }> = ({
  onNavigateToTab,
}) => {
  const { budget, settings, transactions, calendarEvents, syncBudget, showNotification, importAccountId } = useBudget();
  const [quickInput, setQuickInput] = useState('');
  const [isClassifying, setIsClassifying] = useState(false);

  const handleQuickClassify = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!quickInput.trim()) return;

    try {
      setIsClassifying(true);
      const res = await api.classifyTransaction(quickInput.trim(), undefined, importAccountId);
      showNotification(
        `Transaction enregistrée : ${res.clean_merchant} (-${res.amount.toFixed(2)} €)`,
        'success'
      );
      setQuickInput('');
      await syncBudget();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de classification', 'error');
    } finally {
      setIsClassifying(false);
    }
  };

  const dailyLimit = budget?.daily_liquid_limit ?? 0;
  const hasDeficit = Boolean(budget?.daily_deficit && budget.daily_deficit > 0);
  const bankBalance = settings?.current_bank_balance ?? 0;
  const remainingPool = budget?.remaining_liquid_pool ?? 0;
  const remainingDays = budget?.remaining_days_in_cycle ?? 30;

  // Calcul du pourcentage écoulé du cycle
  const daysInMonth = 30;
  const daysElapsed = Math.max(1, daysInMonth - remainingDays);
  const cycleProgressPct = Math.min(100, Math.max(0, Math.round((daysElapsed / daysInMonth) * 100)));

  return (
    <div className="space-y-6">
      {/* HERO SECTION : 2 Colonnes */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* CARTE CENTRALE : Reste à Vivre Quotidien */}
        <div className="lg:col-span-7 bg-gradient-to-br from-obsidian-900 via-obsidian-850 to-obsidian-900 rounded-2xl p-6 border border-gold-400/25 glow-gold-subtle relative overflow-hidden flex flex-col justify-between">
          <div className="absolute top-0 right-0 w-64 h-64 bg-gold-400/5 rounded-full blur-3xl pointer-events-none" />

          <div>
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-2">
                <span className={`w-2.5 h-2.5 rounded-full ${hasDeficit ? 'bg-rose-400' : 'bg-gold-400'} animate-pulse`} />
                <span className="text-xs font-bold uppercase tracking-wider text-gold-400 font-mono">
                  Dotation Journalière Intelligente
                </span>
              </div>
              <button
                onClick={() => onNavigateToTab('settings')}
                title="Changer le mode de report dans les paramètres"
                className="text-[11px] font-mono px-2.5 py-1 rounded-full bg-obsidian-800 hover:bg-obsidian-750 text-gold-300 border border-obsidian-750 hover:border-gold-400/40 transition cursor-pointer"
              >
                Mode : {budget?.rollover_mode === 'smooth' ? 'Lissage' : budget?.rollover_mode === 'carry_over' ? 'Report Direct' : 'Épargne Forcée'}
              </button>
            </div>

            <div className="flex items-baseline gap-2 mb-2">
              <span className={`text-4xl sm:text-6xl font-black font-mono tracking-tight ${hasDeficit ? 'text-rose-400' : 'text-white'}`}>
                {dailyLimit.toFixed(2)}
              </span>
              <span className="text-2xl sm:text-3xl font-extrabold text-gold-400">€</span>
              <span className="text-xs text-slate-400 ml-1">/ jour jusqu'à la paie</span>
            </div>

            {hasDeficit ? (
              <div className="mb-5 p-3 rounded-xl bg-rose-950/40 border border-rose-500/30 flex items-start gap-2.5 text-xs text-rose-300">
                <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
                <div>
                  <span className="font-bold block">
                    Dotation plafonnée à 0,00 € : Dépassement de {budget?.daily_deficit?.toFixed(2)} € sur les jours passés
                  </span>
                  <p className="text-[11px] opacity-90 mt-0.5 leading-relaxed">
                    Vos dépenses précédentes ont dépassé le rythme journalier prévu. En mode '{budget?.rollover_mode}',
                    ce déficit est d'abord absorbé avant de débloquer de nouveaux fonds.
                  </p>
                </div>
              </div>
            ) : (
              <p className="text-xs text-slate-400 mb-6 max-w-lg">
                Montant libre à dépenser aujourd'hui sans entamer votre épargne cible ni vos réserves de factures.
              </p>
            )}
          </div>

          {/* DÉCOMPOSITION DU SMART ROLLOVER & BURN RATE */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 pt-4 border-t border-obsidian-750/80 text-xs">
            <div className="bg-obsidian-950/60 p-2.5 rounded-xl border border-obsidian-750">
              <span className="text-slate-400 text-[10px] block">Dotation de base</span>
              <span className="font-mono font-bold text-slate-200">
                {(budget?.base_daily_allowance ?? 0).toFixed(2)} €/j
              </span>
            </div>

            <div className="bg-obsidian-950/60 p-2.5 rounded-xl border border-obsidian-750">
              <span className="text-slate-400 text-[10px] block">Surplus de report</span>
              <span
                className={`font-mono font-bold ${
                  (budget?.accumulated_rollover_surplus ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {(budget?.accumulated_rollover_surplus ?? 0) > 0 ? '+' : ''}
                {(budget?.accumulated_rollover_surplus ?? 0).toFixed(2)} €
              </span>
            </div>

            <div className="bg-obsidian-950/60 p-2.5 rounded-xl border border-obsidian-750">
              <span className="text-slate-400 text-[10px] block">Micro-épargne (Arrondis)</span>
              <span className="font-mono font-bold text-gold-300">
                +{(budget?.round_up_savings_total ?? 0).toFixed(2)} €
              </span>
            </div>

            <div className="bg-obsidian-950/60 p-2.5 rounded-xl border border-obsidian-750">
              <span className="text-slate-400 text-[10px] block flex items-center gap-1">
                <Flame className="w-3 h-3 text-amber-400" />
                Burn Rate Médian
              </span>
              <span className="font-mono font-bold text-slate-200">
                {(budget?.median_daily_spend ?? 0).toFixed(2)} €/j
              </span>
            </div>
          </div>
        </div>

        {/* CARTE SOLDE & TRAJECTOIRE DU CYCLE */}
        <div className="lg:col-span-5 bg-obsidian-900 rounded-2xl p-6 border border-obsidian-800 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-4">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-400 font-mono">
                Solde &amp; Enveloppe
              </span>
              <span className="text-xs text-slate-400 flex items-center gap-1">
                <Clock className="w-3.5 h-3.5 text-gold-400" />
                {remainingDays} jours restants
              </span>
            </div>

            <div className="grid grid-cols-2 gap-4 mb-6">
              <div>
                <span className="text-xs text-slate-400 block mb-1">Solde Bancaire Actuel</span>
                <span className="text-2xl font-bold font-mono text-white">
                  {bankBalance.toFixed(2)} €
                </span>
              </div>
              <div>
                <span className="text-xs text-slate-400 block mb-1">Poche Liquide Restante</span>
                <span
                  className={`text-2xl font-bold font-mono ${
                    remainingPool >= 0 ? 'text-emerald-400' : 'text-rose-400'
                  }`}
                >
                  {remainingPool.toFixed(2)} €
                </span>
              </div>
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between text-xs text-slate-400 mb-2">
              <span>Progression du cycle budgétaire</span>
              <span className="font-mono">{cycleProgressPct}%</span>
            </div>
            <div className="w-full bg-obsidian-800 h-2 rounded-full overflow-hidden mb-4">
              <div
                className="bg-gradient-to-r from-gold-500 to-amber-300 h-full rounded-full transition-all duration-500"
                style={{ width: `${cycleProgressPct}%` }}
              />
            </div>

            <div className="bg-obsidian-850 p-3 rounded-xl border border-obsidian-750 text-xs flex items-center justify-between">
              <span className="text-slate-400">Épargne sécurisée du cycle</span>
              <span className="font-mono font-bold text-emerald-400">
                {(budget?.total_savings_amount ?? 0).toFixed(2)} €
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* BARRE D'ACTION RAPIDE (SAISIE INSTANTANÉE) */}
      <div className="bg-obsidian-900 rounded-2xl p-4 sm:p-5 border border-obsidian-800 shadow-lg">
        <form onSubmit={handleQuickClassify} className="flex flex-col sm:flex-row gap-3">
          <div className="flex-1 relative">
            <input
              type="text"
              value={quickInput}
              onChange={(e) => setQuickInput(e.target.value)}
              placeholder="Ex: Boulangerie 4.20€, Carrefour 35€ 28/10, Restaurant 25€..."
              className="w-full bg-obsidian-950 border border-obsidian-750 focus:border-gold-400 focus:ring-1 focus:ring-gold-400 text-sm text-slate-100 rounded-xl px-4 py-3 placeholder:text-slate-500 outline-none transition font-sans"
            />
          </div>
          <button
            type="submit"
            disabled={isClassifying || !quickInput.trim()}
            className="px-6 py-3 rounded-xl bg-gradient-to-r from-gold-500 to-gold-400 hover:from-gold-400 hover:to-amber-300 text-obsidian-950 font-bold text-xs flex items-center justify-center gap-2 shadow-lg shadow-gold-500/20 transition disabled:opacity-50 disabled:cursor-not-allowed shrink-0"
          >
            <Send className="w-3.5 h-3.5" />
            <span>{isClassifying ? 'Classification IA...' : 'Enregistrer la dépense'}</span>
          </button>
        </form>
      </div>

      {/* DOUBLE SECTION : DERNIÈRES OPÉRATIONS & PROCHAINS ÉVÉNEMENTS */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Dernières Dépenses */}
        <div className="bg-obsidian-900 rounded-2xl p-5 border border-obsidian-800">
          <div className="flex items-center justify-between mb-4">
            <h3 className="font-bold text-sm text-white flex items-center gap-2">
              <Wallet className="w-4 h-4 text-gold-400" />
              Dernières Opérations
            </h3>
            <button
              onClick={() => onNavigateToTab('transactions')}
              className="text-xs text-gold-400 hover:underline"
            >
              Voir tout ({transactions.length})
            </button>
          </div>

          <div className="space-y-2">
            {transactions.slice(0, 5).map((tx) => (
              <div
                key={tx.id}
                className="flex items-center justify-between p-3 rounded-xl bg-obsidian-850/60 border border-obsidian-800 hover:border-obsidian-700 transition text-xs"
              >
                <div>
                  <span className="font-semibold text-slate-200 block">{tx.clean_merchant}</span>
                  <div className="flex items-center gap-2 text-[10px] text-slate-400 mt-0.5">
                    <span>{tx.date}</span>
                    <span>&bull;</span>
                    <span className="px-1.5 py-0.2 rounded bg-obsidian-750 text-slate-300 font-mono">
                      {tx.category}
                    </span>
                  </div>
                </div>
                <span className="font-mono font-bold text-slate-100 text-sm">
                  -{tx.amount.toFixed(2)} €
                </span>
              </div>
            ))}

            {transactions.length === 0 && (
              <p className="text-xs text-slate-500 text-center py-6">
                Aucune transaction enregistrée pour ce cycle.
              </p>
            )}
          </div>
        </div>

        {/* Événements à Venir */}
        <div className="bg-obsidian-900 rounded-2xl p-5 border border-obsidian-800">
          <div className="flex items-center justify-between mb-4">
            <h3 className="font-bold text-sm text-white flex items-center gap-2">
              <Calendar className="w-4 h-4 text-gold-400" />
              Sorties Prévues au Calendrier
            </h3>
            <button
              onClick={() => onNavigateToTab('calendar')}
              className="text-xs text-gold-400 hover:underline"
            >
              Gérer le calendrier
            </button>
          </div>

          <div className="space-y-2">
            {calendarEvents.slice(0, 5).map((ev) => (
              <div
                key={ev.id}
                className="flex items-center justify-between p-3 rounded-xl bg-obsidian-850/60 border border-obsidian-800 hover:border-obsidian-700 transition text-xs"
              >
                <div>
                  <span className="font-semibold text-slate-200 block">{ev.title}</span>
                  <span className="text-[10px] text-slate-400">{ev.date}</span>
                </div>
                <div className="text-right">
                  <span className="font-mono font-bold text-gold-400 block">
                    {ev.estimated_cost > 0 ? `~${ev.estimated_cost.toFixed(2)} €` : 'Gratuit'}
                  </span>
                  <span className="text-[9px] text-slate-500">Estimé par IA</span>
                </div>
              </div>
            ))}

            {calendarEvents.length === 0 && (
              <p className="text-xs text-slate-500 text-center py-6">
                Aucun événement prévu pour le moment.
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};

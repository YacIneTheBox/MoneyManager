import React, { useState } from 'react';
import { useBudget } from '../../context/BudgetContext';
import { openQuickAdd } from '../common/quickAdd';
import { BalanceChart } from './BalanceChart';
import { budgetScopeBadge, countsInBudgetOn } from '../transactions/budgetScope';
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
  Plus,
  ArrowRight,
} from 'lucide-react';

const localIsoDate = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

const formatShortDate = (iso: string) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString('fr-FR', { weekday: 'short', day: 'numeric', month: 'short' });

const DashboardSkeleton: React.FC = () => (
  <div className="space-y-6" aria-busy="true" aria-label="Chargement du tableau de bord">
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
      <div className="lg:col-span-7 skeleton h-72" />
      <div className="lg:col-span-5 skeleton h-72" />
    </div>
    <div className="skeleton h-20" />
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <div className="skeleton h-64" />
      <div className="skeleton h-64" />
    </div>
  </div>
);

export const DashboardTab: React.FC<{ onNavigateToTab: (tab: any) => void }> = ({
  onNavigateToTab,
}) => {
  const { budget, settings, transactions, calendarEvents, addQuickExpense } = useBudget();
  const [quickInput, setQuickInput] = useState('');
  const [isClassifying, setIsClassifying] = useState(false);

  const handleQuickClassify = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!quickInput.trim()) return;
    setIsClassifying(true);
    const ok = await addQuickExpense(quickInput);
    setIsClassifying(false);
    if (ok) setQuickInput('');
  };

  if (!budget) return <DashboardSkeleton />;

  const dailyLimit = budget.daily_liquid_limit ?? 0;
  const hasDeficit = Boolean(budget.daily_deficit && budget.daily_deficit > 0);
  const bankBalance = settings?.current_bank_balance ?? 0;
  const remainingPool = budget.remaining_liquid_pool ?? 0;
  const remainingDays = budget.remaining_days_in_cycle ?? 0;

  // Ce qu'il reste à dépenser aujourd'hui : la dotation du jour ne tient pas compte des dépenses du jour
  const todayIso = localIsoDate(new Date());
  const spentToday = transactions
    .filter((t) => countsInBudgetOn(t, todayIso))
    .reduce((sum, t) => sum + t.amount, 0);
  const leftToday = Math.max(0, dailyLimit - spentToday);
  const overToday = Math.max(0, spentToday - dailyLimit);
  const todayPct = dailyLimit > 0 ? Math.min(100, Math.round((spentToday / dailyLimit) * 100)) : spentToday > 0 ? 100 : 0;
  const todayTone = overToday > 0 ? 'rose' : todayPct >= 75 ? 'amber' : 'emerald';

  // Progression réelle du cycle de paie (et non un mois fixe de 30 jours)
  const cycleLength =
    budget.cycle_start && budget.cycle_end
      ? Math.max(
          1,
          Math.round((new Date(budget.cycle_end).getTime() - new Date(budget.cycle_start).getTime()) / 86_400_000) + 1
        )
      : 30;
  const cycleProgressPct = Math.min(100, Math.max(0, Math.round(((cycleLength - remainingDays) / cycleLength) * 100)));

  const upcomingEvents = calendarEvents
    .filter((ev) => ev.date >= todayIso)
    .sort((a, b) => a.date.localeCompare(b.date))
    .slice(0, 5);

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
                Mode : {budget.rollover_mode === 'smooth' ? 'Lissage' : budget.rollover_mode === 'carry_over' ? 'Report Direct' : 'Épargne Forcée'}
              </button>
            </div>

            <span className="text-xs text-slate-400 block mb-1">Il te reste aujourd'hui</span>
            <div className="flex items-baseline gap-2 mb-3">
              <span
                className={`text-5xl sm:text-6xl font-black font-mono tracking-tight ${
                  overToday > 0 || hasDeficit ? 'text-rose-400' : 'text-white'
                }`}
              >
                {leftToday.toFixed(2)}
              </span>
              <span className="text-2xl sm:text-3xl font-extrabold text-gold-400">€</span>
            </div>

            <div className="mb-3 max-w-lg">
              <div className="w-full bg-obsidian-800 h-2 rounded-full overflow-hidden">
                <div
                  className={`h-full rounded-full transition-all duration-500 ${
                    todayTone === 'rose' ? 'bg-rose-400' : todayTone === 'amber' ? 'bg-amber-400' : 'bg-emerald-400'
                  }`}
                  style={{ width: `${todayPct}%` }}
                />
              </div>
              <div className="flex justify-between text-[11px] text-slate-400 mt-1.5 font-mono">
                <span>
                  Dépensé aujourd'hui : <span className="text-slate-200 font-bold">{spentToday.toFixed(2)} €</span>
                </span>
                <span>
                  Dotation du jour : <span className="text-slate-200 font-bold">{dailyLimit.toFixed(2)} €</span>
                </span>
              </div>
              {overToday > 0 && (
                <p className="text-[11px] text-rose-300 mt-1.5">
                  Dépassement de {overToday.toFixed(2)} € aujourd'hui : il sera lissé sur les prochains jours.
                </p>
              )}
            </div>

            {hasDeficit ? (
              <div className="mb-5 p-3 rounded-xl bg-rose-950/40 border border-rose-500/30 flex items-start gap-2.5 text-xs text-rose-300">
                <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
                <div>
                  <span className="font-bold block">
                    Dotation plafonnée à 0,00 € : Dépassement de {budget.daily_deficit?.toFixed(2)} € sur les jours passés
                  </span>
                  <p className="text-[11px] opacity-90 mt-0.5 leading-relaxed">
                    Vos dépenses précédentes ont dépassé le rythme journalier prévu. En mode '{budget.rollover_mode}',
                    ce déficit est d'abord absorbé avant de débloquer de nouveaux fonds.
                  </p>
                </div>
              </div>
            ) : (
              <p className="text-xs text-slate-500 mb-5 max-w-lg">
                Sans entamer ton épargne cible ni tes réserves pour les factures, jusqu'à la paie.
              </p>
            )}
          </div>

          {/* DÉCOMPOSITION DU SMART ROLLOVER & BURN RATE */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 pt-4 border-t border-obsidian-750/80 text-xs">
            <div className="bg-obsidian-950/60 p-2.5 rounded-xl border border-obsidian-750">
              <span className="text-slate-400 text-[10px] block">Dotation de base</span>
              <span className="font-mono font-bold text-slate-200">
                {(budget.base_daily_allowance ?? 0).toFixed(2)} €/j
              </span>
            </div>

            <div className="bg-obsidian-950/60 p-2.5 rounded-xl border border-obsidian-750">
              <span className="text-slate-400 text-[10px] block">Surplus de report</span>
              <span
                className={`font-mono font-bold ${
                  (budget.accumulated_rollover_surplus ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {(budget.accumulated_rollover_surplus ?? 0) > 0 ? '+' : ''}
                {(budget.accumulated_rollover_surplus ?? 0).toFixed(2)} €
              </span>
            </div>

            <div className="bg-obsidian-950/60 p-2.5 rounded-xl border border-obsidian-750">
              <span className="text-slate-400 text-[10px] block">Micro-épargne (Arrondis)</span>
              <span className="font-mono font-bold text-gold-300">
                +{(budget.round_up_savings_total ?? 0).toFixed(2)} €
              </span>
            </div>

            <div className="bg-obsidian-950/60 p-2.5 rounded-xl border border-obsidian-750">
              <span className="text-slate-400 text-[10px] block flex items-center gap-1">
                <Flame className="w-3 h-3 text-amber-400" />
                Burn Rate Médian
              </span>
              <span className="font-mono font-bold text-slate-200">
                {(budget.median_daily_spend ?? 0).toFixed(2)} €/j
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
                {(budget.total_savings_amount ?? 0).toFixed(2)} €
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* ÉVOLUTION DU SOLDE SUR LE CYCLE */}
      <BalanceChart />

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
                    <span className="capitalize">{formatShortDate(tx.date)}</span>
                    <span>&bull;</span>
                    <span className="px-1.5 py-0.2 rounded bg-obsidian-750 text-slate-300 font-mono">
                      {tx.category}
                    </span>
                    {budgetScopeBadge(tx) && <span className="text-gold-300">{budgetScopeBadge(tx)}</span>}
                  </div>
                </div>
                <span className="font-mono font-bold text-slate-100 text-sm">
                  -{tx.amount.toFixed(2)} €
                </span>
              </div>
            ))}

            {transactions.length === 0 && (
              <div className="text-center py-6">
                <p className="text-xs text-slate-400">Aucune dépense enregistrée pour l'instant.</p>
                <p className="text-[11px] text-slate-500 mt-1 max-w-xs mx-auto">
                  Tape simplement « Boulangerie 4,20 » ou importe un relevé bancaire (PDF, CSV, capture).
                </p>
                <div className="mt-3 flex items-center justify-center gap-3">
                  <button
                    onClick={openQuickAdd}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-gold-500 hover:bg-gold-400 text-obsidian-950 text-xs font-bold"
                  >
                    <Plus className="w-3.5 h-3.5" /> Ajouter une dépense
                  </button>
                  <button
                    onClick={() => onNavigateToTab('transactions')}
                    className="text-xs font-semibold text-gold-400 hover:text-gold-300"
                  >
                    Importer un relevé
                  </button>
                </div>
              </div>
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
            {upcomingEvents.map((ev) => (
              <div
                key={ev.id}
                className="flex items-center justify-between p-3 rounded-xl bg-obsidian-850/60 border border-obsidian-800 hover:border-obsidian-700 transition text-xs"
              >
                <div>
                  <span className="font-semibold text-slate-200 block">{ev.title}</span>
                  <span className="text-[10px] text-slate-400 capitalize">{formatShortDate(ev.date)}</span>
                </div>
                <div className="text-right">
                  <span className="font-mono font-bold text-gold-400 block">
                    {ev.estimated_cost > 0 ? `~${ev.estimated_cost.toFixed(2)} €` : 'Gratuit'}
                  </span>
                  <span className="text-[9px] text-slate-500">Estimé par IA</span>
                </div>
              </div>
            ))}

            {upcomingEvents.length === 0 && (
              <div className="text-center py-6">
                <p className="text-xs text-slate-400">Rien de prévu d'ici la fin du mois.</p>
                <p className="text-[11px] text-slate-500 mt-1 max-w-xs mx-auto">
                  Ajoute tes sorties (anniversaire, resto, voyage) : l'IA estime leur coût et les met de côté à l'avance.
                </p>
                <button
                  onClick={() => onNavigateToTab('calendar')}
                  className="mt-3 inline-flex items-center gap-1.5 text-xs font-semibold text-gold-400 hover:text-gold-300"
                >
                  Planifier une sortie <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};

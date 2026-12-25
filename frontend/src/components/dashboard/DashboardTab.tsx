import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  ArrowRightLeft,
  Award,
  Calculator,
  Calendar,
  FileText,
  Heart,
  Landmark,
  Search,
  Send,
  ShoppingBag,
  Split,
  Tag,
  Train,
  Tv,
  Utensils,
} from 'lucide-react';
import { useBudget } from '../../context/BudgetContext';
import { openQuickAdd } from '../common/quickAdd';
import { TabId } from '../layout/NavigationTabs';
import { BudgetScopeMenu } from '../transactions/BudgetScopeMenu';
import { budgetScopeBadge, countsInBudgetOn, isCountedInCycle } from '../transactions/budgetScope';
import { SplitTransactionModal } from '../transactions/SplitTransactionModal';
import { CategoryType, Transaction, WeeklyOverviewResponse } from '../../types';
import { api } from '../../services/api';
import {
  CATEGORY_FR,
  formatDayGroupLabel,
  formatEur,
  formatSignedTx,
  isIncomeCreditTx,
} from '../../utils/format';

const localIsoDate = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

const formatShortDate = (iso: string) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' });

const CATEGORY_ICON: Record<CategoryType, React.ComponentType<{ className?: string }>> = {
  Groceries: ShoppingBag,
  Dining: Utensils,
  Transport: Train,
  Subscriptions: Tv,
  Entertainment: ShoppingBag,
  Health: Heart,
  Utilities: FileText,
  Shopping: ShoppingBag,
  Other: Tag,
};

const DashboardSkeleton: React.FC = () => (
  <div className="space-y-5" aria-busy="true" aria-label="Chargement de l'accueil">
    <div className="skeleton h-52" />
    <div className="skeleton h-14" />
    <div className="skeleton h-80" />
  </div>
);

export const DashboardTab: React.FC<{ onNavigateToTab: (tab: TabId) => void }> = ({
  onNavigateToTab,
}) => {
  const {
    budget,
    settings,
    transactions,
    calendarEvents,
    accounts,
    savingsGoals,
    addQuickExpense,
    updateSettings,
    setBudgetScope,
    privacyMode,
  } = useBudget();

  const [quickInput, setQuickInput] = useState('');
  const [isClassifying, setIsClassifying] = useState(false);
  const [showQuickSim, setShowQuickSim] = useState(false);
  const [quickSimAmount, setQuickSimAmount] = useState('85');
  const [splittingTx, setSplittingTx] = useState<Transaction | null>(null);
  const [txSearch, setTxSearch] = useState('');
  const [weeklyOverview, setWeeklyOverview] = useState<WeeklyOverviewResponse | null>(null);

  useEffect(() => {
    let active = true;
    api
      .getWeeklyOverview()
      .then((res) => {
        if (active) setWeeklyOverview(res);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [transactions]);

  const activeWeeklyBudgets = useMemo(
    () => (weeklyOverview?.weekly_budgets ?? []).filter((b) => b.is_active).slice(0, 3),
    [weeklyOverview]
  );

  const todayIso = localIsoDate(new Date());
  const primaryAccountId = accounts.find((a) => a.is_primary)?.id ?? null;
  const accountName = (id: number | null) =>
    accounts.find((a) => a.id === (id ?? primaryAccountId))?.name ?? 'Compte courant';

  const budgetAccountIds = useMemo(
    () => new Set(accounts.filter((a) => a.include_in_budget).map((a) => a.id)),
    [accounts]
  );

  const cycleTransactions = useMemo(() => {
    return transactions.filter((tx) => {
      if (!isCountedInCycle(tx, budget?.cycle_start, budget?.cycle_end)) return false;
      if (tx.account_id !== null && budgetAccountIds.size > 0 && !budgetAccountIds.has(tx.account_id)) {
        return false;
      }
      return true;
    });
  }, [transactions, budget?.cycle_start, budget?.cycle_end, budgetAccountIds]);

  const recentGroups = useMemo(() => {
    const q = txSearch.trim().toLowerCase();
    const list = cycleTransactions
      .filter((tx) => {
        if (!q) return true;
        const cat = (CATEGORY_FR[tx.category] ?? tx.category).toLowerCase();
        return (
          tx.clean_merchant.toLowerCase().includes(q) ||
          cat.includes(q) ||
          (tx.tags ?? []).some((t) => t.toLowerCase().includes(q))
        );
      })
      .slice(0, 15);

    const groups: { date: string; label: string; items: Transaction[] }[] = [];
    for (const tx of list) {
      let grp = groups.find((g) => g.date === tx.date);
      if (!grp) {
        grp = { date: tx.date, label: formatDayGroupLabel(tx.date, todayIso), items: [] };
        groups.push(grp);
      }
      grp.items.push(tx);
    }
    return groups;
  }, [cycleTransactions, txSearch, todayIso]);

  if (!budget) return <DashboardSkeleton />;

  const dailyLimit = budget.daily_liquid_limit ?? 0;
  const baseDaily = budget.base_daily_allowance ?? 0;
  const surplus = budget.accumulated_rollover_surplus ?? 0;
  const hasDeficit = Boolean(budget.daily_deficit && budget.daily_deficit > 0);
  const bankBalance = settings?.current_bank_balance ?? 0;
  const remainingPool = budget.remaining_liquid_pool ?? 0;
  const remainingDays = Math.max(1, budget.remaining_days_in_cycle ?? 1);
  const avgRemainingDaily =
    budget.average_remaining_daily ?? Math.round((Math.max(0, remainingPool) / remainingDays) * 100) / 100;
  const excludedCycleSpent = budget.excluded_cycle_spent ?? 0;

  const monthlyIncomeVal = budget.monthly_income ?? settings?.monthly_income ?? 0;
  const fixedBillsVal = budget.fixed_bills_total ?? settings?.fixed_bills ?? 0;
  const savingsVal = budget.total_savings_amount ?? 0;
  const spentCycleVal = budget.database_spent_total ?? 0;
  const roundUpVal = budget.round_up_savings_total ?? 0;
  const initialPoolVal =
    budget.initial_monthly_pool ?? Math.max(0, monthlyIncomeVal - fixedBillsVal - savingsVal - roundUpVal);

  const spentToday = transactions
    .filter((t) => countsInBudgetOn(t, todayIso) && !isIncomeCreditTx(t))
    .reduce((sum, t) => sum + t.amount, 0);
  const leftToday = Math.max(0, dailyLimit - spentToday);
  const overToday = Math.max(0, spentToday - dailyLimit);
  const todayPct =
    dailyLimit > 0 ? Math.min(100, Math.round((spentToday / dailyLimit) * 100)) : spentToday > 0 ? 100 : 0;

  const parsedSim = Math.max(0, parseFloat(quickSimAmount.replace(',', '.')) || 0);
  const simRemainingPool = remainingPool - parsedSim;
  const simNewDaily = Math.max(0, simRemainingPool / remainingDays);
  const simDrop = Math.max(0, dailyLimit - simNewDaily);
  const simVerdict: 'comfortable' | 'tight' | 'danger' =
    simRemainingPool < 0 || bankBalance - parsedSim < 0
      ? 'danger'
      : simNewDaily < baseDaily * 0.55 || (remainingPool > 0 && parsedSim > remainingPool * 0.35)
        ? 'tight'
        : 'comfortable';

  const upcomingEvents = calendarEvents
    .filter((ev) => ev.date >= todayIso)
    .sort((a, b) => a.date.localeCompare(b.date))
    .slice(0, 3);

  const savingsAccounts = accounts.filter((a) => !a.is_archived && !a.include_in_budget);
  const totalSavingsAccounts = savingsAccounts.reduce((s, a) => s + a.balance, 0);
  const topGoal = savingsGoals[0];

  const handleQuickClassify = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!quickInput.trim()) return;
    setIsClassifying(true);
    const ok = await addQuickExpense(quickInput);
    setIsClassifying(false);
    if (ok) setQuickInput('');
  };

  const toggleRolloverMode = () => {
    if (!settings) return;
    const next = settings.rollover_mode === 'carry_over' ? 'smooth' : 'carry_over';
    void updateSettings({ ...settings, rollover_mode: next });
  };

  return (
    <div className="space-y-5">
      {/* 1. REGISTRE DU MOIS : 3 colonnes claires séparées par un filet fin */}
      <section
        aria-label="Synthèse budgétaire du cycle"
        className="bg-obsidian-900 border border-obsidian-800 rounded-xl overflow-hidden grid grid-cols-1 lg:grid-cols-3 divide-y lg:divide-y-0 lg:divide-x divide-obsidian-800"
      >
        {/* Colonne A : Budget pour aujourd'hui */}
        <div className="p-5 flex flex-col justify-between gap-4">
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-xs font-semibold text-slate-400">Budget pour aujourd&apos;hui</h2>
              <button
                type="button"
                onClick={toggleRolloverMode}
                title="Basculer entre Lissé et Report direct"
                className="text-xs font-semibold px-2.5 py-1 rounded-lg bg-obsidian-850 border border-obsidian-800 text-slate-200 hover:border-emerald-500/40"
              >
                {budget.rollover_mode === 'carry_over'
                  ? 'Mode : Report direct'
                  : budget.rollover_mode === 'sweep_to_savings'
                    ? 'Mode : Épargne forcée'
                    : 'Mode : Lissé'}
              </button>
            </div>

            <div className="flex items-baseline gap-2 flex-wrap">
              <span
                className={`text-3xl font-extrabold tracking-tight tabular-nums ${
                  overToday > 0 || hasDeficit ? 'text-rose-400' : 'text-white'
                }`}
              >
                {formatEur(leftToday, privacyMode)}
              </span>
              <span className="text-xs text-slate-400">disponibles ce jour</span>
            </div>

            {budget.rollover_mode === 'carry_over' ? (
              <p className="text-xs text-slate-300 leading-relaxed tabular-nums">
                Plafond du jour : <strong className="text-white">{formatEur(dailyLimit, privacyMode)}</strong>{' '}
                (base {formatEur(baseDaily, privacyMode)}/j{' '}
                {surplus >= 0
                  ? `+ ${formatEur(surplus, privacyMode)} non dépensés`
                  : `- ${formatEur(Math.abs(surplus), privacyMode)} d'écart`}
                )
              </p>
            ) : budget.rollover_mode === 'sweep_to_savings' ? (
              <p className="text-xs text-slate-300 leading-relaxed tabular-nums">
                Plafond du jour : <strong className="text-white">{formatEur(dailyLimit, privacyMode)}</strong>{' '}
                (surplus passé mis en épargne)
              </p>
            ) : (
              <p className="text-xs text-slate-300 leading-relaxed tabular-nums">
                Plafond du jour : <strong className="text-white">{formatEur(dailyLimit, privacyMode)}</strong>{' '}
                lissés sur {remainingDays} j
              </p>
            )}

            {hasDeficit && (
              <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-rose-400 bg-rose-500/10 border border-rose-500/25 px-2.5 py-1 rounded-lg">
                <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                Dépassement cycle : {formatEur(budget.daily_deficit ?? 0, privacyMode)}
              </div>
            )}
          </div>

          <div className="space-y-1.5">
            <div className="h-2 rounded-full bg-obsidian-850 overflow-hidden">
              <div
                className={`h-full rounded-full ${
                  overToday > 0 ? 'bg-rose-500' : todayPct >= 80 ? 'bg-amber-500' : 'bg-emerald-500'
                }`}
                style={{ width: `${todayPct}%` }}
              />
            </div>
            <div className="flex justify-between text-xs text-slate-400 tabular-nums">
              <span>Dépensé aujourd&apos;hui : {formatEur(spentToday, privacyMode)}</span>
              <span>{todayPct} %</span>
            </div>
          </div>
        </div>

        {/* Colonne B : Reste à vivre ce mois (équation claire) */}
        <div className="p-5 flex flex-col justify-between gap-4">
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-xs font-semibold text-slate-400">Reste à vivre ce mois</h2>
              <span className="text-xs font-semibold text-emerald-400 tabular-nums">
                moy. {formatEur(avgRemainingDaily, privacyMode)} / j
              </span>
            </div>

            <div className="flex items-baseline gap-2 flex-wrap">
              <span
                className={`text-3xl font-extrabold tracking-tight tabular-nums ${
                  remainingPool < 0 ? 'text-rose-400' : 'text-emerald-400'
                }`}
              >
                {formatEur(remainingPool, privacyMode)}
              </span>
              <span className="text-xs text-slate-400 tabular-nums">pour {remainingDays} j restants</span>
            </div>

            {/* Équation exacte sans boîte noire */}
            <dl className="pt-2 border-t border-obsidian-800 space-y-1 text-xs tabular-nums">
              <div className="flex justify-between gap-2">
                <dt className="text-slate-400">Enveloppe du mois</dt>
                <dd className="font-semibold text-white">{formatEur(initialPoolVal, privacyMode)}</dd>
              </div>
              <p className="text-[11px] text-slate-400">
                Revenu {formatEur(monthlyIncomeVal, privacyMode)} − Charges {formatEur(fixedBillsVal, privacyMode)} − Épargne{' '}
                {formatEur(savingsVal, privacyMode)}
              </p>
              <div className="flex justify-between gap-2 pt-0.5">
                <dt className="text-slate-400">Dépenses budgétées du cycle</dt>
                <dd className="font-semibold text-white">− {formatEur(spentCycleVal, privacyMode)}</dd>
              </div>
            </dl>
          </div>

          <div className="flex items-center justify-between gap-2 text-xs">
            <button
              type="button"
              onClick={() => onNavigateToTab('settings')}
              className="font-semibold text-emerald-400 hover:underline inline-flex items-center gap-1"
            >
              Modifier revenu &amp; charges <ArrowRight className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => onNavigateToTab('analyses')}
              className="font-semibold text-slate-300 hover:text-white inline-flex items-center gap-1"
            >
              <Award className="w-3.5 h-3.5 text-emerald-400" /> Bilan
            </button>
          </div>
        </div>

        {/* Colonne C : Somme totale sur le compte + règle explicite Hors budget */}
        <div className="p-5 flex flex-col justify-between gap-4">
          <div className="space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-xs font-semibold text-slate-400">Somme totale sur le compte</h2>
              {totalSavingsAccounts > 0 && (
                <span className="text-xs font-medium text-slate-400 tabular-nums">
                  Livrets : {formatEur(totalSavingsAccounts, privacyMode)}
                </span>
              )}
            </div>

            <div className="text-3xl font-extrabold tracking-tight text-white tabular-nums">
              {formatEur(bankBalance, privacyMode)}
            </div>

            {excludedCycleSpent > 0 ? (
              <p className="text-xs text-amber-400 bg-amber-500/10 border border-amber-500/25 rounded-xl p-2.5 leading-relaxed tabular-nums">
                <strong>{formatEur(excludedCycleSpent, privacyMode)}</strong> marqués <strong>Hors budget</strong> ce mois : retirés de cette somme totale uniquement, pas de votre reste à vivre.
              </p>
            ) : (
              <p className="text-xs text-slate-400 leading-relaxed">
                Solde réel de vos comptes du budget. Les opérations marquées Hors budget ne diminuent que cette somme totale.
              </p>
            )}
          </div>

          <div className="flex items-center justify-between gap-2 pt-2 border-t border-obsidian-800 text-xs">
            <button
              type="button"
              onClick={() => onNavigateToTab('accounts')}
              className="font-semibold text-emerald-400 hover:underline inline-flex items-center gap-1"
            >
              <Landmark className="w-3.5 h-3.5" /> Gérer les comptes
            </button>
            <button
              type="button"
              onClick={() => onNavigateToTab('savings')}
              className="font-semibold text-slate-300 hover:text-white tabular-nums"
            >
              {topGoal ? `${topGoal.name} · ${formatEur(topGoal.current_saved, privacyMode)}` : 'Tirelires'}
            </button>
          </div>
        </div>
      </section>

      {/* 1 bis. ACCÈS DIRECT AU BILAN DU MOIS EN DIRECT */}
      <section
        aria-label="Aperçu du bilan du mois en direct"
        className="bg-obsidian-900 border border-emerald-500/30 rounded-xl px-5 py-4 flex flex-col md:flex-row md:items-center justify-between gap-3"
      >
        <div className="space-y-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <Award className="w-4 h-4 text-emerald-400 shrink-0" />
            <h2 className="text-sm font-bold text-white">Bilan du mois en direct</h2>
            {budget.cycle_start && budget.cycle_end && (
              <span className="text-[11px] font-semibold px-2 py-0.5 rounded-md bg-emerald-500/15 text-emerald-400 tabular-nums">
                {formatShortDate(budget.cycle_start)} → {formatShortDate(budget.cycle_end)}
              </span>
            )}
          </div>
          <p className="text-xs text-slate-300 tabular-nums flex flex-wrap gap-x-4 gap-y-1">
            <span>
              Dépenses du cycle : <strong className="text-white">{formatEur(spentCycleVal, privacyMode)}</strong>
            </span>
            <span>
              Marge / épargne à date :{' '}
              <strong
                className={
                  monthlyIncomeVal - fixedBillsVal - spentCycleVal >= 0 ? 'text-emerald-400' : 'text-rose-400'
                }
              >
                {formatEur(monthlyIncomeVal - fixedBillsVal - spentCycleVal, privacyMode)}
              </strong>
            </span>
            <span className="text-slate-400">
              {cycleTransactions.length} opération(s) comptée(s)
            </span>
          </p>
        </div>
        <button
          type="button"
          onClick={() => onNavigateToTab('analyses')}
          className="btn-ink min-h-[42px] px-4 rounded-xl bg-emerald-500 hover:bg-emerald-600 text-white text-xs font-bold inline-flex items-center justify-center gap-1.5 shrink-0"
        >
          Consulter le bilan complet
          <ArrowRight className="w-4 h-4" />
        </button>
      </section>

      {/* 2. BARRE D'OUTILS & SAISIE RAPIDE UNIFIÉE (zéro doublon) */}
      <section className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-3 space-y-3">
        <div className="flex flex-col lg:flex-row gap-2.5 lg:items-center">
          <form onSubmit={handleQuickClassify} className="flex-1 flex gap-2">
            <label htmlFor="dashboard-quick-input" className="sr-only">
              Saisie rapide d&apos;opération
            </label>
            <input
              id="dashboard-quick-input"
              type="text"
              value={quickInput}
              onChange={(e) => setQuickInput(e.target.value)}
              placeholder="Saisie rapide : « Boulangerie 4,20 », « +25 € remboursement »…"
              className="flex-1 min-h-[42px] bg-obsidian-950 border border-obsidian-800 focus:border-emerald-500 text-xs text-white rounded-xl px-3.5 outline-none"
            />
            <button
              type="submit"
              disabled={isClassifying || !quickInput.trim()}
              className="btn-ink min-h-[42px] px-4 rounded-xl bg-emerald-500 hover:bg-emerald-600 disabled:opacity-45 text-white text-xs font-bold inline-flex items-center gap-1.5 shrink-0"
            >
              <Send className="w-3.5 h-3.5" />
              <span>{isClassifying ? 'Envoi…' : 'Enregistrer'}</span>
            </button>
          </form>

          <div className="flex items-center gap-2 flex-wrap">
            <button
              type="button"
              onClick={() => setShowQuickSim((v) => !v)}
              aria-expanded={showQuickSim}
              className={`min-h-[42px] px-3.5 rounded-xl border text-xs font-semibold inline-flex items-center gap-1.5 ${
                showQuickSim
                  ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-400'
                  : 'bg-obsidian-850 border-obsidian-800 text-slate-200 hover:border-emerald-500/40'
              }`}
            >
              <Calculator className="w-4 h-4" />
              Tester un achat
            </button>
            <button
              type="button"
              onClick={() => onNavigateToTab('transfers')}
              className="min-h-[42px] px-3.5 rounded-xl bg-obsidian-850 border border-obsidian-800 text-slate-200 hover:border-emerald-500/40 text-xs font-semibold inline-flex items-center gap-1.5"
            >
              <ArrowRightLeft className="w-4 h-4" />
              Faire un virement
            </button>
            <button
              type="button"
              onClick={() => onNavigateToTab('weekly')}
              className="min-h-[42px] px-3.5 rounded-xl bg-obsidian-850 border border-obsidian-800 text-slate-200 hover:border-emerald-500/40 text-xs font-semibold inline-flex items-center gap-1.5"
            >
              <Utensils className="w-4 h-4 text-emerald-400" />
              Semaine & Menus
            </button>
            {upcomingEvents.length > 0 && (
              <button
                type="button"
                onClick={() => onNavigateToTab('calendar')}
                className="min-h-[42px] px-3.5 rounded-xl bg-obsidian-850 border border-obsidian-800 text-slate-200 hover:border-emerald-500/40 text-xs font-semibold inline-flex items-center gap-1.5 tabular-nums"
              >
                <Calendar className="w-4 h-4 text-emerald-400" />
                {upcomingEvents.length} sortie(s) prévue(s)
              </button>
            )}
          </div>
        </div>

        {/* Simulateur express déplié uniquement sur demande */}
        {showQuickSim && (
          <div className="pt-3 border-t border-obsidian-800 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs animate-toast-in">
            <div className="flex items-center gap-2.5 flex-wrap">
              <label htmlFor="dash-sim-amount" className="font-semibold text-slate-300">
                Montant envisagé :
              </label>
              <div className="flex items-center gap-1.5 bg-obsidian-950 border border-obsidian-800 rounded-xl px-3 min-h-[40px]">
                <input
                  id="dash-sim-amount"
                  type="number"
                  min="1"
                  step="5"
                  value={quickSimAmount}
                  onChange={(e) => setQuickSimAmount(e.target.value)}
                  className="w-20 bg-transparent text-right font-bold text-sm text-white tabular-nums outline-none"
                />
                <span className="font-bold text-slate-400">€</span>
              </div>
              <span
                className={`px-2.5 py-1 rounded-lg font-bold ${
                  simVerdict === 'comfortable'
                    ? 'bg-emerald-500/15 text-emerald-400'
                    : simVerdict === 'tight'
                      ? 'bg-amber-500/15 text-amber-400'
                      : 'bg-rose-500/15 text-rose-400'
                }`}
              >
                {simVerdict === 'comfortable'
                  ? 'Confortable'
                  : simVerdict === 'tight'
                    ? 'Serré'
                    : 'Déconseillé'}
              </span>
            </div>

            <div className="flex items-center gap-4 flex-wrap">
              <span className="text-slate-300 tabular-nums">
                Reste à vivre après achat : <strong className="text-white">{formatEur(simRemainingPool, privacyMode)}</strong>{' '}
                (soit {formatEur(simNewDaily, privacyMode)}/j, −{formatEur(simDrop, privacyMode)}/j)
              </span>
              <button
                type="button"
                onClick={() => onNavigateToTab('simulations')}
                className="font-semibold text-emerald-400 hover:underline inline-flex items-center gap-1"
              >
                Simulateur complet <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        )}
      </section>

      {/* Résumé compact de la semaine (visible dès qu'un budget hebdo ou un repas est créé) */}
      {weeklyOverview && (activeWeeklyBudgets.length > 0 || weeklyOverview.meals.length > 0) && (
        <section className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold text-white">Cette semaine (Lun–Dim)</h2>
              <p className="text-xs text-slate-400 tabular-nums">
                {weeklyOverview.food_kpi.covered_slots_count}/{weeklyOverview.food_kpi.total_slots} repas planifiés
                {weeklyOverview.days_remaining_in_week > 0
                  ? ` · ${weeklyOverview.days_remaining_in_week} j restant(s)`
                  : ''}
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigateToTab('weekly')}
              className="text-xs font-semibold text-emerald-400 hover:underline inline-flex items-center gap-1"
            >
              Ouvrir le semainier <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
          {activeWeeklyBudgets.length > 0 && (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {activeWeeklyBudgets.map((wb) => {
                const barCls =
                  wb.status === 'overrun'
                    ? 'bg-rose-500'
                    : wb.status === 'warning'
                      ? 'bg-amber-500'
                      : 'bg-emerald-500';
                return (
                  <div
                    key={wb.id}
                    className="rounded-xl bg-obsidian-850/60 border border-obsidian-800 p-3 space-y-1.5"
                  >
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <span className="font-semibold text-white truncate">{wb.name}</span>
                      <span className="font-bold text-slate-300 tabular-nums shrink-0">
                        {formatEur(wb.spent_this_week, privacyMode)} / {formatEur(wb.weekly_limit, privacyMode)}
                      </span>
                    </div>
                    <div className="h-2 w-full rounded-full bg-obsidian-950 overflow-hidden">
                      <div
                        className={`h-full rounded-full ${barCls}`}
                        style={{ width: `${Math.min(100, Math.max(0, wb.progress_percent))}%` }}
                      />
                    </div>
                    <p className="text-[11px] text-slate-400 tabular-nums">
                      Reste {formatEur(wb.remaining, privacyMode)} · {formatEur(wb.daily_allowance_remaining, privacyMode)}/j
                    </p>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}

      {/* 3. JOURNAL DES OPÉRATIONS DU CYCLE (hors « Hors budget ») */}
      <section className="bg-obsidian-900 border border-obsidian-800 rounded-xl overflow-hidden">
        <div className="px-5 py-4 border-b border-obsidian-800 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
          <div className="space-y-1">
            <h2 className="text-sm font-bold text-white">Opérations du cycle</h2>
            <p className="text-xs text-slate-400">
              Les opérations passées en Hors budget disparaissent immédiatement du cycle et du bilan du mois.
            </p>
            {excludedCycleSpent > 0 && (
              <button
                type="button"
                onClick={() => onNavigateToTab('transactions')}
                className="text-xs font-semibold text-amber-400 hover:underline tabular-nums"
              >
                Voir les opérations hors budget ({formatEur(excludedCycleSpent, privacyMode)})
              </button>
            )}
          </div>

          <div className="flex items-center gap-2">
            <label className="relative flex items-center flex-1 sm:flex-initial">
              <Search className="w-4 h-4 text-slate-400 absolute left-3" />
              <input
                type="search"
                value={txSearch}
                onChange={(e) => setTxSearch(e.target.value)}
                placeholder="Rechercher un marchand, #tag…"
                aria-label="Filtrer les opérations du cycle"
                className="w-full sm:w-52 min-h-[40px] pl-9 pr-3 rounded-xl bg-obsidian-950 border border-obsidian-800 text-xs text-white outline-none focus:border-emerald-500"
              />
            </label>
            <button
              type="button"
              onClick={() => onNavigateToTab('transactions')}
              className="min-h-[40px] px-3 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-800 text-xs font-semibold text-emerald-400 whitespace-nowrap"
            >
              Tout voir ({cycleTransactions.length})
            </button>
          </div>
        </div>

        {recentGroups.length > 0 ? (
          <div className="divide-y divide-obsidian-800">
            {recentGroups.map((group) => (
              <div key={group.date} className="px-5 py-3">
                <p className="text-xs font-semibold text-slate-400 capitalize mb-2">{group.label}</p>
                <div className="divide-y divide-obsidian-800/70">
                  {group.items.map((tx) => {
                    const Icon = CATEGORY_ICON[tx.category] ?? Tag;
                    const isCredit = tx.amount < 0;
                    const isIncome = isIncomeCreditTx(tx);
                    const scopeBadge = budgetScopeBadge(tx);
                    return (
                      <div key={tx.id} className="py-2.5 flex items-center justify-between gap-3">
                        <div className="flex items-center gap-3 min-w-0">
                          <span
                            className={`w-9 h-9 rounded-xl shrink-0 flex items-center justify-center ${
                              isCredit
                                ? 'bg-emerald-500/15 text-emerald-400'
                                : 'bg-obsidian-850 text-slate-300 border border-obsidian-800'
                            }`}
                          >
                            <Icon className="w-4 h-4" />
                          </span>
                          <div className="min-w-0">
                            <p className="text-sm font-semibold text-white truncate">{tx.clean_merchant}</p>
                            <div className="flex items-center flex-wrap gap-2 text-xs text-slate-400 mt-0.5">
                              <span>{CATEGORY_FR[tx.category] ?? tx.category}</span>
                              <span>({accountName(tx.account_id)})</span>
                              {isIncome && (
                                <span className="px-2 py-0.5 rounded-md bg-emerald-500/15 text-emerald-400 text-[11px] font-semibold">
                                  Revenu entrant
                                </span>
                              )}
                              {tx.exclude_from_budget ? (
                                <span className="px-2 py-0.5 rounded-md bg-amber-500/15 text-amber-400 text-[11px] font-semibold">
                                  Hors budget · solde seul
                                </span>
                              ) : (
                                scopeBadge && (
                                  <span className="px-2 py-0.5 rounded-md bg-obsidian-850 border border-obsidian-800 text-slate-300 text-[11px] font-medium">
                                    {scopeBadge}
                                  </span>
                                )
                              )}
                              {(tx.tags ?? []).map((t) => (
                                <span
                                  key={t}
                                  className="px-2 py-0.5 rounded-md bg-emerald-500/15 text-emerald-400 text-[11px] font-medium"
                                >
                                  #{t}
                                </span>
                              ))}
                            </div>
                          </div>
                        </div>

                        <div className="flex items-center gap-1.5 shrink-0">
                          <BudgetScopeMenu tx={tx} onSelect={(mode) => void setBudgetScope(tx, mode)} />
                          {tx.amount > 0 && !tx.exclude_from_budget && (
                            <button
                              type="button"
                              onClick={() => setSplittingTx(tx)}
                              title="Partager cette dépense (#avance)"
                              aria-label={`Partager ${tx.clean_merchant}`}
                              className="min-h-[34px] min-w-[34px] rounded-lg bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-800 text-slate-400 hover:text-emerald-400 flex items-center justify-center"
                            >
                              <Split className="w-3.5 h-3.5" />
                            </button>
                          )}
                          <span
                            className={`min-w-[82px] text-right text-sm font-bold tabular-nums ${
                              isCredit ? 'text-emerald-400' : 'text-white'
                            }`}
                          >
                            {formatSignedTx(tx.amount, privacyMode)}
                          </span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="text-center py-10 px-4 space-y-3">
            <p className="text-xs text-slate-400">
              {txSearch.trim()
                ? `Aucune opération pour « ${txSearch.trim()} ».`
                : 'Aucune opération enregistrée pour le moment.'}
            </p>
            {!txSearch.trim() && (
              <div className="flex items-center justify-center gap-2">
                <button
                  type="button"
                  onClick={openQuickAdd}
                  className="btn-ink min-h-[42px] px-4 rounded-xl bg-emerald-500 text-white text-xs font-bold"
                >
                  Enregistrer une dépense
                </button>
                <button
                  type="button"
                  onClick={() => onNavigateToTab('transactions')}
                  className="min-h-[42px] px-4 rounded-xl bg-obsidian-850 border border-obsidian-800 text-xs font-semibold text-emerald-400"
                >
                  Importer un relevé
                </button>
              </div>
            )}
          </div>
        )}
      </section>

      {upcomingEvents.length > 0 && (
        <section className="bg-obsidian-900 border border-obsidian-800 rounded-xl px-5 py-3.5 flex flex-wrap items-center justify-between gap-3 text-xs">
          <span className="font-semibold text-slate-300 flex items-center gap-2">
            <Calendar className="w-4 h-4 text-emerald-400" />
            Prochaines sorties réservées :
          </span>
          <div className="flex flex-wrap items-center gap-4 tabular-nums">
            {upcomingEvents.map((ev) => (
              <span key={ev.id} className="text-slate-300">
                {formatShortDate(ev.date)} — <strong className="text-white">{ev.title}</strong>{' '}
                ({ev.estimated_cost > 0 ? formatEur(ev.estimated_cost, privacyMode) : 'Gratuit'})
              </span>
            ))}
          </div>
        </section>
      )}

      {splittingTx && <SplitTransactionModal tx={splittingTx} onClose={() => setSplittingTx(null)} />}
    </div>
  );
};

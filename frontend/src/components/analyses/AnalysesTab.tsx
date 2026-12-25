import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Award,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Coins,
  Edit3,
  LineChart,
  Loader2,
  Plus,
  Search,
  Trash2,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';
import { useBudget } from '../../context/BudgetContext';
import { api } from '../../services/api';
import {
  CATEGORIES,
  CategoryType,
  CycleRecapCategoryItem,
  CycleRecapResponse,
} from '../../types';
import { CATEGORY_FR, formatEur, formatSignedTx } from '../../utils/format';
import { TabId } from '../layout/NavigationTabs';
import { BalanceChart } from '../dashboard/BalanceChart';
import { InsightsPanel } from '../dashboard/InsightsPanel';
import { BudgetScopeMenu } from '../transactions/BudgetScopeMenu';
import { budgetScopeBadge } from '../transactions/budgetScope';

const CAT_COLORS: Record<string, string> = {
  Groceries: '#10B981',
  Dining: '#059669',
  Transport: '#3B82F6',
  Subscriptions: '#0D9488',
  Entertainment: '#F59E0B',
  Health: '#EC4899',
  Utilities: '#06B6D4',
  Shopping: '#F97316',
  Other: '#64748B',
};

const formatShortDate = (iso: string) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' });

interface AnalysesTabProps {
  onNavigateToTab: (tab: TabId) => void;
}

export const AnalysesTab: React.FC<AnalysesTabProps> = ({ onNavigateToTab }) => {
  const { budget, transactions, privacyMode, showNotification, setBudgetScope, activeProfile } =
    useBudget();
  const [cycleOffset, setCycleOffset] = useState<number>(0);
  const [chartMode, setChartMode] = useState<'donut' | 'daily' | 'line'>('donut');
  const [recap, setRecap] = useState<CycleRecapResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  // Filtre du journal du cycle
  const [selectedCategory, setSelectedCategory] = useState<string | null>(null);
  const [txSearch, setTxSearch] = useState('');

  // Édition et ajout de plafonds d'enveloppes
  const [editingCat, setEditingCat] = useState<CategoryType | null>(null);
  const [editingLimit, setEditingLimit] = useState('');
  const [newCat, setNewCat] = useState<CategoryType>('Groceries');
  const [newLimit, setNewLimit] = useState('300');
  const [saving, setSaving] = useState(false);

  const loadData = useCallback(async () => {
    try {
      setLoading(true);
      const rec = await api.getCycleRecap(cycleOffset);
      setRecap(rec);
    } catch (err) {
      showNotification(
        err instanceof Error ? err.message : 'Erreur de chargement du bilan',
        'error'
      );
    } finally {
      setLoading(false);
    }
  }, [cycleOffset, showNotification]);

  useEffect(() => {
    void loadData();
  }, [loadData, transactions.length, budget?.database_spent_total, budget?.excluded_cycle_spent, activeProfile?.id]);

  // Si on change de cycle vers un mois passé et qu'on était sur la courbe de solde actuelle, basculer vers Barres
  useEffect(() => {
    if (cycleOffset < 0 && chartMode === 'line') {
      setChartMode('daily');
    }
  }, [cycleOffset, chartMode]);

  const handleSaveLimit = async (cat: CategoryType, rawVal: string) => {
    const val = parseFloat(rawVal.replace(',', '.'));
    if (!val || val <= 0) {
      showNotification('Plafond invalide', 'error');
      return;
    }
    try {
      setSaving(true);
      await api.upsertCategoryBudget(cat, val);
      setEditingCat(null);
      await loadData();
      showNotification(`Plafond ${CATEGORY_FR[cat] ?? cat} fixé à ${val.toFixed(0)} €/mois.`, 'success');
    } catch (err) {
      showNotification(err instanceof Error ? err.message : "Impossible d'enregistrer le plafond", 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteLimit = async (cat: CategoryType) => {
    try {
      await api.deleteCategoryBudget(cat);
      await loadData();
    } catch {
      // ignore
    }
  };

  const categoriesBreakdown: CycleRecapCategoryItem[] = recap?.categories_breakdown ?? [];
  const donutSlices = useMemo(
    () =>
      categoriesBreakdown
        .filter((c) => c.gross_amount > 0)
        .map((c) => ({
          category: c.category,
          label: c.category_label,
          amount: c.gross_amount,
          color: CAT_COLORS[c.category] ?? '#64748B',
        })),
    [categoriesBreakdown]
  );

  const totalDonut = donutSlices.reduce((s, r) => s + r.amount, 0) || 1;
  const circumference = 2 * Math.PI * 46;
  let donutOffset = 0;

  const dailySeries = recap?.daily_spending ?? [];
  const maxDaily = Math.max(1, ...dailySeries.map((d) => d.amount));

  const filteredCycleTxs = useMemo(() => {
    const list = recap?.transactions ?? [];
    const q = txSearch.trim().toLowerCase();
    return list.filter((tx) => {
      if (tx.exclude_from_budget) return false;
      if (selectedCategory && tx.category !== selectedCategory) return false;
      if (!q) return true;
      const cat = (CATEGORY_FR[tx.category] ?? tx.category).toLowerCase();
      return (
        tx.clean_merchant.toLowerCase().includes(q) ||
        cat.includes(q) ||
        (tx.tags ?? []).some((t) => t.toLowerCase().includes(q))
      );
    });
  }, [recap?.transactions, selectedCategory, txSearch]);

  const income = recap?.monthly_income ?? 0;
  const fixedTotal = recap?.fixed_bills_total ?? 0;
  const netSpent = recap?.total_spent ?? 0;
  const targetSavAmt = recap?.target_savings_amount ?? 0;
  const poolPctBase = Math.max(1, income, fixedTotal + netSpent);
  const fixedPctBar = Math.min(100, Math.round((fixedTotal / poolPctBase) * 100));
  const spentPctBar = Math.min(100 - fixedPctBar, Math.round((netSpent / poolPctBase) * 100));
  const marginPctBar = Math.max(0, 100 - fixedPctBar - spentPctBar);

  const cycleOptions = Array.from({ length: 13 }, (_, idx) => -idx);

  return (
    <div className="space-y-5">
      {/* 1. Barre de sélection du cycle (consultable à tout moment) */}
      <section className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-4 sm:p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-sm font-extrabold text-white">
              {cycleOffset === 0 ? 'Bilan du cycle en cours' : `Bilan du cycle (${cycleOffset} mois)`}
            </span>
            {recap && (
              <span
                className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full tabular-nums ${
                  recap.is_complete
                    ? 'bg-obsidian-850 border border-obsidian-800 text-slate-300'
                    : 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30'
                }`}
              >
                {recap.is_complete
                  ? `Clôturé · ${recap.days_total ?? 30} jours`
                  : `En direct · Jour ${recap.days_elapsed ?? 1}/${recap.days_total ?? 30} · ${recap.days_remaining ?? 0} j restants`}
              </span>
            )}
          </div>
          {recap && (
            <p className="text-xs text-slate-400 tabular-nums">
              Période : <strong className="text-slate-200">{formatShortDate(recap.cycle_start)}</strong> →{' '}
              <strong className="text-slate-200">{formatShortDate(recap.cycle_end)}</strong> · {recap.highlight}
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={cycleOffset <= -24}
            onClick={() => {
              setSelectedCategory(null);
              setCycleOffset((v) => Math.max(-24, v - 1));
            }}
            aria-label="Cycle précédent"
            className="min-h-[40px] min-w-[40px] rounded-xl bg-obsidian-850 hover:bg-obsidian-800 disabled:opacity-40 border border-obsidian-800 text-slate-200 flex items-center justify-center"
          >
            <ChevronLeft className="w-4 h-4" />
          </button>

          <select
            aria-label="Choisir un cycle mensuel"
            value={cycleOffset >= -12 ? cycleOffset : -12}
            onChange={(e) => {
              setSelectedCategory(null);
              setCycleOffset(Number(e.target.value));
            }}
            className="min-h-[40px] px-3 rounded-xl bg-obsidian-950 border border-obsidian-800 text-xs font-semibold text-white outline-none focus:border-emerald-500"
          >
            {cycleOptions.map((off) => (
              <option key={off} value={off}>
                {off === 0 ? 'Cycle actuel (en direct)' : `Cycle M${off}`}
              </option>
            ))}
          </select>

          <button
            type="button"
            disabled={cycleOffset >= 0}
            onClick={() => {
              setSelectedCategory(null);
              setCycleOffset((v) => Math.min(0, v + 1));
            }}
            aria-label="Cycle suivant"
            className="min-h-[40px] min-w-[40px] rounded-xl bg-obsidian-850 hover:bg-obsidian-800 disabled:opacity-40 border border-obsidian-800 text-slate-200 flex items-center justify-center"
          >
            <ChevronRight className="w-4 h-4" />
          </button>

          {cycleOffset < 0 && (
            <button
              type="button"
              onClick={() => {
                setSelectedCategory(null);
                setCycleOffset(0);
              }}
              className="min-h-[40px] px-3 rounded-xl bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/30 text-emerald-400 text-xs font-bold"
            >
              Aujourd&apos;hui
            </button>
          )}
        </div>
      </section>

      {loading && !recap ? (
        <div className="bg-obsidian-900 border border-obsidian-800 rounded-xl py-16 flex flex-col items-center justify-center gap-2 text-slate-400 text-xs">
          <Loader2 className="w-6 h-6 animate-spin text-emerald-400" />
          <span>Calcul du bilan complet…</span>
        </div>
      ) : (
        recap && (
          <>
            {/* 2. Équation complète du bilan (4 cartes KPI + barre de répartition) */}
            <section className="space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3.5">
                <div className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-4 space-y-1.5">
                  <span className="text-xs font-semibold text-slate-400">Revenus &amp; Charges fixes</span>
                  <div className="text-2xl font-extrabold text-white tabular-nums">
                    {formatEur(income, privacyMode)}
                  </div>
                  <p className="text-xs text-slate-400 tabular-nums">
                    − {formatEur(fixedTotal, privacyMode)} charges ({recap.fixed_bills_items?.length ?? 0} actives)
                  </p>
                  <p className="text-[11px] text-emerald-400 font-semibold tabular-nums">
                    Enveloppe dispo. : {formatEur(recap.initial_variable_pool ?? Math.max(0, income - fixedTotal - targetSavAmt), privacyMode)}
                  </p>
                </div>

                <div className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-4 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-400">Dépenses du cycle</span>
                    {recap.vs_previous_percent !== null && (
                      <span
                        className={`text-[11px] font-bold px-2 py-0.5 rounded-md inline-flex items-center gap-0.5 tabular-nums ${
                          recap.vs_previous_percent <= 0
                            ? 'bg-emerald-500/15 text-emerald-400'
                            : 'bg-amber-500/15 text-amber-400'
                        }`}
                      >
                        {recap.vs_previous_percent <= 0 ? (
                          <TrendingDown className="w-3 h-3" />
                        ) : (
                          <TrendingUp className="w-3 h-3" />
                        )}
                        {recap.vs_previous_percent > 0 ? '+' : ''}
                        {recap.vs_previous_percent}%
                      </span>
                    )}
                  </div>
                  <div className="text-2xl font-extrabold text-white tabular-nums">
                    {formatEur(netSpent, privacyMode)}
                  </div>
                  <p className="text-xs text-slate-400 tabular-nums">
                    {recap.transaction_count} op. · Brutes {formatEur(recap.gross_spent ?? netSpent, privacyMode)}
                    {recap.refunds_received > 0
                      ? ` (− ${formatEur(recap.refunds_received, privacyMode)} remb.)`
                      : ''}
                  </p>
                  <p className="text-[11px] text-slate-400 tabular-nums">
                    Hors opérations marquées « Hors budget »
                  </p>
                </div>

                <div className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-4 space-y-1.5">
                  <span className="text-xs font-semibold text-slate-400">
                    {recap.is_complete ? 'Épargne dégagée' : 'Marge à date & Projection'}
                  </span>
                  <div
                    className={`text-2xl font-extrabold tabular-nums ${
                      recap.net_savings_achieved >= 0 ? 'text-emerald-400' : 'text-rose-400'
                    }`}
                  >
                    {formatEur(recap.net_savings_achieved, privacyMode)}
                  </div>
                  <p className="text-xs text-slate-400 tabular-nums">
                    {recap.savings_rate_achieved} % du revenu (cible {recap.target_savings_percent ?? 0} %)
                  </p>
                  {!recap.is_complete ? (
                    <p className="text-[11px] text-slate-300 tabular-nums">
                      Proj. fin de mois :{' '}
                      <strong className="text-white">{formatEur(recap.projected_total_spent ?? netSpent, privacyMode)}</strong>{' '}
                      → épargne <strong className="text-emerald-400">{formatEur(recap.projected_net_savings ?? recap.net_savings_achieved, privacyMode)}</strong>
                    </p>
                  ) : (
                    <p className="text-[11px] text-emerald-400 flex items-center gap-1 tabular-nums">
                      <Coins className="w-3 h-3" />+{formatEur(recap.round_up_savings, privacyMode)} d&apos;arrondis
                    </p>
                  )}
                </div>

                <div className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-4 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-400">Rythme &amp; Régularité</span>
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-emerald-500/15 text-emerald-400 text-[11px] font-bold tabular-nums">
                      <Award className="w-3 h-3" />
                      {recap.regularity_score}/100
                    </span>
                  </div>
                  <div className="text-2xl font-extrabold text-white tabular-nums">
                    {formatEur(recap.average_daily_spent ?? 0, privacyMode)}
                    <span className="text-xs font-semibold text-slate-400"> / j</span>
                  </div>
                  <p className="text-xs text-slate-400 tabular-nums">
                    Médiane : {formatEur(recap.median_daily_spend, privacyMode)}/j · {recap.zero_spend_days ?? 0} j à 0 €
                  </p>
                  <p className="text-[11px] text-slate-400 tabular-nums">
                    {recap.biggest_day_date
                      ? `Pic le ${formatShortDate(recap.biggest_day_date)} : ${formatEur(recap.biggest_day_spent ?? 0, privacyMode)}`
                      : 'Aucun pic enregistré'}
                  </p>
                </div>
              </div>

              {/* Barre proportionnelle du revenu */}
              <div className="bg-obsidian-900 border border-obsidian-800 rounded-xl px-4 py-3 space-y-2 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-slate-300">Répartition du revenu mensuel</span>
                  <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-400 tabular-nums">
                    <span className="inline-flex items-center gap-1.5">
                      <span className="w-2.5 h-2.5 rounded-sm bg-sky-500" />
                      Charges fixes ({fixedPctBar} %)
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="w-2.5 h-2.5 rounded-sm bg-amber-500" />
                      Dépenses cycle ({spentPctBar} %)
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="w-2.5 h-2.5 rounded-sm bg-emerald-500" />
                      Marge / épargne ({marginPctBar} %)
                    </span>
                  </div>
                </div>
                <div className="h-2.5 rounded-full bg-obsidian-850 overflow-hidden flex">
                  <div className="h-full bg-sky-500" style={{ width: `${fixedPctBar}%` }} />
                  <div className="h-full bg-amber-500" style={{ width: `${spentPctBar}%` }} />
                  <div className="h-full bg-emerald-500" style={{ width: `${marginPctBar}%` }} />
                </div>
              </div>
            </section>

            {/* 3. Visualisation du cycle (Anneau / Jour par jour / Trajectoire solde) */}
            <section className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-bold text-white">
                  {chartMode === 'donut'
                    ? 'Répartition par catégorie'
                    : chartMode === 'daily'
                      ? 'Dépenses jour par jour'
                      : 'Trajectoire du solde'}
                </h2>
                <div className="inline-flex rounded-xl bg-obsidian-850 border border-obsidian-800 p-1">
                  <button
                    type="button"
                    onClick={() => setChartMode('donut')}
                    className={`min-h-[34px] px-3 rounded-lg text-xs font-semibold ${
                      chartMode === 'donut' ? 'bg-obsidian-900 text-white shadow-sm' : 'text-slate-400'
                    }`}
                  >
                    Anneau
                  </button>
                  <button
                    type="button"
                    onClick={() => setChartMode('daily')}
                    className={`min-h-[34px] px-3 rounded-lg text-xs font-semibold ${
                      chartMode === 'daily' ? 'bg-obsidian-900 text-white shadow-sm' : 'text-slate-400'
                    }`}
                  >
                    Par jour
                  </button>
                  {cycleOffset === 0 && (
                    <button
                      type="button"
                      onClick={() => setChartMode('line')}
                      className={`min-h-[34px] px-3 rounded-lg text-xs font-semibold ${
                        chartMode === 'line' ? 'bg-obsidian-900 text-white shadow-sm' : 'text-slate-400'
                      }`}
                    >
                      Solde
                    </button>
                  )}
                </div>
              </div>

              {chartMode === 'donut' ? (
                donutSlices.length > 0 ? (
                  <div className="flex flex-col sm:flex-row items-center gap-6 py-2">
                    <svg
                      viewBox="0 0 128 128"
                      className="w-40 h-40 -rotate-90 shrink-0"
                      role="img"
                      aria-label="Répartition par catégorie"
                    >
                      {donutSlices.map((slice) => {
                        const dash = (slice.amount / totalDonut) * circumference;
                        const offset = donutOffset;
                        donutOffset += dash;
                        return (
                          <circle
                            key={slice.category}
                            cx="64"
                            cy="64"
                            r="46"
                            fill="none"
                            stroke={slice.color}
                            strokeWidth="15"
                            strokeDasharray={`${dash.toFixed(1)} ${circumference.toFixed(1)}`}
                            strokeDashoffset={(-offset).toFixed(1)}
                          />
                        );
                      })}
                    </svg>
                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-6 gap-y-2.5 flex-1 w-full">
                      {donutSlices.map((slice) => (
                        <button
                          key={slice.category}
                          type="button"
                          onClick={() =>
                            setSelectedCategory((cur) => (cur === slice.category ? null : slice.category))
                          }
                          className="flex items-center justify-between text-xs gap-2 text-left hover:bg-obsidian-850 rounded-lg px-2 py-1"
                        >
                          <span className="flex items-center gap-2 truncate text-slate-200">
                            <span
                              className="w-2.5 h-2.5 rounded-full shrink-0"
                              style={{ backgroundColor: slice.color }}
                            />
                            <span className="truncate">{slice.label}</span>
                          </span>
                          <span className="font-bold text-white tabular-nums shrink-0">
                            {formatEur(slice.amount, privacyMode)}
                          </span>
                        </button>
                      ))}
                    </div>
                  </div>
                ) : (
                  <p className="text-xs text-slate-400 py-8 text-center">
                    Aucune dépense budgétée sur ce cycle.
                  </p>
                )
              ) : chartMode === 'daily' ? (
                dailySeries.length > 0 ? (
                  <div className="space-y-2">
                    <div className="h-44 flex items-end gap-1 overflow-x-auto pb-1">
                      {dailySeries.map((day) => {
                        const heightPct = day.amount > 0 ? Math.max(6, Math.round((day.amount / maxDaily) * 100)) : 2;
                        const label = `${formatShortDate(day.date)} : ${formatEur(day.amount, privacyMode)} (${day.transaction_count} op.)`;
                        return (
                          <div
                            key={day.date}
                            title={label}
                            className="flex-1 min-w-[10px] h-full flex flex-col justify-end items-center gap-1"
                          >
                            <div
                              className={`w-full rounded-t-sm transition-all ${
                                day.amount > 0 ? 'bg-emerald-500 hover:bg-emerald-400' : 'bg-obsidian-800'
                              }`}
                              style={{ height: `${heightPct}%` }}
                            />
                            <span className="text-[9px] text-slate-500 tabular-nums">
                              {Number(day.date.slice(8, 10))}
                            </span>
                          </div>
                        );
                      })}
                    </div>
                    <p className="text-[11px] text-slate-400 tabular-nums">
                      Survolez une barre pour voir le total du jour. Jours sans dépense :{' '}
                      <strong className="text-white">{recap.zero_spend_days ?? 0}</strong>.
                    </p>
                  </div>
                ) : (
                  <p className="text-xs text-slate-400 py-8 text-center">Aucune donnée journalière.</p>
                )
              ) : (
                <BalanceChart embedded />
              )}
            </section>

            {/* 4. Bilan complet par catégorie (100% des postes) + plafonds éditables */}
            <section className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-bold text-white">Bilan complet par catégorie &amp; Enveloppes</h2>
                  <p className="text-xs text-slate-400">
                    Cliquez sur une catégorie pour filtrer le journal des opérations du cycle ci-dessous.
                  </p>
                </div>
                {selectedCategory && (
                  <button
                    type="button"
                    onClick={() => setSelectedCategory(null)}
                    className="text-xs font-semibold text-emerald-400 hover:underline"
                  >
                    Réinitialiser le filtre
                  </button>
                )}
              </div>

              {categoriesBreakdown.length > 0 ? (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead>
                      <tr className="text-left text-slate-400 border-b border-obsidian-800">
                        <th className="py-2 pr-3 font-semibold">Catégorie</th>
                        <th className="py-2 px-2 font-semibold text-right">Op.</th>
                        <th className="py-2 px-2 font-semibold text-right">Montant net</th>
                        <th className="py-2 px-2 font-semibold text-right">Part</th>
                        <th className="py-2 px-2 font-semibold text-right">Vs M-1</th>
                        <th className="py-2 pl-3 font-semibold">Plafond mensuel</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-obsidian-800/70">
                      {categoriesBreakdown.map((cat) => {
                        const isSelected = selectedCategory === cat.category;
                        const isEditing = editingCat === cat.category;
                        const pct = cat.limit_progress_percent ?? 0;
                        const barCls =
                          cat.monthly_limit && cat.amount > cat.monthly_limit
                            ? 'bg-rose-500'
                            : pct >= 80
                              ? 'bg-amber-500'
                              : 'bg-emerald-500';
                        return (
                          <tr
                            key={cat.category}
                            className={isSelected ? 'bg-emerald-500/10' : 'hover:bg-obsidian-850/50'}
                          >
                            <td className="py-2.5 pr-3">
                              <button
                                type="button"
                                onClick={() =>
                                  setSelectedCategory((cur) => (cur === cat.category ? null : cat.category))
                                }
                                className="flex items-center gap-2 font-semibold text-white text-left"
                              >
                                <span
                                  className="w-2.5 h-2.5 rounded-full shrink-0"
                                  style={{ backgroundColor: CAT_COLORS[cat.category] ?? '#64748B' }}
                                />
                                <span>{cat.category_label}</span>
                              </button>
                            </td>
                            <td className="py-2.5 px-2 text-right text-slate-400 tabular-nums">
                              {cat.transaction_count}
                            </td>
                            <td className="py-2.5 px-2 text-right font-bold text-white tabular-nums">
                              {formatEur(cat.amount, privacyMode)}
                            </td>
                            <td className="py-2.5 px-2 text-right text-slate-300 tabular-nums">
                              {cat.share_percent} %
                            </td>
                            <td className="py-2.5 px-2 text-right tabular-nums">
                              {cat.vs_previous_percent !== null ? (
                                <span
                                  className={
                                    cat.vs_previous_percent <= 0 ? 'text-emerald-400' : 'text-amber-400'
                                  }
                                >
                                  {cat.vs_previous_percent > 0 ? '+' : ''}
                                  {cat.vs_previous_percent}%
                                </span>
                              ) : (
                                <span className="text-slate-500">—</span>
                              )}
                            </td>
                            <td className="py-2.5 pl-3 min-w-[200px]">
                              {isEditing ? (
                                <div className="flex items-center gap-1">
                                  <input
                                    type="number"
                                    min="10"
                                    step="10"
                                    value={editingLimit}
                                    onChange={(e) => setEditingLimit(e.target.value)}
                                    className="w-20 min-h-[32px] px-2 rounded-lg bg-obsidian-950 border border-obsidian-750 text-xs font-bold tabular-nums outline-none"
                                  />
                                  <button
                                    type="button"
                                    disabled={saving}
                                    onClick={() => void handleSaveLimit(cat.category as CategoryType, editingLimit)}
                                    className="btn-ink min-h-[32px] px-2.5 rounded-lg bg-emerald-500 text-white text-xs font-bold"
                                  >
                                    OK
                                  </button>
                                </div>
                              ) : cat.monthly_limit ? (
                                <div className="flex items-center gap-2">
                                  <div className="flex-1 space-y-1">
                                    <div className="h-1.5 rounded-full bg-obsidian-850 overflow-hidden">
                                      <div
                                        className={`h-full rounded-full ${barCls}`}
                                        style={{ width: `${Math.min(100, Math.max(3, pct))}%` }}
                                      />
                                    </div>
                                    <span className="text-[11px] text-slate-400 tabular-nums">
                                      {formatEur(cat.monthly_limit, privacyMode)} ({pct}%)
                                    </span>
                                  </div>
                                  <button
                                    type="button"
                                    onClick={() => {
                                      setEditingCat(cat.category as CategoryType);
                                      setEditingLimit(String(cat.monthly_limit));
                                    }}
                                    aria-label={`Modifier le plafond ${cat.category_label}`}
                                    className="p-1.5 rounded-lg bg-obsidian-850 text-slate-400 hover:text-white"
                                  >
                                    <Edit3 className="w-3.5 h-3.5" />
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => void handleDeleteLimit(cat.category as CategoryType)}
                                    aria-label={`Supprimer le plafond ${cat.category_label}`}
                                    className="p-1.5 rounded-lg bg-obsidian-850 text-slate-400 hover:text-rose-400"
                                  >
                                    <Trash2 className="w-3.5 h-3.5" />
                                  </button>
                                </div>
                              ) : (
                                <button
                                  type="button"
                                  onClick={() => {
                                    setEditingCat(cat.category as CategoryType);
                                    setEditingLimit('200');
                                  }}
                                  className="text-[11px] font-semibold text-emerald-400 hover:underline"
                                >
                                  + Fixer un plafond
                                </button>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="text-xs text-slate-400">Aucune dépense ni enveloppe sur ce cycle.</p>
              )}

              {/* Formulaire rapide d'ajout d'enveloppe */}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void handleSaveLimit(newCat, newLimit);
                }}
                className="pt-3 border-t border-obsidian-800 flex flex-wrap gap-2 items-end"
              >
                <div className="flex-1 min-w-[140px]">
                  <label htmlFor="env-cat-select" className="block text-[11px] font-semibold text-slate-400 mb-1">
                    Catégorie
                  </label>
                  <select
                    id="env-cat-select"
                    value={newCat}
                    onChange={(e) => setNewCat(e.target.value as CategoryType)}
                    className="w-full min-h-[40px] px-3 rounded-xl bg-obsidian-950 border border-obsidian-800 text-xs text-white outline-none"
                  >
                    {CATEGORIES.map((c) => (
                      <option key={c} value={c}>
                        {CATEGORY_FR[c] ?? c}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="env-limit-input" className="block text-[11px] font-semibold text-slate-400 mb-1">
                    Plafond (€/mois)
                  </label>
                  <input
                    id="env-limit-input"
                    type="number"
                    min="10"
                    step="10"
                    value={newLimit}
                    onChange={(e) => setNewLimit(e.target.value)}
                    placeholder="300"
                    className="w-28 min-h-[40px] px-3 rounded-xl bg-obsidian-950 border border-obsidian-800 text-xs font-bold tabular-nums text-white outline-none"
                  />
                </div>
                <button
                  type="submit"
                  disabled={saving}
                  className="btn-ink min-h-[40px] px-4 rounded-xl bg-emerald-500 hover:bg-emerald-600 text-white text-xs font-bold inline-flex items-center gap-1.5"
                >
                  <Plus className="w-4 h-4" /> Fixer ce plafond
                </button>
              </form>
            </section>

            {/* 5. Charges fixes du mois & Principaux commerçants */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              <section className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-5 space-y-3 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="text-sm font-bold text-white">Charges fixes du mois</h2>
                  <button
                    type="button"
                    onClick={() => onNavigateToTab('savings')}
                    className="font-semibold text-emerald-400 hover:underline"
                  >
                    Modifier
                  </button>
                </div>
                {(recap.fixed_bills_items ?? []).length > 0 ? (
                  <div className="divide-y divide-obsidian-800/70">
                    {(recap.fixed_bills_items ?? []).map((bill) => (
                      <div key={bill.id} className="py-2 flex items-center justify-between gap-2">
                        <div className="min-w-0">
                          <p className="font-semibold text-white truncate">{bill.name}</p>
                          <p className="text-[11px] text-slate-400">{bill.category_label}</p>
                        </div>
                        <span className="font-bold text-white tabular-nums shrink-0">
                          {formatEur(bill.amount, privacyMode)}
                        </span>
                      </div>
                    ))}
                    <div className="pt-2.5 flex items-center justify-between font-bold text-white tabular-nums">
                      <span>Total des charges fixes</span>
                      <span>{formatEur(fixedTotal, privacyMode)}</span>
                    </div>
                  </div>
                ) : (
                  <p className="text-slate-400">
                    Aucune charge fixe détaillée enregistrée (total paramètre :{' '}
                    {formatEur(fixedTotal, privacyMode)}).
                  </p>
                )}
              </section>

              <section className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-5 space-y-3 text-xs">
                <h2 className="text-sm font-bold text-white">Principaux commerçants du cycle</h2>
                {(recap.merchants_breakdown ?? []).length > 0 ? (
                  <div className="divide-y divide-obsidian-800/70">
                    {(recap.merchants_breakdown ?? []).map((m, idx) => (
                      <div key={m.merchant} className="py-2 flex items-center justify-between gap-2">
                        <div className="min-w-0">
                          <p className="font-semibold text-white truncate">
                            <span className="text-slate-500 font-mono mr-1.5">{idx + 1}.</span>
                            {m.merchant}
                          </p>
                          <p className="text-[11px] text-slate-400 tabular-nums">
                            {m.category_label} · {m.transaction_count} op. · {m.share_percent} %
                          </p>
                        </div>
                        <span className="font-bold text-white tabular-nums shrink-0">
                          {formatEur(m.amount, privacyMode)}
                        </span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-slate-400">Aucune dépense comptée sur ce cycle.</p>
                )}
              </section>
            </div>

            {/* 6. Journal des opérations comptées dans ce cycle */}
            <section className="bg-obsidian-900 border border-obsidian-800 rounded-xl overflow-hidden">
              <div className="px-5 py-4 border-b border-obsidian-800 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
                <div>
                  <h2 className="text-sm font-bold text-white">
                    Opérations comptées dans ce bilan ({filteredCycleTxs.length})
                  </h2>
                  <p className="text-xs text-slate-400">
                    Passez une ligne en « Hors budget » pour la retirer immédiatement de ce bilan.
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  {selectedCategory && (
                    <button
                      type="button"
                      onClick={() => setSelectedCategory(null)}
                      className="min-h-[36px] px-2.5 rounded-lg bg-emerald-500/15 text-emerald-400 text-xs font-semibold"
                    >
                      {CATEGORY_FR[selectedCategory as CategoryType] ?? selectedCategory} ×
                    </button>
                  )}
                  <label className="relative flex items-center">
                    <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3" />
                    <input
                      type="search"
                      value={txSearch}
                      onChange={(e) => setTxSearch(e.target.value)}
                      placeholder="Filtrer ce bilan…"
                      className="w-48 min-h-[36px] pl-8 pr-3 rounded-xl bg-obsidian-950 border border-obsidian-800 text-xs text-white outline-none focus:border-emerald-500"
                    />
                  </label>
                </div>
              </div>

              {filteredCycleTxs.length > 0 ? (
                <div className="divide-y divide-obsidian-800/70 max-h-[460px] overflow-y-auto">
                  {filteredCycleTxs.map((tx) => {
                    const isCredit = tx.amount < 0;
                    const badge = budgetScopeBadge(tx);
                    return (
                      <div key={tx.id} className="px-5 py-2.5 flex items-center justify-between gap-3 text-xs">
                        <div className="min-w-0">
                          <p className="font-semibold text-white truncate">{tx.clean_merchant}</p>
                          <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400 mt-0.5">
                            <span className="tabular-nums">{formatShortDate(tx.budget_date ?? tx.date)}</span>
                            <span>{CATEGORY_FR[tx.category] ?? tx.category}</span>
                            {badge && (
                              <span className="px-1.5 py-0.5 rounded bg-obsidian-850 text-slate-300">
                                {badge}
                              </span>
                            )}
                          </div>
                        </div>
                        <div className="flex items-center gap-2 shrink-0">
                          <BudgetScopeMenu
                            tx={tx}
                            onSelect={async (mode) => {
                              await setBudgetScope(tx, mode);
                              await loadData();
                            }}
                          />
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
              ) : (
                <p className="text-xs text-slate-400 text-center py-8">
                  Aucune opération comptée dans ce bilan pour ce filtre.
                </p>
              )}
            </section>
          </>
        )
      )}

      {/* Radar budgétaire & raccourcis sur le cycle en cours */}
      {cycleOffset === 0 && (
        <>
          <InsightsPanel />
          <section className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <button
              type="button"
              onClick={() => onNavigateToTab('simulations')}
              className="text-left bg-obsidian-900 hover:border-emerald-500/40 border border-obsidian-800 rounded-xl p-4 flex items-center gap-3.5"
            >
              <span className="w-11 h-11 rounded-xl bg-emerald-500/15 text-emerald-400 flex items-center justify-center shrink-0">
                <LineChart className="w-5 h-5" />
              </span>
              <div>
                <p className="text-sm font-bold text-white">Simulateur d&apos;achat &amp; Stress-Test</p>
                <p className="text-xs text-slate-400">Projections de fin de cycle et impact sur vos tirelires</p>
              </div>
            </button>

            <button
              type="button"
              onClick={() => onNavigateToTab('calendar')}
              className="text-left bg-obsidian-900 hover:border-emerald-500/40 border border-obsidian-800 rounded-xl p-4 flex items-center gap-3.5"
            >
              <span className="w-11 h-11 rounded-xl bg-emerald-500/15 text-emerald-400 flex items-center justify-center shrink-0">
                <CalendarDays className="w-5 h-5" />
              </span>
              <div>
                <p className="text-sm font-bold text-white">Calendrier budgétaire</p>
                <p className="text-xs text-slate-400">Planifiez vos sorties et réservez automatiquement leur coût</p>
              </div>
            </button>
          </section>
        </>
      )}
    </div>
  );
};

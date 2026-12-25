import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Calculator,
  CalendarDays,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Pencil,
  Plus,
  ShoppingCart,
  Sparkles,
  Trash2,
  Utensils,
  X,
} from 'lucide-react';
import { useBudget } from '../../context/BudgetContext';
import { useConfirm } from '../common/ConfirmDialog';
import { api } from '../../services/api';
import {
  CATEGORIES,
  MealOriginType,
  MealPlanEntry,
  MealSlotType,
  WeeklyBudget,
  WeeklyBudgetScope,
  WeeklyOverviewResponse,
  WeeklyShoppingItem,
} from '../../types';
import { CATEGORY_FR, formatEur } from '../../utils/format';
import {
  computeCascadeWeeklyBudget,
  formatLocalIsoDate,
  formatWeekRangeFr,
  getMondayIso,
  shiftWeekIso,
  STUDENT_MEAL_PRESETS,
} from '../../utils/weekly';

const DAY_LABELS = ['Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche'] as const;
const SLOTS: { key: MealSlotType; label: string }[] = [
  { key: 'morning', label: 'Matin' },
  { key: 'noon', label: 'Midi' },
  { key: 'evening', label: 'Soir' },
];

const MEAL_TYPE_META: Record<MealOriginType, { label: string; className: string }> = {
  home: { label: 'Maison', className: 'bg-sky-500/15 text-sky-400 border-sky-500/30' },
  crous: { label: 'CROUS', className: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30' },
  out: { label: 'Extérieur', className: 'bg-amber-500/15 text-amber-400 border-amber-500/30' },
  skip: { label: 'Stock / 0€', className: 'bg-obsidian-850 text-slate-400 border-obsidian-800' },
};

const SCOPE_OPTIONS: { value: WeeklyBudgetScope; label: string }[] = [
  { value: 'FOOD', label: 'Nourriture (Courses + Repas)' },
  { value: 'ALL', label: 'Toutes dépenses variables' },
  ...CATEGORIES.map((c) => ({ value: c as WeeklyBudgetScope, label: CATEGORY_FR[c] ?? c })),
];

interface EditingCell {
  day_of_week: number;
  slot: MealSlotType;
  existing: MealPlanEntry | null;
}

export const WeeklyTab: React.FC = () => {
  const { accounts, fixedBills, importAccountId, privacyMode, refreshAll, showNotification } = useBudget();
  const confirm = useConfirm();

  const currentMonday = useMemo(() => getMondayIso(), []);
  const todayIso = useMemo(() => formatLocalIsoDate(new Date()), []);
  const [weekStart, setWeekStart] = useState<string>(currentMonday);
  const [overview, setOverview] = useState<WeeklyOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState(false);

  // Formulaire nouveau budget hebdo
  const [showBudgetForm, setShowBudgetForm] = useState(false);
  const [editingBudgetId, setEditingBudgetId] = useState<number | null>(null);
  const [budgetName, setBudgetName] = useState('Courses & Repas');
  const [budgetScope, setBudgetScope] = useState<WeeklyBudgetScope>('FOOD');
  const [budgetLimit, setBudgetLimit] = useState('35.90');

  // Calculateur cascade Excel
  const [showCascade, setShowCascade] = useState(false);
  const [cascadeMonthly, setCascadeMonthly] = useState('200');
  const [cascadeCustomDeduction, setCascadeCustomDeduction] = useState('56.41');
  const [selectedBillIds, setSelectedBillIds] = useState<number[]>([]);
  const [cascadeMode, setCascadeMode] = useState<'4w' | 'real'>('4w');

  // Édition repas
  const [editingCell, setEditingCell] = useState<EditingCell | null>(null);
  const [mealName, setMealName] = useState('');
  const [mealType, setMealType] = useState<MealOriginType>('home');
  const [mealCost, setMealCost] = useState('0');
  const [mealIngredients, setMealIngredients] = useState('');
  const [mealPrepared, setMealPrepared] = useState(false);

  // Liste de courses
  const [newItemName, setNewItemName] = useState('');
  const [newItemQty, setNewItemQty] = useState('');
  const [newItemPrice, setNewItemPrice] = useState('');
  const [priceDrafts, setPriceDrafts] = useState<Record<number, string>>({});

  // Passage en caisse
  const primaryAccountId = accounts.find((a) => a.is_primary)?.id ?? accounts[0]?.id ?? null;
  const [checkoutMerchant, setCheckoutMerchant] = useState('Courses semaine');
  const [checkoutAccountId, setCheckoutAccountId] = useState<number | null>(importAccountId ?? primaryAccountId);
  const [checkoutOnlyChecked, setCheckoutOnlyChecked] = useState(false);
  const [checkoutAmount, setCheckoutAmount] = useState('');
  const [checkoutAmountDirty, setCheckoutAmountDirty] = useState(false);

  useEffect(() => {
    if (checkoutAccountId === null && (importAccountId ?? primaryAccountId) !== null) {
      setCheckoutAccountId(importAccountId ?? primaryAccountId);
    }
  }, [checkoutAccountId, importAccountId, primaryAccountId]);

  const loadOverview = useCallback(async (targetWeek: string, silent = false) => {
    try {
      if (!silent) setLoading(true);
      const data = await api.getWeeklyOverview(targetWeek);
      setOverview(data);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de chargement hebdomadaire', 'error');
    } finally {
      if (!silent) setLoading(false);
    }
  }, [showNotification]);

  useEffect(() => {
    void loadOverview(weekStart);
  }, [weekStart, loadOverview]);

  // Synchroniser le montant pré-rempli du passage en caisse tant que l'utilisateur ne l'a pas édité
  useEffect(() => {
    if (!overview || checkoutAmountDirty) return;
    const total = checkoutOnlyChecked
      ? overview.food_kpi.shopping_checked_total
      : overview.food_kpi.shopping_list_total;
    setCheckoutAmount(total > 0 ? total.toFixed(2) : '');
  }, [overview, checkoutOnlyChecked, checkoutAmountDirty]);

  const checkedBillsSum = useMemo(
    () =>
      fixedBills
        .filter((b) => selectedBillIds.includes(b.id))
        .reduce((sum, b) => sum + b.amount, 0),
    [fixedBills, selectedBillIds]
  );

  const cascadeDeductionTotal = useMemo(() => {
    const custom = parseFloat(cascadeCustomDeduction.replace(',', '.')) || 0;
    return checkedBillsSum + Math.max(0, custom);
  }, [checkedBillsSum, cascadeCustomDeduction]);

  const cascadeResult = useMemo(
    () =>
      computeCascadeWeeklyBudget(
        parseFloat(cascadeMonthly.replace(',', '.')) || 0,
        cascadeDeductionTotal,
        cascadeMode
      ),
    [cascadeMonthly, cascadeDeductionTotal, cascadeMode]
  );

  const mealsMap = useMemo(() => {
    const map = new Map<string, MealPlanEntry>();
    for (const m of overview?.meals ?? []) {
      map.set(`${m.day_of_week}-${m.slot}`, m);
    }
    return map;
  }, [overview?.meals]);

  const maxDayBar = useMemo(() => {
    if (!overview) return 1;
    const vals = overview.daily_breakdown.flatMap((d) => [d.food_spent, d.planned_meals_cost]);
    return Math.max(5, ...vals);
  }, [overview]);

  const openMealModal = (dayIdx: number, slot: MealSlotType) => {
    const existing = mealsMap.get(`${dayIdx}-${slot}`) ?? null;
    setEditingCell({ day_of_week: dayIdx, slot, existing });
    setMealName(existing?.meal_name ?? '');
    setMealType(existing?.meal_type ?? 'home');
    setMealCost(existing ? String(existing.estimated_cost) : slot === 'noon' ? '1.00' : '1.50');
    setMealIngredients(existing?.ingredients ?? '');
    setMealPrepared(existing?.is_prepared ?? false);
  };

  const applyPreset = (preset: (typeof STUDENT_MEAL_PRESETS)[number]) => {
    setMealName(preset.meal_name);
    setMealType(preset.meal_type);
    setMealCost(preset.estimated_cost.toFixed(2));
    setMealIngredients(preset.ingredients);
  };

  const handleSaveMeal = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingCell || !mealName.trim()) {
      showNotification('Indiquez un nom de repas', 'error');
      return;
    }
    const cost = Math.max(0, parseFloat(mealCost.replace(',', '.')) || 0);
    try {
      setBusyAction(true);
      await api.upsertWeeklyMeal({
        week_start: weekStart,
        day_of_week: editingCell.day_of_week,
        slot: editingCell.slot,
        meal_name: mealName.trim(),
        meal_type: mealType,
        estimated_cost: cost,
        ingredients: mealIngredients.trim() || null,
        is_prepared: mealPrepared,
      });
      setEditingCell(null);
      showNotification('Repas enregistré', 'success');
      await loadOverview(weekStart, true);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur lors de la sauvegarde', 'error');
    } finally {
      setBusyAction(false);
    }
  };

  const handleDeleteMeal = async () => {
    if (!editingCell?.existing) return;
    try {
      setBusyAction(true);
      await api.deleteWeeklyMeal(editingCell.existing.id);
      setEditingCell(null);
      showNotification('Créneau vidé', 'info');
      await loadOverview(weekStart, true);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de suppression', 'error');
    } finally {
      setBusyAction(false);
    }
  };

  const handleToggleMealPrepared = async (e: React.MouseEvent, meal: MealPlanEntry) => {
    e.stopPropagation();
    try {
      await api.upsertWeeklyMeal({
        week_start: meal.week_start,
        day_of_week: meal.day_of_week,
        slot: meal.slot,
        meal_name: meal.meal_name,
        meal_type: meal.meal_type,
        estimated_cost: meal.estimated_cost,
        ingredients: meal.ingredients,
        is_prepared: !meal.is_prepared,
      });
      await loadOverview(weekStart, true);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de mise à jour', 'error');
    }
  };

  const handleSeedExcel = async () => {
    try {
      setBusyAction(true);
      const res = await api.seedExcelWeeklyTemplate(weekStart);
      showNotification(
        `Modèle chargé (${res.seeded_meals} repas${res.seeded_budget ? ' + budget 35,90 €' : ''})`,
        'success'
      );
      await loadOverview(weekStart, true);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur lors du pré-remplissage', 'error');
    } finally {
      setBusyAction(false);
    }
  };

  const handleCopyPreviousWeek = async () => {
    try {
      setBusyAction(true);
      const res = await api.copyPreviousWeekMeals(weekStart, false);
      showNotification(
        res.copied_count > 0
          ? `${res.copied_count} repas copiés depuis la semaine précédente`
          : 'Aucun nouveau créneau à copier',
        res.copied_count > 0 ? 'success' : 'info'
      );
      await loadOverview(weekStart, true);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de copie', 'error');
    } finally {
      setBusyAction(false);
    }
  };

  const handleGenerateShopping = async () => {
    try {
      setBusyAction(true);
      const res = await api.generateShoppingFromMeals(weekStart);
      showNotification(
        res.added_count > 0
          ? `${res.added_count} ingrédient(s) ajouté(s) à la liste de courses`
          : 'Tous les ingrédients du menu sont déjà dans la liste',
        res.added_count > 0 ? 'success' : 'info'
      );
      await loadOverview(weekStart, true);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de génération', 'error');
    } finally {
      setBusyAction(false);
    }
  };

  const resetBudgetForm = () => {
    setShowBudgetForm(false);
    setEditingBudgetId(null);
    setBudgetName('Courses & Repas');
    setBudgetScope('FOOD');
    setBudgetLimit('35.90');
  };

  const startEditBudget = (b: WeeklyBudget) => {
    setEditingBudgetId(b.id);
    setBudgetName(b.name);
    setBudgetScope(b.category);
    setBudgetLimit(b.weekly_limit.toFixed(2));
    setShowBudgetForm(true);
  };

  const handleSaveBudget = async (e: React.FormEvent) => {
    e.preventDefault();
    const limitVal = parseFloat(budgetLimit.replace(',', '.'));
    if (!budgetName.trim() || isNaN(limitVal) || limitVal <= 0) {
      showNotification('Indiquez un nom et un plafond positif', 'error');
      return;
    }
    try {
      setBusyAction(true);
      if (editingBudgetId !== null) {
        await api.updateWeeklyBudget(editingBudgetId, {
          name: budgetName.trim(),
          category: budgetScope,
          weekly_limit: limitVal,
        });
        showNotification('Budget hebdomadaire mis à jour', 'success');
      } else {
        await api.createWeeklyBudget({
          name: budgetName.trim(),
          category: budgetScope,
          weekly_limit: limitVal,
          is_active: true,
        });
        showNotification('Budget hebdomadaire créé', 'success');
      }
      resetBudgetForm();
      await loadOverview(weekStart, true);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur d’enregistrement', 'error');
    } finally {
      setBusyAction(false);
    }
  };

  const handleToggleBudgetActive = async (b: WeeklyBudget) => {
    try {
      await api.updateWeeklyBudget(b.id, { is_active: !b.is_active });
      await loadOverview(weekStart, true);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de mise à jour', 'error');
    }
  };

  const handleDeleteBudget = async (b: WeeklyBudget) => {
    const ok = await confirm({
      title: `Supprimer « ${b.name} » ?`,
      message: 'Vos transactions existantes ne sont pas affectées.',
      confirmLabel: 'Supprimer',
      danger: true,
    });
    if (!ok) return;
    try {
      await api.deleteWeeklyBudget(b.id);
      showNotification('Budget hebdomadaire supprimé', 'info');
      await loadOverview(weekStart, true);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de suppression', 'error');
    }
  };

  const handleApplyCascade = async () => {
    if (cascadeResult.weeklyBudget <= 0) {
      showNotification('Le budget hebdomadaire calculé doit être supérieur à 0 €', 'error');
      return;
    }
    try {
      setBusyAction(true);
      const existingFood = overview?.weekly_budgets.find((b) => b.category === 'FOOD');
      if (existingFood) {
        await api.updateWeeklyBudget(existingFood.id, {
          weekly_limit: cascadeResult.weeklyBudget,
          is_active: true,
        });
        showNotification(
          `Plafond nourriture ajusté à ${formatEur(cascadeResult.weeklyBudget, false)}/sem`,
          'success'
        );
      } else {
        await api.createWeeklyBudget({
          name: `Courses & Nourriture (${cascadeMonthly}€ − charges)`,
          category: 'FOOD',
          weekly_limit: cascadeResult.weeklyBudget,
          is_active: true,
        });
        showNotification(
          `Budget nourriture créé : ${formatEur(cascadeResult.weeklyBudget, false)}/sem`,
          'success'
        );
      }
      await loadOverview(weekStart, true);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur lors de l’application', 'error');
    } finally {
      setBusyAction(false);
    }
  };

  const handleAddShoppingItem = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newItemName.trim()) return;
    const estPrice = Math.max(0, parseFloat(newItemPrice.replace(',', '.')) || 0);
    try {
      await api.createWeeklyShoppingItem({
        week_start: weekStart,
        name: newItemName.trim(),
        quantity: newItemQty.trim() || null,
        estimated_price: estPrice,
      });
      setNewItemName('');
      setNewItemQty('');
      setNewItemPrice('');
      setCheckoutAmountDirty(false);
      await loadOverview(weekStart, true);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur d’ajout article', 'error');
    }
  };

  const handleToggleShoppingChecked = async (item: WeeklyShoppingItem) => {
    try {
      await api.updateWeeklyShoppingItem(item.id, { is_checked: !item.is_checked });
      setCheckoutAmountDirty(false);
      await loadOverview(weekStart, true);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de mise à jour', 'error');
    }
  };

  const handleSaveItemPrice = async (item: WeeklyShoppingItem) => {
    const draft = priceDrafts[item.id];
    if (draft === undefined) return;
    const nextPrice = Math.max(0, parseFloat(draft.replace(',', '.')) || 0);
    setPriceDrafts((prev) => {
      const next = { ...prev };
      delete next[item.id];
      return next;
    });
    if (nextPrice === item.estimated_price) return;
    try {
      await api.updateWeeklyShoppingItem(item.id, { estimated_price: nextPrice });
      setCheckoutAmountDirty(false);
      await loadOverview(weekStart, true);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de mise à jour du prix', 'error');
    }
  };

  const handleDeleteShoppingItem = async (id: number) => {
    try {
      await api.deleteWeeklyShoppingItem(id);
      setCheckoutAmountDirty(false);
      await loadOverview(weekStart, true);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de suppression', 'error');
    }
  };

  const handleCheckout = async (e: React.FormEvent) => {
    e.preventDefault();
    const parsedAmt = parseFloat(checkoutAmount.replace(',', '.'));
    if (isNaN(parsedAmt) || parsedAmt <= 0) {
      showNotification('Indiquez le montant réel du ticket de caisse (> 0 €)', 'error');
      return;
    }
    try {
      setBusyAction(true);
      const res = await api.checkoutWeeklyShopping({
        week_start: weekStart,
        merchant: checkoutMerchant.trim() || 'Courses semaine',
        amount: parsedAmt,
        only_checked: checkoutOnlyChecked,
        account_id: checkoutAccountId,
      });
      setCheckoutAmountDirty(false);
      showNotification(
        `Ticket enregistré : ${formatEur(res.transaction.amount, privacyMode)} (${res.transaction.clean_merchant})`,
        'success'
      );
      await refreshAll();
      await loadOverview(weekStart, true);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur lors de la validation', 'error');
    } finally {
      setBusyAction(false);
    }
  };

  const isEmptyState =
    overview !== null && overview.weekly_budgets.length === 0 && overview.meals.length === 0;

  if (loading && !overview) {
    return (
      <div className="space-y-5" aria-busy="true" aria-label="Chargement des budgets hebdomadaires">
        <div className="skeleton h-16" />
        <div className="skeleton h-40" />
        <div className="skeleton h-72" />
      </div>
    );
  }

  const kpi = overview?.food_kpi;

  return (
    <div className="space-y-6">
      {/* Navigateur de semaine */}
      <section className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setWeekStart((w) => shiftWeekIso(w, -1))}
            aria-label="Semaine précédente"
            className="min-h-[40px] px-3 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-800 text-xs font-semibold text-slate-200 inline-flex items-center gap-1"
          >
            <ChevronLeft className="w-4 h-4" />
            <span className="hidden sm:inline">Semaine préc.</span>
          </button>

          <div className="px-3 py-1.5 text-center">
            <p className="text-sm sm:text-base font-extrabold text-white tracking-tight flex items-center justify-center gap-2">
              <CalendarDays className="w-4 h-4 text-emerald-400 shrink-0" />
              <span className="tabular-nums">{formatWeekRangeFr(weekStart)}</span>
            </p>
            <div className="flex items-center justify-center gap-2 mt-0.5 text-xs">
              {overview?.is_current_week ? (
                <span className="text-emerald-400 font-semibold tabular-nums">
                  Cette semaine · {overview.days_remaining_in_week} j restant(s)
                </span>
              ) : (
                <button
                  type="button"
                  onClick={() => setWeekStart(currentMonday)}
                  className="text-emerald-400 hover:underline font-semibold"
                >
                  Revenir à cette semaine
                </button>
              )}
            </div>
          </div>

          <button
            type="button"
            onClick={() => setWeekStart((w) => shiftWeekIso(w, 1))}
            aria-label="Semaine suivante"
            className="min-h-[40px] px-3 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-800 text-xs font-semibold text-slate-200 inline-flex items-center gap-1"
          >
            <span className="hidden sm:inline">Semaine suiv.</span>
            <ChevronRight className="w-4 h-4" />
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowCascade((v) => !v)}
            aria-expanded={showCascade}
            className={`min-h-[40px] px-3 rounded-xl border text-xs font-semibold inline-flex items-center gap-1.5 ${
              showCascade
                ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-400'
                : 'bg-obsidian-850 border-obsidian-800 text-slate-200 hover:border-emerald-500/40'
            }`}
          >
            <Calculator className="w-4 h-4" />
            Calculateur cascade
          </button>
          <button
            type="button"
            onClick={() => {
              resetBudgetForm();
              setShowBudgetForm(true);
            }}
            className="btn-ink min-h-[40px] px-3.5 rounded-xl bg-emerald-500 hover:bg-emerald-600 text-white text-xs font-bold inline-flex items-center gap-1.5"
          >
            <Plus className="w-4 h-4" />
            Nouveau budget hebdo
          </button>
        </div>
      </section>

      {/* Bannière d'amorçage inspirée de l'Excel */}
      {isEmptyState && (
        <section className="bg-emerald-500/10 border border-emerald-500/30 rounded-xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="space-y-1">
            <h2 className="text-sm font-bold text-white flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-emerald-400" />
              Démarrer depuis votre modèle Excel
            </h2>
            <p className="text-xs text-slate-300">
              Crée automatiquement le plafond nourriture de 35,90 €/semaine (200 € − 56,41 € ÷ 4) et vos repas types : Thé & Biscuits, CROUS 1€, Riz poulet, Pâtes pesto et Pommes de terre.
            </p>
          </div>
          <button
            type="button"
            disabled={busyAction}
            onClick={() => void handleSeedExcel()}
            className="btn-ink min-h-[42px] px-4 rounded-xl bg-emerald-500 hover:bg-emerald-600 disabled:opacity-50 text-white text-xs font-bold shrink-0"
          >
            Pré-remplir avec le modèle Excel
          </button>
        </section>
      )}

      {/* Calculateur Cascade style Excel */}
      {showCascade && (
        <section className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-5 space-y-4">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="text-base font-bold text-white">
                Calculateur cascade : enveloppe mensuelle vers semaine
              </h2>
              <p className="text-xs text-slate-400 mt-0.5">
                Isolez vos micro-abonnements (ex. Vélib, Free, Google, Navigo = 56,41 €) de votre enveloppe mensuelle (200 €) pour obtenir votre vrai budget nourriture hebdomadaire.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setShowCascade(false)}
              aria-label="Fermer le calculateur"
              className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-obsidian-850"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <label className="space-y-1.5 text-xs">
              <span className="font-semibold text-slate-300">Enveloppe mensuelle (€)</span>
              <input
                type="number"
                step="0.01"
                min="0"
                value={cascadeMonthly}
                onChange={(e) => setCascadeMonthly(e.target.value)}
                className="w-full min-h-[42px] px-3 rounded-xl bg-obsidian-950 border border-obsidian-800 text-sm font-bold text-white tabular-nums outline-none focus:border-emerald-500"
              />
            </label>

            <label className="space-y-1.5 text-xs">
              <span className="font-semibold text-slate-300">Autres charges fixes déduites (€)</span>
              <input
                type="number"
                step="0.01"
                min="0"
                value={cascadeCustomDeduction}
                onChange={(e) => setCascadeCustomDeduction(e.target.value)}
                className="w-full min-h-[42px] px-3 rounded-xl bg-obsidian-950 border border-obsidian-800 text-sm font-bold text-white tabular-nums outline-none focus:border-emerald-500"
              />
            </label>

            <div className="space-y-1.5 text-xs">
              <span className="font-semibold text-slate-300 block">Diviseur mensuel</span>
              <div className="grid grid-cols-2 gap-1.5 p-1 bg-obsidian-950 border border-obsidian-800 rounded-xl">
                <button
                  type="button"
                  onClick={() => setCascadeMode('4w')}
                  className={`min-h-[34px] rounded-lg font-semibold ${
                    cascadeMode === '4w'
                      ? 'bg-emerald-500/20 text-emerald-400'
                      : 'text-slate-400 hover:text-white'
                  }`}
                >
                  4 sem. (Excel)
                </button>
                <button
                  type="button"
                  onClick={() => setCascadeMode('real')}
                  className={`min-h-[34px] rounded-lg font-semibold ${
                    cascadeMode === 'real'
                      ? 'bg-emerald-500/20 text-emerald-400'
                      : 'text-slate-400 hover:text-white'
                  }`}
                >
                  Mois réel (4,33)
                </button>
              </div>
            </div>
          </div>

          {fixedBills.length > 0 && (
            <div className="space-y-1.5">
              <p className="text-xs font-semibold text-slate-300">
                Ou cocher des charges fixes déjà enregistrées (s’ajoutent au montant ci-dessus) :
              </p>
              <div className="flex flex-wrap gap-2">
                {fixedBills.map((bill) => {
                  const checked = selectedBillIds.includes(bill.id);
                  return (
                    <button
                      key={bill.id}
                      type="button"
                      onClick={() =>
                        setSelectedBillIds((prev) =>
                          checked ? prev.filter((id) => id !== bill.id) : [...prev, bill.id]
                        )
                      }
                      className={`min-h-[36px] px-3 rounded-xl border text-xs font-medium inline-flex items-center gap-1.5 tabular-nums ${
                        checked
                          ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-400'
                          : 'bg-obsidian-950 border-obsidian-800 text-slate-300 hover:border-slate-600'
                      }`}
                    >
                      {checked && <Check className="w-3.5 h-3.5" />}
                      <span>{bill.name}</span>
                      <span className="opacity-80">{formatEur(bill.amount, privacyMode)}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          <div className="pt-3 border-t border-obsidian-800 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs sm:text-sm tabular-nums">
              <span className="text-slate-400">
                Net mensuel : <strong className="text-white">{formatEur(cascadeResult.netMonthly, privacyMode)}</strong>
              </span>
              <span className="text-slate-400">
                Plafond semaine :{' '}
                <strong className="text-emerald-400 text-base">
                  {formatEur(cascadeResult.weeklyBudget, privacyMode)}
                </strong>
              </span>
              <span className="text-slate-400">
                Soit <strong className="text-white">{formatEur(cascadeResult.dailyBudget, privacyMode)}/jour</strong>
              </span>
            </div>

            <button
              type="button"
              disabled={busyAction || cascadeResult.weeklyBudget <= 0}
              onClick={() => void handleApplyCascade()}
              className="btn-ink min-h-[42px] px-4 rounded-xl bg-emerald-500 hover:bg-emerald-600 disabled:opacity-50 text-white text-xs font-bold shrink-0"
            >
              Appliquer ce plafond Nourriture
            </button>
          </div>
        </section>
      )}

      {/* Formulaire de création / édition de budget hebdomadaire */}
      {showBudgetForm && (
        <form
          onSubmit={(e) => void handleSaveBudget(e)}
          className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-5 space-y-4"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold text-white">
              {editingBudgetId !== null ? 'Modifier le budget hebdomadaire' : 'Créer un budget hebdomadaire'}
            </h2>
            <button
              type="button"
              onClick={resetBudgetForm}
              aria-label="Annuler"
              className="p-1.5 rounded-lg text-slate-400 hover:text-white"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <label className="space-y-1 text-xs">
              <span className="font-semibold text-slate-300">Nom</span>
              <input
                type="text"
                required
                value={budgetName}
                onChange={(e) => setBudgetName(e.target.value)}
                placeholder="Ex. Courses & Repas"
                className="w-full min-h-[42px] px-3 rounded-xl bg-obsidian-950 border border-obsidian-800 text-sm text-white outline-none focus:border-emerald-500"
              />
            </label>
            <label className="space-y-1 text-xs">
              <span className="font-semibold text-slate-300">Périmètre suivi</span>
              <select
                value={budgetScope}
                onChange={(e) => setBudgetScope(e.target.value as WeeklyBudgetScope)}
                className="w-full min-h-[42px] px-3 rounded-xl bg-obsidian-950 border border-obsidian-800 text-sm text-white outline-none focus:border-emerald-500"
              >
                {SCOPE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1 text-xs">
              <span className="font-semibold text-slate-300">Plafond hebdomadaire (€)</span>
              <input
                type="number"
                required
                step="0.01"
                min="0.01"
                value={budgetLimit}
                onChange={(e) => setBudgetLimit(e.target.value)}
                className="w-full min-h-[42px] px-3 rounded-xl bg-obsidian-950 border border-obsidian-800 text-sm font-bold text-white tabular-nums outline-none focus:border-emerald-500"
              />
            </label>
          </div>
          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={resetBudgetForm}
              className="min-h-[40px] px-4 rounded-xl bg-obsidian-850 border border-obsidian-800 text-xs font-semibold text-slate-300"
            >
              Annuler
            </button>
            <button
              type="submit"
              disabled={busyAction}
              className="btn-ink min-h-[40px] px-4 rounded-xl bg-emerald-500 hover:bg-emerald-600 disabled:opacity-50 text-white text-xs font-bold"
            >
              {editingBudgetId !== null ? 'Enregistrer' : 'Créer le budget'}
            </button>
          </div>
        </form>
      )}

      {/* Budgets hebdomadaires actifs + barre 7 jours */}
      <section className="space-y-4">
        <div className="flex items-baseline justify-between gap-2">
          <h2 className="text-base font-extrabold text-white tracking-tight">Budgets par semaine</h2>
          <span className="text-xs text-slate-400">Suivi en direct sur les transactions réelles (lun – dim)</span>
        </div>

        {overview && overview.weekly_budgets.length > 0 ? (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {overview.weekly_budgets.map((b) => {
              const barColor =
                b.status === 'overrun'
                  ? 'bg-rose-500'
                  : b.status === 'warning'
                    ? 'bg-amber-500'
                    : 'bg-emerald-500';
              const textColor =
                b.status === 'overrun'
                  ? 'text-rose-400'
                  : b.status === 'warning'
                    ? 'text-amber-400'
                    : 'text-emerald-400';

              return (
                <article
                  key={b.id}
                  className={`bg-obsidian-900 border border-obsidian-800 rounded-xl p-5 space-y-3 ${
                    b.is_active ? '' : 'opacity-60'
                  }`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <h3 className="text-sm font-bold text-white truncate">{b.name}</h3>
                      <p className="text-xs text-slate-400 mt-0.5">{b.category_label}</p>
                    </div>
                    <div className="flex items-center gap-1 shrink-0">
                      <button
                        type="button"
                        onClick={() => void handleToggleBudgetActive(b)}
                        title={b.is_active ? 'Mettre en pause' : 'Réactiver'}
                        className="min-h-[34px] px-2.5 rounded-lg bg-obsidian-850 border border-obsidian-800 text-[11px] font-semibold text-slate-300"
                      >
                        {b.is_active ? 'Actif' : 'Pause'}
                      </button>
                      <button
                        type="button"
                        onClick={() => startEditBudget(b)}
                        aria-label={`Modifier ${b.name}`}
                        className="min-h-[34px] min-w-[34px] rounded-lg bg-obsidian-850 border border-obsidian-800 text-slate-300 hover:text-white flex items-center justify-center"
                      >
                        <Pencil className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDeleteBudget(b)}
                        aria-label={`Supprimer ${b.name}`}
                        className="min-h-[34px] min-w-[34px] rounded-lg bg-obsidian-850 border border-obsidian-800 text-slate-300 hover:text-rose-400 flex items-center justify-center"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>

                  <div className="flex items-baseline justify-between gap-2 tabular-nums">
                    <div>
                      <span className="text-xl font-extrabold text-white">
                        {formatEur(b.spent_this_week, privacyMode)}
                      </span>
                      <span className="text-xs text-slate-400 ml-1.5">
                        / {formatEur(b.weekly_limit, privacyMode)}
                      </span>
                    </div>
                    <span className={`text-xs font-bold ${textColor}`}>
                      {b.progress_percent.toFixed(0)} %
                    </span>
                  </div>

                  <div className="h-2.5 w-full rounded-full bg-obsidian-850 overflow-hidden">
                    <div
                      className={`h-full rounded-full transition-all duration-300 ${barColor}`}
                      style={{ width: `${Math.min(100, Math.max(0, b.progress_percent))}%` }}
                    />
                  </div>

                  <div className="grid grid-cols-3 gap-2 pt-1 text-xs tabular-nums">
                    <div>
                      <p className="text-slate-400">Reste</p>
                      <p className="font-bold text-white">{formatEur(b.remaining, privacyMode)}</p>
                    </div>
                    <div>
                      <p className="text-slate-400">Par jour restant</p>
                      <p className="font-bold text-emerald-400">
                        {formatEur(b.daily_allowance_remaining, privacyMode)}/j
                      </p>
                    </div>
                    <div>
                      <p className="text-slate-400">vs sem. préc.</p>
                      <p className="font-bold text-white">
                        {b.vs_previous_percent === null
                          ? '—'
                          : `${b.vs_previous_percent > 0 ? '+' : ''}${b.vs_previous_percent.toFixed(0)} %`}
                      </p>
                    </div>
                  </div>

                  <p className="text-[11px] text-slate-400 pt-2 border-t border-obsidian-800 tabular-nums">
                    Équiv. mensuel : {formatEur(b.equivalent_monthly_4w, privacyMode)} (×4 sem.) ·{' '}
                    {formatEur(b.equivalent_monthly_real, privacyMode)} (mois réel 4,33)
                  </p>
                </article>
              );
            })}
          </div>
        ) : (
          <div className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-6 text-center space-y-2">
            <p className="text-sm font-semibold text-white">Aucun budget hebdomadaire défini</p>
            <p className="text-xs text-slate-400">
              Ajoutez un plafond hebdomadaire ou utilisez le calculateur cascade pour convertir vos 200 €/mois en budget semaine.
            </p>
          </div>
        )}

        {/* Répartition 7 jours : réel nourriture vs coût repas planifié */}
        {overview && (
          <div className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-bold text-white">Dépenses nourriture vs repas planifiés (7 jours)</h3>
              <div className="flex items-center gap-3 text-[11px] text-slate-400">
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-sm bg-emerald-500" /> Débité réel
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-sm bg-sky-500/70" /> Repas prévu
                </span>
              </div>
            </div>
            <div className="grid grid-cols-7 gap-2 items-end h-28 pt-2">
              {overview.daily_breakdown.map((d) => {
                const isToday = d.date === todayIso;
                const realH = Math.round((d.food_spent / maxDayBar) * 100);
                const planH = Math.round((d.planned_meals_cost / maxDayBar) * 100);
                return (
                  <div
                    key={d.date}
                    title={`${d.day_label} : réel ${formatEur(d.food_spent, privacyMode)} · prévu ${formatEur(d.planned_meals_cost, privacyMode)}`}
                    className="flex flex-col items-center gap-1.5 h-full justify-end"
                  >
                    <div className="flex items-end gap-1 h-20 w-full justify-center">
                      <div
                        className="w-2.5 sm:w-3.5 rounded-t bg-emerald-500 transition-all duration-300"
                        style={{ height: `${d.food_spent > 0 ? Math.max(8, realH) : 2}%`, opacity: d.food_spent > 0 ? 1 : 0.25 }}
                      />
                      <div
                        className="w-2.5 sm:w-3.5 rounded-t bg-sky-500/75 transition-all duration-300"
                        style={{ height: `${d.planned_meals_cost > 0 ? Math.max(8, planH) : 2}%`, opacity: d.planned_meals_cost > 0 ? 1 : 0.25 }}
                      />
                    </div>
                    <span
                      className={`text-[11px] font-semibold ${
                        isToday ? 'text-emerald-400' : 'text-slate-400'
                      }`}
                    >
                      {d.day_label.slice(0, 3)}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </section>

      {/* Bandeau KPI Alimentation */}
      {kpi && (
        <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <div className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-4 space-y-1">
            <p className="text-xs font-semibold text-slate-400">Réel vs projeté (semaine)</p>
            <p className="text-lg font-extrabold text-white tabular-nums">
              {formatEur(kpi.actual_food_spent, privacyMode)}
              <span className="text-xs font-semibold text-slate-400 ml-1.5">
                / {formatEur(kpi.projected_week_food_cost, privacyMode)} prévu
              </span>
            </p>
            <p className="text-[11px] text-slate-400 tabular-nums">
              {kpi.food_weekly_limit !== null
                ? `Plafond ${formatEur(kpi.food_weekly_limit, privacyMode)} · max(maison, panier) + CROUS/ext.`
                : 'Sans double comptage : max(maison, panier) + CROUS/ext.'}
            </p>
          </div>

          <div className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-4 space-y-1">
            <p className="text-xs font-semibold text-slate-400">Complétude du menu</p>
            <p className="text-lg font-extrabold text-white tabular-nums">
              {kpi.covered_slots_count} / {kpi.total_slots} créneaux
            </p>
            <p className="text-[11px] text-slate-400 tabular-nums">
              {kpi.prepared_meals_count} prêt(s) · {kpi.crous_meals_count} CROUS · {kpi.home_meals_count} maison · {kpi.out_meals_count} ext.
            </p>
          </div>

          <div className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-4 space-y-1">
            <p className="text-xs font-semibold text-slate-400">Coût moyen / repas</p>
            <p className="text-lg font-extrabold text-white tabular-nums">
              {formatEur(kpi.average_planned_meal_cost, privacyMode)}
            </p>
            <p className="text-[11px] text-emerald-400 font-semibold tabular-nums">
              {kpi.max_cost_per_unplanned_meal !== null
                ? `Max ${formatEur(kpi.max_cost_per_unplanned_meal, privacyMode)}/repas sur ${kpi.unplanned_slots_count} vide(s)`
                : kpi.unplanned_slots_count > 0
                  ? `${kpi.unplanned_slots_count} créneau(x) encore libre(s)`
                  : 'Semaine complète'}
            </p>
          </div>

          <div className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-4 space-y-1">
            <p className="text-xs font-semibold text-slate-400">Panier courses prévu</p>
            <p className="text-lg font-extrabold text-white tabular-nums">
              {formatEur(kpi.shopping_list_total, privacyMode)}
            </p>
            <p className="text-[11px] text-slate-400 tabular-nums">
              {kpi.shopping_checked_count} / {kpi.shopping_items_count} article(s) cochés
              {kpi.shopping_checked_total > 0 ? ` (${formatEur(kpi.shopping_checked_total, privacyMode)})` : ''}
            </p>
          </div>
        </section>
      )}

      {/* Grille Menus de la semaine */}
      <section className="bg-obsidian-900 border border-obsidian-800 rounded-xl overflow-hidden">
        <div className="px-5 py-4 border-b border-obsidian-800 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-extrabold text-white flex items-center gap-2">
              <Utensils className="w-4 h-4 text-emerald-400" />
              Menus de la semaine
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Cliquez sur un créneau pour saisir un repas ou utiliser vos raccourcis étudiants (CROUS 1€, Riz poulet, Pâtes pesto…).
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busyAction}
              onClick={() => void handleCopyPreviousWeek()}
              className="min-h-[38px] px-3 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-800 text-xs font-semibold text-slate-200 inline-flex items-center gap-1.5"
            >
              <Copy className="w-3.5 h-3.5" />
              Copier la semaine préc.
            </button>
            <button
              type="button"
              disabled={busyAction}
              onClick={() => void handleGenerateShopping()}
              className="btn-ink min-h-[38px] px-3 rounded-xl bg-emerald-500 hover:bg-emerald-600 disabled:opacity-50 text-white text-xs font-bold inline-flex items-center gap-1.5"
            >
              <ShoppingCart className="w-3.5 h-3.5" />
              Générer la liste de courses
            </button>
          </div>
        </div>

        {/* Version Desktop : tableau 7 x 3 */}
        <div className="hidden md:block overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-obsidian-800 bg-obsidian-950/60 text-xs text-slate-400">
                <th className="py-2.5 px-4 font-semibold w-32">Jour</th>
                {SLOTS.map((s) => (
                  <th key={s.key} className="py-2.5 px-3 font-semibold">
                    {s.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-obsidian-800">
              {DAY_LABELS.map((dayLabel, dayIdx) => {
                const dayIso = overview?.daily_breakdown[dayIdx]?.date;
                const isToday = dayIso === todayIso;
                return (
                  <tr key={dayLabel} className={isToday ? 'bg-emerald-500/5' : ''}>
                    <td className="py-3 px-4 align-top">
                      <p className={`text-xs font-bold ${isToday ? 'text-emerald-400' : 'text-white'}`}>
                        {dayLabel}
                      </p>
                      {dayIso && (
                        <p className="text-[11px] text-slate-400 tabular-nums">
                          {new Date(`${dayIso}T00:00:00`).toLocaleDateString('fr-FR', {
                            day: 'numeric',
                            month: 'short',
                          })}
                        </p>
                      )}
                    </td>
                    {SLOTS.map((slot) => {
                      const meal = mealsMap.get(`${dayIdx}-${slot.key}`);
                      const meta = meal ? MEAL_TYPE_META[meal.meal_type] : null;
                      return (
                        <td key={slot.key} className="p-2 align-top w-1/3">
                          <button
                            type="button"
                            onClick={() => openMealModal(dayIdx, slot.key)}
                            className={`w-full min-h-[68px] text-left rounded-xl p-2.5 border transition-colors ${
                              meal
                                ? 'bg-obsidian-850/70 hover:bg-obsidian-850 border-obsidian-800'
                                : 'bg-transparent hover:bg-obsidian-850/40 border-dashed border-obsidian-800 text-slate-400'
                            }`}
                          >
                            {meal && meta ? (
                              <div className="space-y-1.5">
                                <div className="flex items-start justify-between gap-2">
                                  <span
                                    className={`text-xs font-bold text-white leading-snug ${
                                      meal.is_prepared ? 'line-through opacity-65' : ''
                                    }`}
                                  >
                                    {meal.meal_name}
                                  </span>
                                  <span
                                    role="checkbox"
                                    aria-checked={meal.is_prepared}
                                    aria-label={`Marquer ${meal.meal_name} comme préparé`}
                                    onClick={(e) => void handleToggleMealPrepared(e, meal)}
                                    className={`w-5 h-5 rounded-md border flex items-center justify-center shrink-0 ${
                                      meal.is_prepared
                                        ? 'bg-emerald-500 border-emerald-500 text-white'
                                        : 'border-obsidian-700 text-transparent hover:border-emerald-500'
                                    }`}
                                  >
                                    <Check className="w-3 h-3" />
                                  </span>
                                </div>
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <span
                                    className={`px-1.5 py-0.5 rounded-md border text-[10px] font-semibold ${meta.className}`}
                                  >
                                    {meta.label}
                                  </span>
                                  <span className="text-[11px] font-semibold text-slate-300 tabular-nums">
                                    {formatEur(meal.estimated_cost, privacyMode)}
                                  </span>
                                </div>
                                {meal.ingredients && (
                                  <p className="text-[10px] text-slate-400 truncate">
                                    {meal.ingredients}
                                  </p>
                                )}
                              </div>
                            ) : (
                              <span className="text-[11px] inline-flex items-center gap-1">
                                <Plus className="w-3 h-3" /> Ajouter
                              </span>
                            )}
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {/* Version Mobile : cartes empilées par jour */}
        <div className="md:hidden divide-y divide-obsidian-800">
          {DAY_LABELS.map((dayLabel, dayIdx) => {
            const dayIso = overview?.daily_breakdown[dayIdx]?.date;
            const isToday = dayIso === todayIso;
            return (
              <div key={dayLabel} className={`p-4 space-y-2 ${isToday ? 'bg-emerald-500/5' : ''}`}>
                <p className={`text-xs font-bold ${isToday ? 'text-emerald-400' : 'text-white'}`}>
                  {dayLabel}
                </p>
                <div className="grid grid-cols-1 gap-2">
                  {SLOTS.map((slot) => {
                    const meal = mealsMap.get(`${dayIdx}-${slot.key}`);
                    const meta = meal ? MEAL_TYPE_META[meal.meal_type] : null;
                    return (
                      <button
                        key={slot.key}
                        type="button"
                        onClick={() => openMealModal(dayIdx, slot.key)}
                        className="w-full min-h-[44px] px-3 py-2 rounded-xl border border-obsidian-800 bg-obsidian-850/60 flex items-center justify-between gap-2 text-left"
                      >
                        <div className="min-w-0">
                          <span className="text-[11px] font-semibold text-slate-400 mr-2">
                            {slot.label}
                          </span>
                          {meal ? (
                            <span className={`text-xs font-bold text-white ${meal.is_prepared ? 'line-through opacity-65' : ''}`}>
                              {meal.meal_name}
                            </span>
                          ) : (
                            <span className="text-xs text-slate-400">Libre</span>
                          )}
                        </div>
                        {meal && meta && (
                          <div className="flex items-center gap-1.5 shrink-0">
                            <span className={`px-1.5 py-0.5 rounded-md border text-[10px] font-semibold ${meta.className}`}>
                              {meta.label}
                            </span>
                            <span className="text-[11px] font-semibold text-slate-300 tabular-nums">
                              {formatEur(meal.estimated_cost, privacyMode)}
                            </span>
                          </div>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Liste de courses & passage en caisse */}
      <section className="bg-obsidian-900 border border-obsidian-800 rounded-xl overflow-hidden">
        <div className="px-5 py-4 border-b border-obsidian-800 flex items-baseline justify-between gap-2">
          <div>
            <h2 className="text-base font-extrabold text-white flex items-center gap-2">
              <ShoppingCart className="w-4 h-4 text-emerald-400" />
              Liste de courses de la semaine
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Estimez vos articles, cochez en rayon puis convertissez le ticket final en dépense réelle.
            </p>
          </div>
          {kpi && (
            <span className="text-sm font-extrabold text-white tabular-nums shrink-0">
              {formatEur(kpi.shopping_list_total, privacyMode)}
            </span>
          )}
        </div>

        <form
          onSubmit={(e) => void handleAddShoppingItem(e)}
          className="p-4 border-b border-obsidian-800 bg-obsidian-950/40 grid grid-cols-1 sm:grid-cols-12 gap-2"
        >
          <input
            type="text"
            value={newItemName}
            onChange={(e) => setNewItemName(e.target.value)}
            placeholder="Article (ex. Poulet 1kg, Riz…)"
            aria-label="Nom de l'article"
            className="sm:col-span-5 min-h-[40px] px-3 rounded-xl bg-obsidian-950 border border-obsidian-800 text-xs text-white outline-none focus:border-emerald-500"
          />
          <input
            type="text"
            value={newItemQty}
            onChange={(e) => setNewItemQty(e.target.value)}
            placeholder="Qté (opt.)"
            aria-label="Quantité"
            className="sm:col-span-2 min-h-[40px] px-3 rounded-xl bg-obsidian-950 border border-obsidian-800 text-xs text-white outline-none focus:border-emerald-500"
          />
          <input
            type="number"
            step="0.01"
            min="0"
            value={newItemPrice}
            onChange={(e) => setNewItemPrice(e.target.value)}
            placeholder="Prix €"
            aria-label="Prix estimé en euros"
            className="sm:col-span-2 min-h-[40px] px-3 rounded-xl bg-obsidian-950 border border-obsidian-800 text-xs text-white tabular-nums outline-none focus:border-emerald-500"
          />
          <button
            type="submit"
            disabled={!newItemName.trim()}
            className="btn-ink sm:col-span-3 min-h-[40px] px-3 rounded-xl bg-emerald-500 hover:bg-emerald-600 disabled:opacity-50 text-white text-xs font-bold inline-flex items-center justify-center gap-1.5"
          >
            <Plus className="w-4 h-4" />
            Ajouter à la liste
          </button>
        </form>

        {overview && overview.shopping_items.length > 0 ? (
          <ul className="divide-y divide-obsidian-800">
            {overview.shopping_items.map((item) => (
              <li
                key={item.id}
                className="px-5 py-3 flex flex-wrap sm:flex-nowrap items-center justify-between gap-3"
              >
                <div className="flex items-center gap-3 min-w-0 flex-1">
                  <button
                    type="button"
                    role="checkbox"
                    aria-checked={item.is_checked}
                    aria-label={`Cocher ${item.name}`}
                    onClick={() => void handleToggleShoppingChecked(item)}
                    className={`w-6 h-6 rounded-lg border flex items-center justify-center shrink-0 ${
                      item.is_checked
                        ? 'bg-emerald-500 border-emerald-500 text-white'
                        : 'border-obsidian-700 text-transparent hover:border-emerald-500'
                    }`}
                  >
                    <Check className="w-3.5 h-3.5" />
                  </button>
                  <div className="min-w-0">
                    <p className={`text-sm font-semibold text-white truncate ${item.is_checked ? 'line-through opacity-60' : ''}`}>
                      {item.name}
                      {item.quantity && (
                        <span className="text-xs font-normal text-slate-400 ml-1.5">({item.quantity})</span>
                      )}
                    </p>
                    {item.source_meal && (
                      <p className="text-[11px] text-slate-400 truncate">Pour : {item.source_meal}</p>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <label className="inline-flex items-center gap-1 bg-obsidian-950 border border-obsidian-800 rounded-lg px-2 min-h-[36px]">
                    <input
                      type="number"
                      step="0.01"
                      min="0"
                      aria-label={`Prix estimé de ${item.name}`}
                      value={priceDrafts[item.id] ?? String(item.estimated_price)}
                      onChange={(e) =>
                        setPriceDrafts((prev) => ({ ...prev, [item.id]: e.target.value }))
                      }
                      onBlur={() => void handleSaveItemPrice(item)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') {
                          e.currentTarget.blur();
                        }
                      }}
                      className="w-16 bg-transparent text-right text-xs font-bold text-white tabular-nums outline-none"
                    />
                    <span className="text-xs text-slate-400">€</span>
                  </label>
                  <button
                    type="button"
                    onClick={() => void handleDeleteShoppingItem(item.id)}
                    aria-label={`Supprimer ${item.name}`}
                    className="min-h-[36px] min-w-[36px] rounded-lg bg-obsidian-850 border border-obsidian-800 text-slate-400 hover:text-rose-400 flex items-center justify-center"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <div className="p-6 text-center text-xs text-slate-400">
            Aucun article pour cette semaine. Ajoutez-en un ou cliquez sur « Générer la liste de courses » depuis le menu.
          </div>
        )}

        {/* Barre de validation en caisse */}
        <form
          onSubmit={(e) => void handleCheckout(e)}
          className="px-5 py-4 border-t border-obsidian-800 bg-obsidian-950/60 flex flex-col lg:flex-row lg:items-center justify-between gap-3"
        >
          <div className="flex flex-wrap items-center gap-2.5 flex-1">
            <input
              type="text"
              value={checkoutMerchant}
              onChange={(e) => setCheckoutMerchant(e.target.value)}
              placeholder="Enseigne (ex. Lidl Saclay)"
              aria-label="Enseigne du ticket de courses"
              className="min-h-[40px] px-3 rounded-xl bg-obsidian-900 border border-obsidian-800 text-xs text-white w-44 outline-none focus:border-emerald-500"
            />
            <select
              value={checkoutAccountId ?? ''}
              onChange={(e) => setCheckoutAccountId(e.target.value ? Number(e.target.value) : null)}
              aria-label="Compte débité"
              className="min-h-[40px] px-3 rounded-xl bg-obsidian-900 border border-obsidian-800 text-xs text-white outline-none focus:border-emerald-500"
            >
              {accounts
                .filter((a) => !a.is_archived)
                .map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
            </select>
            <label className="inline-flex items-center gap-1.5 bg-obsidian-900 border border-obsidian-800 rounded-xl px-3 min-h-[40px]">
              <input
                type="number"
                step="0.01"
                min="0.01"
                placeholder="Ticket €"
                aria-label="Montant réel du ticket de courses"
                value={checkoutAmount}
                onChange={(e) => {
                  setCheckoutAmountDirty(true);
                  setCheckoutAmount(e.target.value);
                }}
                className="w-20 bg-transparent text-right text-xs font-bold text-white tabular-nums outline-none"
              />
              <span className="text-xs font-bold text-slate-400">€</span>
            </label>
            <label className="inline-flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={checkoutOnlyChecked}
                onChange={(e) => {
                  setCheckoutOnlyChecked(e.target.checked);
                  setCheckoutAmountDirty(false);
                }}
                className="accent-emerald-500"
              />
              Articles cochés uniquement
            </label>
          </div>

          <button
            type="submit"
            disabled={busyAction}
            className="btn-ink min-h-[42px] px-4 rounded-xl bg-emerald-500 hover:bg-emerald-600 disabled:opacity-50 text-white text-xs font-bold whitespace-nowrap"
          >
            Enregistrer en dépense réelle
          </button>
        </form>
      </section>

      {/* Modale d'édition d'un repas */}
      {editingCell && (
        <div
          className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Éditer un repas"
        >
          <form
            onSubmit={(e) => void handleSaveMeal(e)}
            className="w-full max-w-lg bg-obsidian-900 border border-obsidian-800 rounded-2xl p-5 space-y-4 shadow-2xl"
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <h3 className="text-base font-extrabold text-white">
                  {DAY_LABELS[editingCell.day_of_week]} · {SLOTS.find((s) => s.key === editingCell.slot)?.label}
                </h3>
                <p className="text-xs text-slate-400 mt-0.5">
                  Choisissez un raccourci ou saisissez votre repas personnalisé.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setEditingCell(null)}
                aria-label="Fermer"
                className="p-1.5 rounded-lg text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="flex flex-wrap gap-1.5">
              {STUDENT_MEAL_PRESETS.map((preset) => (
                <button
                  key={preset.label}
                  type="button"
                  onClick={() => applyPreset(preset)}
                  className="min-h-[32px] px-2.5 rounded-lg bg-obsidian-850 hover:bg-emerald-500/15 border border-obsidian-800 hover:border-emerald-500/40 text-[11px] font-semibold text-slate-200 hover:text-emerald-400"
                >
                  {preset.label}
                </button>
              ))}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label className="space-y-1 text-xs sm:col-span-2">
                <span className="font-semibold text-slate-300">Nom du repas</span>
                <input
                  type="text"
                  required
                  value={mealName}
                  onChange={(e) => setMealName(e.target.value)}
                  placeholder="Ex. Riz poulet"
                  className="w-full min-h-[42px] px-3 rounded-xl bg-obsidian-950 border border-obsidian-800 text-sm text-white outline-none focus:border-emerald-500"
                />
              </label>

              <label className="space-y-1 text-xs">
                <span className="font-semibold text-slate-300">Type</span>
                <select
                  value={mealType}
                  onChange={(e) => setMealType(e.target.value as MealOriginType)}
                  className="w-full min-h-[42px] px-3 rounded-xl bg-obsidian-950 border border-obsidian-800 text-sm text-white outline-none focus:border-emerald-500"
                >
                  <option value="home">Maison (via courses)</option>
                  <option value="crous">CROUS</option>
                  <option value="out">Extérieur / Resto</option>
                  <option value="skip">Restes / Stock (0€)</option>
                </select>
              </label>

              <label className="space-y-1 text-xs">
                <span className="font-semibold text-slate-300">Coût estimé (€)</span>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={mealCost}
                  onChange={(e) => setMealCost(e.target.value)}
                  className="w-full min-h-[42px] px-3 rounded-xl bg-obsidian-950 border border-obsidian-800 text-sm font-bold text-white tabular-nums outline-none focus:border-emerald-500"
                />
              </label>

              <label className="space-y-1 text-xs sm:col-span-2">
                <span className="font-semibold text-slate-300">Ingrédients (séparés par des virgules)</span>
                <input
                  type="text"
                  value={mealIngredients}
                  onChange={(e) => setMealIngredients(e.target.value)}
                  placeholder="Ex. riz, poulet, sauce soja"
                  className="w-full min-h-[42px] px-3 rounded-xl bg-obsidian-950 border border-obsidian-800 text-sm text-white outline-none focus:border-emerald-500"
                />
              </label>

              <label className="inline-flex items-center gap-2 text-xs text-slate-300 sm:col-span-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={mealPrepared}
                  onChange={(e) => setMealPrepared(e.target.checked)}
                  className="accent-emerald-500"
                />
                Repas déjà préparé / consommé
              </label>
            </div>

            <div className="flex items-center justify-between gap-2 pt-2 border-t border-obsidian-800">
              {editingCell.existing ? (
                <button
                  type="button"
                  disabled={busyAction}
                  onClick={() => void handleDeleteMeal()}
                  className="min-h-[40px] px-3 rounded-xl bg-rose-500/15 border border-rose-500/30 text-rose-400 text-xs font-semibold inline-flex items-center gap-1.5"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  Vider
                </button>
              ) : (
                <span />
              )}

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setEditingCell(null)}
                  className="min-h-[40px] px-4 rounded-xl bg-obsidian-850 border border-obsidian-800 text-xs font-semibold text-slate-300"
                >
                  Annuler
                </button>
                <button
                  type="submit"
                  disabled={busyAction}
                  className="btn-ink min-h-[40px] px-4 rounded-xl bg-emerald-500 hover:bg-emerald-600 disabled:opacity-50 text-white text-xs font-bold"
                >
                  Enregistrer
                </button>
              </div>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};

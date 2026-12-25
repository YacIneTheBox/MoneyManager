import { BudgetScopeMode, Transaction } from '../../types';

/** Mode actuel d'une opération, déduit de ses champs */
export const budgetScopeOf = (tx: Transaction): BudgetScopeMode => {
  if (tx.exclude_from_budget) return 'excluded';
  if (tx.budget_date) return tx.budget_date < tx.date ? 'previous_cycle' : 'next_cycle';
  return 'normal';
};

/** Date qui détermine le cycle de l'opération (même règle que le moteur) */
export const effectiveBudgetDate = (tx: Transaction): string => tx.budget_date ?? tx.date;

/** L'opération compte-t-elle dans le budget à la date donnée (AAAA-MM-JJ) ? */
export const countsInBudgetOn = (tx: Transaction, isoDate: string): boolean =>
  !tx.exclude_from_budget && effectiveBudgetDate(tx) === isoDate;

/** L'opération apparaît-elle et compte-t-elle dans le cycle donné ? Les opérations « Hors budget » sont toujours exclues. */
export const isCountedInCycle = (tx: Transaction, cycleStart?: string, cycleEnd?: string): boolean => {
  if (tx.exclude_from_budget) return false;
  if (cycleStart && cycleEnd) {
    const eff = effectiveBudgetDate(tx);
    return eff >= cycleStart && eff <= cycleEnd;
  }
  return true;
};

export const BUDGET_SCOPE_OPTIONS: { mode: BudgetScopeMode; label: string; hint: string }[] = [
  { mode: 'normal', label: 'Compter normalement', hint: 'Dans le cycle de sa date' },
  {
    mode: 'excluded',
    label: 'Hors budget',
    hint: 'Sortie du cycle et du bilan du mois (déduite uniquement du solde total du compte)',
  },
  { mode: 'previous_cycle', label: 'Compter dans le cycle précédent', hint: 'Ex. achat fait le 1er pour le mois d’avant' },
  { mode: 'next_cycle', label: 'Compter dans le cycle suivant', hint: 'Ex. dépense anticipée du mois prochain' },
];

const monthLabel = (iso: string) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString('fr-FR', { month: 'long', year: 'numeric' });

/** Libellé court affiché en badge (null si l'opération compte normalement) */
export const budgetScopeBadge = (tx: Transaction): string | null => {
  const mode = budgetScopeOf(tx);
  if (mode === 'excluded') return 'Hors budget';
  if (mode === 'normal' || !tx.budget_date) return null;
  return `Compté en ${monthLabel(tx.budget_date)}`;
};

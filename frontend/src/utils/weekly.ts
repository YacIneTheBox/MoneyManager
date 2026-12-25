import type { MealOriginType } from '../types';

const round2 = (v: number): number => Math.round((v + Number.EPSILON) * 100) / 100;

export function formatLocalIsoDate(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function parseLocalIso(isoDate: string): Date {
  const [y, m, d] = isoDate.slice(0, 10).split('-').map(Number);
  return new Date(y, m - 1, d);
}

/** Retourne le lundi (YYYY-MM-DD local) de la semaine ISO contenant isoDate (ou aujourd'hui). */
export function getMondayIso(isoDate?: string): string {
  const d = isoDate ? parseLocalIso(isoDate) : new Date();
  const offsetToMonday = (d.getDay() + 6) % 7;
  d.setDate(d.getDate() - offsetToMonday);
  return formatLocalIsoDate(d);
}

export function shiftWeekIso(mondayIso: string, deltaWeeks: number): string {
  const d = parseLocalIso(mondayIso);
  d.setDate(d.getDate() + deltaWeeks * 7);
  return formatLocalIsoDate(d);
}

export function formatWeekRangeFr(mondayIso: string): string {
  const start = parseLocalIso(mondayIso);
  const end = new Date(start);
  end.setDate(start.getDate() + 6);
  const startStr = start.toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' });
  const endStr = end.toLocaleDateString('fr-FR', { day: 'numeric', month: 'short', year: 'numeric' });
  return `${startStr} – ${endStr}`;
}

export function computeCascadeWeeklyBudget(
  monthlyEnvelope: number,
  fixedDeductions: number,
  mode: '4w' | 'real'
): { netMonthly: number; weeklyBudget: number; dailyBudget: number } {
  const netMonthly = round2(Math.max(0, (Number(monthlyEnvelope) || 0) - (Number(fixedDeductions) || 0)));
  const divisor = mode === '4w' ? 4 : 52 / 12;
  const weeklyBudget = round2(netMonthly / divisor);
  const dailyBudget = round2(weeklyBudget / 7);
  return { netMonthly, weeklyBudget, dailyBudget };
}

export interface StudentMealPreset {
  label: string;
  meal_name: string;
  meal_type: MealOriginType;
  estimated_cost: number;
  ingredients: string;
}

export const STUDENT_MEAL_PRESETS: StudentMealPreset[] = [
  { label: 'CROUS 1 €', meal_name: 'CROUS 1€', meal_type: 'crous', estimated_cost: 1.0, ingredients: '' },
  { label: 'CROUS 3,30 €', meal_name: 'CROUS 3,30€', meal_type: 'crous', estimated_cost: 3.3, ingredients: '' },
  { label: 'Thé & Biscuits', meal_name: 'Thé & Biscuits', meal_type: 'home', estimated_cost: 0.5, ingredients: 'thé, biscuits' },
  { label: 'Riz poulet', meal_name: 'Riz poulet', meal_type: 'home', estimated_cost: 2.2, ingredients: 'riz, poulet' },
  { label: 'Pâtes pesto', meal_name: 'Pâtes pesto', meal_type: 'home', estimated_cost: 1.5, ingredients: 'pâtes, pesto' },
  { label: 'Pommes de terre & œufs', meal_name: 'Pommes de terre & œufs', meal_type: 'home', estimated_cost: 1.6, ingredients: 'pommes de terre, œufs' },
  { label: 'Restes / Stock (0 €)', meal_name: 'Restes / Stock', meal_type: 'skip', estimated_cost: 0, ingredients: '' },
];

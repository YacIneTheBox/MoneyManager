import test from 'node:test';
import assert from 'node:assert/strict';

import { budgetScopeBadge, budgetScopeOf, isCountedInCycle } from '../components/transactions/budgetScope';
import { resolveApiBase } from '../services/api';
import { formatDayGroupLabel, formatEur, formatSignedTx, isIncomeCreditTx } from '../utils/format';
import { resolveEffectiveTheme } from '../utils/theme';
import { computeCascadeWeeklyBudget, getMondayIso, shiftWeekIso } from '../utils/weekly';
import type { Transaction } from '../types';

function makeTx(overrides: Partial<Transaction> = {}): Transaction {
  return {
    id: 1,
    date: '2026-11-15',
    raw_text: 'CARREFOUR 42.50',
    clean_merchant: 'Carrefour',
    amount: 42.5,
    category: 'Groceries',
    is_recurring: false,
    account_id: 1,
    exclude_from_budget: false,
    budget_date: null,
    tags: [],
    ...overrides,
  };
}

test('budgetScopeOf identifies normal, excluded, previous_cycle and next_cycle', () => {
  assert.equal(budgetScopeOf(makeTx()), 'normal');
  assert.equal(budgetScopeOf(makeTx({ exclude_from_budget: true })), 'excluded');
  assert.equal(budgetScopeOf(makeTx({ budget_date: '2026-10-31' })), 'previous_cycle');
  assert.equal(budgetScopeOf(makeTx({ budget_date: '2026-12-01' })), 'next_cycle');
});

test('budgetScopeBadge returns human-readable French badges', () => {
  assert.equal(budgetScopeBadge(makeTx()), null);
  assert.equal(budgetScopeBadge(makeTx({ exclude_from_budget: true })), 'Hors budget');
  assert.match(budgetScopeBadge(makeTx({ budget_date: '2026-10-31' })) ?? '', /octobre 2026/i);
  assert.match(budgetScopeBadge(makeTx({ budget_date: '2026-12-01' })) ?? '', /décembre 2026/i);
});

test('resolveApiBase supports web origin, Tauri default port and dynamic injected port', () => {
  assert.equal(resolveApiBase({ protocol: 'http:', hostname: 'localhost' }), '');
  assert.equal(resolveApiBase({ protocol: 'tauri:', hostname: 'localhost' }), 'http://127.0.0.1:8000');
  assert.equal(
    resolveApiBase({ protocol: 'https:', hostname: 'tauri.localhost' }, 41234),
    'http://127.0.0.1:41234'
  );
});

test('resolveEffectiveTheme handles light, dark, and system fallback', () => {
  assert.equal(resolveEffectiveTheme('light'), 'light');
  assert.equal(resolveEffectiveTheme('dark'), 'dark');
  assert.equal(resolveEffectiveTheme('system'), 'light');
});

test('formatEur, formatSignedTx and formatDayGroupLabel support privacy masking and French date groups', () => {
  assert.equal(formatEur(1234.5, true), '•••• €');
  assert.equal(formatSignedTx(19.9, true), '•••• €');
  assert.match(formatEur(42.5, false), /42,50\s€/);
  assert.match(formatSignedTx(12.3, false), /-12,30\s€/);
  assert.match(formatSignedTx(-25, false), /\+25,00\s€/);
  assert.equal(formatDayGroupLabel('2026-12-04', '2026-12-04'), "Aujourd'hui");
  assert.equal(formatDayGroupLabel('2026-12-03', '2026-12-04'), 'Hier');
  assert.equal(formatDayGroupLabel('2026-11-30', '2026-12-01'), 'Hier');
});

test('isIncomeCreditTx distinguishes incoming salary from purchase refunds', () => {
  assert.equal(isIncomeCreditTx({ amount: -200, clean_merchant: 'Salaire', raw_text: 'VIREMENT SALAIRE' }), true);
  assert.equal(isIncomeCreditTx({ amount: -45, clean_merchant: 'CAF', raw_text: 'ALLOCATION CAF' }), true);
  assert.equal(
    isIncomeCreditTx({ amount: -28.5, clean_merchant: 'Mutuelle', raw_text: 'REMBOURSEMENT MUTUELLE' }),
    false
  );
  assert.equal(isIncomeCreditTx({ amount: 45, clean_merchant: 'Salaire', raw_text: 'SORTIE' }), false);
});

test('isCountedInCycle excludes hors-budget rows and honors budget_date cycle shifts', () => {
  assert.equal(isCountedInCycle(makeTx({ date: '2026-11-15' }), '2026-11-01', '2026-11-30'), true);
  assert.equal(
    isCountedInCycle(makeTx({ date: '2026-11-15', exclude_from_budget: true }), '2026-11-01', '2026-11-30'),
    false
  );
  assert.equal(
    isCountedInCycle(makeTx({ date: '2026-11-15', budget_date: '2026-10-31' }), '2026-11-01', '2026-11-30'),
    false
  );
  assert.equal(
    isCountedInCycle(makeTx({ date: '2026-11-15', budget_date: '2026-10-31' }), '2026-10-01', '2026-10-31'),
    true
  );
  assert.equal(
    isCountedInCycle(makeTx({ date: '2026-10-30', budget_date: '2026-11-01' }), '2026-11-01', '2026-11-30'),
    true
  );
});

test('weekly helpers normalize Monday, shift weeks locally, and match Excel cascade math', () => {
  assert.equal(getMondayIso('2026-12-25'), '2026-12-21');
  assert.equal(getMondayIso('2026-12-27'), '2026-12-21');
  assert.equal(shiftWeekIso('2026-12-21', 1), '2026-12-28');
  assert.equal(shiftWeekIso('2026-12-21', -1), '2026-12-14');

  assert.deepEqual(computeCascadeWeeklyBudget(200, 56.41, '4w'), {
    netMonthly: 143.59,
    weeklyBudget: 35.9,
    dailyBudget: 5.13,
  });
  assert.deepEqual(computeCascadeWeeklyBudget(200, 56.41, 'real'), {
    netMonthly: 143.59,
    weeklyBudget: 33.14,
    dailyBudget: 4.73,
  });
});

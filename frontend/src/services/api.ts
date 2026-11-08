import {
  BalancePredictionResponse,
  BudgetCalculationRequest,
  BudgetCalculationResponse,
  BudgetSettings,
  BulkIngestionResponse,
  CalendarBudgetSyncResponse,
  CalendarEvent,
  FixedBill,
  IngestionPreviewResponse,
  MerchantRule,
  PreviewTransactionItem,
  PurchaseCheckResponse,
  SavingsGoal,
  StressTestResponse,
  Transaction,
  TransactionClassifiedResponse,
  VaultStatusResponse,
  VaultUnlockResponse,
} from '../types';

const VAULT_TOKEN_KEY = 'aura_vault_token';

function resolveApiBase(): string {
  if (typeof window === 'undefined') return '';
  const { protocol, hostname } = window.location;
  if (protocol === 'tauri:' || hostname === 'tauri.localhost') {
    return 'http://127.0.0.1:8000';
  }
  return '';
}

const API_BASE = resolveApiBase();

export function getVaultToken(): string | null {
  try {
    return sessionStorage.getItem(VAULT_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setVaultToken(token: string | null): void {
  try {
    if (token) {
      sessionStorage.setItem(VAULT_TOKEN_KEY, token);
    } else {
      sessionStorage.removeItem(VAULT_TOKEN_KEY);
    }
  } catch {
    // Ignore storage error
  }
}

async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers || {});
  const token = getVaultToken();
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  return fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
  });
}

async function handleResponse<T>(res: Response, skipLockRedirect = false): Promise<T> {
  if (!res.ok) {
    let errorDetail = `Erreur HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (typeof data.detail === 'string') {
        errorDetail = data.detail;
      } else if (Array.isArray(data.detail)) {
        errorDetail = data.detail
          .map((err: { loc?: string[]; msg?: string }) => `${(err.loc || []).slice(-1)[0] || 'champ'}: ${err.msg}`)
          .join(', ');
      } else if (data.message) {
        errorDetail = data.message;
      }
    } catch {
      // Ignorer
    }
    if (res.status === 401 && !skipLockRedirect && typeof window !== 'undefined') {
      setVaultToken(null);
      window.dispatchEvent(new CustomEvent('aura-vault-locked'));
    }
    throw new Error(errorDetail);
  }
  return res.json();
}

export const api = {
  // Authentification & Coffre-fort Aura Vault
  async getVaultStatus(): Promise<VaultStatusResponse> {
    const res = await apiFetch('/auth/status');
    return handleResponse<VaultStatusResponse>(res, true);
  },

  async setupVaultPassword(password: string): Promise<VaultUnlockResponse> {
    const res = await apiFetch('/auth/setup', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password }),
    });
    const data = await handleResponse<VaultUnlockResponse>(res, true);
    setVaultToken(data.token);
    return data;
  },

  async unlockVault(password: string): Promise<VaultUnlockResponse> {
    const res = await apiFetch('/auth/unlock', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password }),
    });
    const data = await handleResponse<VaultUnlockResponse>(res, true);
    setVaultToken(data.token);
    return data;
  },

  async lockVault(): Promise<{ status: string }> {
    const res = await apiFetch('/auth/lock', { method: 'POST' });
    setVaultToken(null);
    return handleResponse<{ status: string }>(res, true);
  },

  async changeVaultPassword(current_password: string, new_password: string): Promise<{ status: string }> {
    const res = await apiFetch('/auth/change-password', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ current_password, new_password }),
    });
    return handleResponse<{ status: string }>(res, true);
  },

  async disableVaultPassword(current_password: string): Promise<{ status: string }> {
    const res = await apiFetch('/auth/disable', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ current_password }),
    });
    const data = await handleResponse<{ status: string }>(res, true);
    setVaultToken(null);
    return data;
  },

  // Paramètres
  async getSettings(): Promise<BudgetSettings> {
    const res = await apiFetch('/settings');
    return handleResponse<BudgetSettings>(res);
  },

  async updateSettings(settings: BudgetSettings): Promise<BudgetSettings> {
    const res = await apiFetch('/settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(settings),
    });
    return handleResponse<BudgetSettings>(res);
  },

  // Calcul du budget & Synchro calendrier
  async calculateBudget(req: BudgetCalculationRequest): Promise<BudgetCalculationResponse> {
    const res = await apiFetch('/budget/calculate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    });
    return handleResponse<BudgetCalculationResponse>(res);
  },

  async syncCalendarBudget(req: BudgetCalculationRequest): Promise<CalendarBudgetSyncResponse> {
    const res = await apiFetch('/budget/sync-calendar', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    });
    return handleResponse<CalendarBudgetSyncResponse>(res);
  },

  // Transactions
  async getTransactions(year?: number, month?: number): Promise<Transaction[]> {
    const params = new URLSearchParams();
    if (year) params.append('year', year.toString());
    if (month) params.append('month', month.toString());
    const query = params.toString() ? `?${params.toString()}` : '';
    const res = await apiFetch(`/transactions${query}`);
    return handleResponse<Transaction[]>(res);
  },

  async classifyTransaction(raw_text: string, transaction_date?: string): Promise<TransactionClassifiedResponse> {
    const res = await apiFetch('/transactions/classify', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ raw_text, transaction_date }),
    });
    return handleResponse<TransactionClassifiedResponse>(res);
  },

  async updateTransaction(id: number, patch: Partial<Transaction>): Promise<Transaction> {
    const res = await apiFetch(`/transactions/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    });
    return handleResponse<Transaction>(res);
  },

  async deleteTransaction(id: number): Promise<{ status: string; id: number; new_bank_balance?: number }> {
    const res = await apiFetch(`/transactions/${id}`, {
      method: 'DELETE',
    });
    return handleResponse<{ status: string; id: number; new_bank_balance?: number }>(res);
  },

  // Ingestion Fichiers
  async previewIngestFile(file: File): Promise<IngestionPreviewResponse> {
    const formData = new FormData();
    formData.append('file', file);
    const res = await apiFetch('/transactions/ingest/preview', {
      method: 'POST',
      body: formData,
    });
    return handleResponse<IngestionPreviewResponse>(res);
  },

  async confirmIngest(
    source_type: 'csv' | 'pdf' | 'image',
    items: PreviewTransactionItem[]
  ): Promise<BulkIngestionResponse> {
    const res = await apiFetch('/transactions/ingest/confirm', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ source_type, items }),
    });
    return handleResponse<BulkIngestionResponse>(res);
  },

  // Simulations
  async checkPurchase(item_name: string, amount?: number, current_day?: number): Promise<PurchaseCheckResponse> {
    const res = await apiFetch('/budget/purchase-check', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ item_name, amount, current_day }),
    });
    return handleResponse<PurchaseCheckResponse>(res);
  },

  async runStressTest(payload: {
    scenario_name?: string;
    unexpected_expense?: number;
    fixed_bills_delta?: number;
    income_delta?: number;
    horizon_days?: number;
    current_day?: number;
  }): Promise<StressTestResponse> {
    const res = await apiFetch('/budget/stress-test', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    return handleResponse<StressTestResponse>(res);
  },

  async predictBalance(payload: {
    current_bank_balance: number;
    target_date: string;
    monthly_income: number;
    savings_target_percent: number;
    fixed_bills: number;
    payday_day: number;
    current_day?: number;
  }): Promise<BalancePredictionResponse> {
    const res = await apiFetch('/budget/predict-balance', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    return handleResponse<BalancePredictionResponse>(res);
  },

  // Calendrier
  async getCalendarEvents(year?: number, month?: number): Promise<CalendarEvent[]> {
    const params = new URLSearchParams();
    if (year) params.append('year', year.toString());
    if (month) params.append('month', month.toString());
    const query = params.toString() ? `?${params.toString()}` : '';
    const res = await apiFetch(`/calendar/events${query}`);
    return handleResponse<CalendarEvent[]>(res);
  },

  async createCalendarEvent(title: string, date: string, estimated_cost?: number): Promise<CalendarEvent> {
    const res = await apiFetch('/calendar/events', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title, date, estimated_cost }),
    });
    return handleResponse<CalendarEvent>(res);
  },

  async updateCalendarEvent(id: number, patch: Partial<CalendarEvent>): Promise<CalendarEvent> {
    const res = await apiFetch(`/calendar/events/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    });
    return handleResponse<CalendarEvent>(res);
  },

  async deleteCalendarEvent(id: number): Promise<{ status: string; id: number }> {
    const res = await apiFetch(`/calendar/events/${id}`, {
      method: 'DELETE',
    });
    return handleResponse<{ status: string; id: number }>(res);
  },

  async updateEventCost(title: string, estimated_cost: number): Promise<{ title: string; estimated_cost: number }> {
    const res = await apiFetch('/events/cost', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title, estimated_cost }),
    });
    return handleResponse<{ title: string; estimated_cost: number }>(res);
  },

  // Charges Fixes
  async getFixedBills(): Promise<FixedBill[]> {
    const res = await apiFetch('/fixed-bills');
    return handleResponse<FixedBill[]>(res);
  },

  async createFixedBill(bill: { name: string; amount: number; category: string; is_active?: boolean }): Promise<FixedBill> {
    const res = await apiFetch('/fixed-bills', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(bill),
    });
    return handleResponse<FixedBill>(res);
  },

  async updateFixedBill(id: number, patch: Partial<FixedBill>): Promise<FixedBill> {
    const res = await apiFetch(`/fixed-bills/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    });
    return handleResponse<FixedBill>(res);
  },

  async deleteFixedBill(id: number): Promise<{ status: string; id: number; fixed_bills_total?: number }> {
    const res = await apiFetch(`/fixed-bills/${id}`, {
      method: 'DELETE',
    });
    return handleResponse<{ status: string; id: number; fixed_bills_total?: number }>(res);
  },

  // Tirelires / Objectifs d'Épargne
  async getSavingsGoals(): Promise<SavingsGoal[]> {
    const res = await apiFetch('/savings-goals');
    return handleResponse<SavingsGoal[]>(res);
  },

  async createSavingsGoal(goal: { name: string; target_amount: number; current_saved?: number }): Promise<SavingsGoal> {
    const res = await apiFetch('/savings-goals', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(goal),
    });
    return handleResponse<SavingsGoal>(res);
  },

  async updateSavingsGoal(id: number, patch: Partial<SavingsGoal>): Promise<SavingsGoal> {
    const res = await apiFetch(`/savings-goals/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    });
    return handleResponse<SavingsGoal>(res);
  },

  async deleteSavingsGoal(id: number): Promise<{ status: string; id: number }> {
    const res = await apiFetch(`/savings-goals/${id}`, {
      method: 'DELETE',
    });
    return handleResponse<{ status: string; id: number }>(res);
  },

  // Règles Marchands
  async getMerchantRules(): Promise<MerchantRule[]> {
    const res = await apiFetch('/merchant-rules');
    return handleResponse<MerchantRule[]>(res);
  },

  async upsertMerchantRule(rule: {
    merchant_key: string;
    clean_merchant: string;
    category: string;
    is_recurring: boolean;
  }): Promise<MerchantRule> {
    const res = await apiFetch('/merchant-rules', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(rule),
    });
    return handleResponse<MerchantRule>(res);
  },

  async deleteMerchantRule(id: number): Promise<{ status: string; id: number }> {
    const res = await apiFetch(`/merchant-rules/${id}`, {
      method: 'DELETE',
    });
    return handleResponse<{ status: string; id: number }>(res);
  },
};

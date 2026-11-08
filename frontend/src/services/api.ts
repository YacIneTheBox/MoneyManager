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
} from '../types';

const API_BASE = '';

async function handleResponse<T>(res: Response): Promise<T> {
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
    throw new Error(errorDetail);
  }
  return res.json();
}

export const api = {
  // Paramètres
  async getSettings(): Promise<BudgetSettings> {
    const res = await fetch(`${API_BASE}/settings`);
    return handleResponse<BudgetSettings>(res);
  },

  async updateSettings(settings: BudgetSettings): Promise<BudgetSettings> {
    const res = await fetch(`${API_BASE}/settings`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(settings),
    });
    return handleResponse<BudgetSettings>(res);
  },

  // Calcul du budget & Synchro calendrier
  async calculateBudget(req: BudgetCalculationRequest): Promise<BudgetCalculationResponse> {
    const res = await fetch(`${API_BASE}/budget/calculate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    });
    return handleResponse<BudgetCalculationResponse>(res);
  },

  async syncCalendarBudget(req: BudgetCalculationRequest): Promise<CalendarBudgetSyncResponse> {
    const res = await fetch(`${API_BASE}/budget/sync-calendar`, {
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
    const res = await fetch(`${API_BASE}/transactions${query}`);
    return handleResponse<Transaction[]>(res);
  },

  async classifyTransaction(raw_text: string, transaction_date?: string): Promise<TransactionClassifiedResponse> {
    const res = await fetch(`${API_BASE}/transactions/classify`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ raw_text, transaction_date }),
    });
    return handleResponse<TransactionClassifiedResponse>(res);
  },

  async updateTransaction(id: number, patch: Partial<Transaction>): Promise<Transaction> {
    const res = await fetch(`${API_BASE}/transactions/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    });
    return handleResponse<Transaction>(res);
  },

  async deleteTransaction(id: number): Promise<{ status: string; id: number; new_bank_balance?: number }> {
    const res = await fetch(`${API_BASE}/transactions/${id}`, {
      method: 'DELETE',
    });
    return handleResponse<{ status: string; id: number; new_bank_balance?: number }>(res);
  },

  // Ingestion Fichiers
  async previewIngestFile(file: File): Promise<IngestionPreviewResponse> {
    const formData = new FormData();
    formData.append('file', file);
    const res = await fetch(`${API_BASE}/transactions/ingest/preview`, {
      method: 'POST',
      body: formData,
    });
    return handleResponse<IngestionPreviewResponse>(res);
  },

  async confirmIngest(
    source_type: 'csv' | 'pdf' | 'image',
    items: PreviewTransactionItem[]
  ): Promise<BulkIngestionResponse> {
    const res = await fetch(`${API_BASE}/transactions/ingest/confirm`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ source_type, items }),
    });
    return handleResponse<BulkIngestionResponse>(res);
  },

  // Simulations
  async checkPurchase(item_name: string, amount?: number, current_day?: number): Promise<PurchaseCheckResponse> {
    const res = await fetch(`${API_BASE}/budget/purchase-check`, {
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
    const res = await fetch(`${API_BASE}/budget/stress-test`, {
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
    const res = await fetch(`${API_BASE}/budget/predict-balance`, {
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
    const res = await fetch(`${API_BASE}/calendar/events${query}`);
    return handleResponse<CalendarEvent[]>(res);
  },

  async createCalendarEvent(title: string, date: string, estimated_cost?: number): Promise<CalendarEvent> {
    const res = await fetch(`${API_BASE}/calendar/events`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title, date, estimated_cost }),
    });
    return handleResponse<CalendarEvent>(res);
  },

  async updateCalendarEvent(id: number, patch: Partial<CalendarEvent>): Promise<CalendarEvent> {
    const res = await fetch(`${API_BASE}/calendar/events/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    });
    return handleResponse<CalendarEvent>(res);
  },

  async deleteCalendarEvent(id: number): Promise<{ status: string; id: number }> {
    const res = await fetch(`${API_BASE}/calendar/events/${id}`, {
      method: 'DELETE',
    });
    return handleResponse<{ status: string; id: number }>(res);
  },

  async updateEventCost(title: string, estimated_cost: number): Promise<{ title: string; estimated_cost: number }> {
    const res = await fetch(`${API_BASE}/events/cost`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title, estimated_cost }),
    });
    return handleResponse<{ title: string; estimated_cost: number }>(res);
  },

  // Charges Fixes
  async getFixedBills(): Promise<FixedBill[]> {
    const res = await fetch(`${API_BASE}/fixed-bills`);
    return handleResponse<FixedBill[]>(res);
  },

  async createFixedBill(bill: { name: string; amount: number; category: string; is_active?: boolean }): Promise<FixedBill> {
    const res = await fetch(`${API_BASE}/fixed-bills`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(bill),
    });
    return handleResponse<FixedBill>(res);
  },

  async updateFixedBill(id: number, patch: Partial<FixedBill>): Promise<FixedBill> {
    const res = await fetch(`${API_BASE}/fixed-bills/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    });
    return handleResponse<FixedBill>(res);
  },

  async deleteFixedBill(id: number): Promise<{ status: string; id: number; fixed_bills_total?: number }> {
    const res = await fetch(`${API_BASE}/fixed-bills/${id}`, {
      method: 'DELETE',
    });
    return handleResponse<{ status: string; id: number; fixed_bills_total?: number }>(res);
  },

  // Tirelires / Objectifs d'Épargne
  async getSavingsGoals(): Promise<SavingsGoal[]> {
    const res = await fetch(`${API_BASE}/savings-goals`);
    return handleResponse<SavingsGoal[]>(res);
  },

  async createSavingsGoal(goal: { name: string; target_amount: number; current_saved?: number }): Promise<SavingsGoal> {
    const res = await fetch(`${API_BASE}/savings-goals`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(goal),
    });
    return handleResponse<SavingsGoal>(res);
  },

  async updateSavingsGoal(id: number, patch: Partial<SavingsGoal>): Promise<SavingsGoal> {
    const res = await fetch(`${API_BASE}/savings-goals/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    });
    return handleResponse<SavingsGoal>(res);
  },

  async deleteSavingsGoal(id: number): Promise<{ status: string; id: number }> {
    const res = await fetch(`${API_BASE}/savings-goals/${id}`, {
      method: 'DELETE',
    });
    return handleResponse<{ status: string; id: number }>(res);
  },

  // Règles Marchands
  async getMerchantRules(): Promise<MerchantRule[]> {
    const res = await fetch(`${API_BASE}/merchant-rules`);
    return handleResponse<MerchantRule[]>(res);
  },

  async upsertMerchantRule(rule: {
    merchant_key: string;
    clean_merchant: string;
    category: string;
    is_recurring: boolean;
  }): Promise<MerchantRule> {
    const res = await fetch(`${API_BASE}/merchant-rules`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(rule),
    });
    return handleResponse<MerchantRule>(res);
  },

  async deleteMerchantRule(id: number): Promise<{ status: string; id: number }> {
    const res = await fetch(`${API_BASE}/merchant-rules/${id}`, {
      method: 'DELETE',
    });
    return handleResponse<{ status: string; id: number }>(res);
  },
};

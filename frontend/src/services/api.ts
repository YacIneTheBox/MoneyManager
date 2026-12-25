import {
  BankCallbackCompleteResponse,
  BankConfig,
  BankConfigTestResponse,
  BankConnection,
  BankInstitution,
  IngestionSourceType,
  AdvanceSettleResponse,
  AssistantAnswer,
  AssistantConversationContext,
  BackupRestoreResponse,
  BalanceHistory,
  BankSyncProgress,
  BudgetInsightsResponse,
  BudgetScopeMode,
  BankSyncResult,
  CategoryBudget,
  CategoryType,
  CycleRecapResponse,
  DemoSeedResponse,
  EncryptedBackupBundle,
  EncryptionKeyInfo,
  OnboardingCompletePayload,
  OnboardingStatus,
  Profile,
  ProfilesListResponse,
  TransactionBulkActionRequest,
  TransactionBulkActionResponse,
  TransactionSplitResponse,
  Account,
  AccountCreate,
  AccountTransfer,
  AccountUpdate,
  NetWorthSummary,
  AIConfig,
  AIConfigUpdate,
  AITestResponse,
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
  MealOriginType,
  MealPlanEntry,
  MealSlotType,
  WeeklyBudget,
  WeeklyBudgetScope,
  WeeklyOverviewResponse,
  WeeklyShoppingCheckoutResponse,
  WeeklyShoppingItem,
} from '../types';

const VAULT_TOKEN_KEY = 'aura_vault_token';
const ACTIVE_PROFILE_KEY = 'aura_active_profile_id';

declare global {
  interface Window {
    __AURA_API_PORT__?: number;
  }
}

export function resolveApiBase(loc?: { protocol: string; hostname: string }, injectedPort?: number): string {
  const locationObj = loc ?? (typeof window !== 'undefined' ? window.location : undefined);
  if (!locationObj) return '';
  const { protocol, hostname } = locationObj;
  if (protocol === 'tauri:' || hostname === 'tauri.localhost') {
    const port = injectedPort ?? (typeof window !== 'undefined' ? window.__AURA_API_PORT__ : undefined) ?? 8000;
    return `http://127.0.0.1:${port}`;
  }
  return '';
}

function getApiBase(): string {
  return resolveApiBase();
}

export function getActiveProfileId(): string | null {
  try {
    return localStorage.getItem(ACTIVE_PROFILE_KEY);
  } catch {
    return null;
  }
}

export function setActiveProfileId(profileId: string | null): void {
  try {
    if (profileId) {
      localStorage.setItem(ACTIVE_PROFILE_KEY, profileId);
    } else {
      localStorage.removeItem(ACTIVE_PROFILE_KEY);
    }
  } catch {
    // Ignore storage error
  }
}

function vaultTokenStorageKey(profileId?: string | null): string {
  const pid = profileId ?? getActiveProfileId() ?? 'default';
  return `${VAULT_TOKEN_KEY}_${pid}`;
}

export function getVaultToken(profileId?: string | null): string | null {
  try {
    const pid = profileId ?? getActiveProfileId() ?? 'default';
    return sessionStorage.getItem(vaultTokenStorageKey(pid)) ?? (pid === 'default' ? sessionStorage.getItem(VAULT_TOKEN_KEY) : null);
  } catch {
    return null;
  }
}

export function setVaultToken(token: string | null, profileId?: string | null): void {
  try {
    const pid = profileId ?? getActiveProfileId() ?? 'default';
    const key = vaultTokenStorageKey(pid);
    if (token) {
      sessionStorage.setItem(key, token);
      if (pid === 'default') sessionStorage.setItem(VAULT_TOKEN_KEY, token);
    } else {
      sessionStorage.removeItem(key);
      if (pid === 'default') sessionStorage.removeItem(VAULT_TOKEN_KEY);
    }
  } catch {
    // Ignore storage error
  }
}

// Délai maximal d'une requête : sans lui, un serveur figé laisse les indicateurs de
// synchronisation tourner indéfiniment. Les opérations qui sollicitent l'IA ou la banque
// (classification opération par opération) disposent d'un délai beaucoup plus long.
const DEFAULT_TIMEOUT_MS = 30_000;
const SLOW_TIMEOUT_MS = 10 * 60_000;
const SLOW_PATHS = ['/transactions/ingest', '/transactions/classify', '/budget/sync-calendar', '/bank/', '/ai/test', '/assistant/'];

async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers || {});
  const activeProfileId = getActiveProfileId();
  if (activeProfileId && !headers.has('X-Profile-Id')) {
    headers.set('X-Profile-Id', activeProfileId);
  }
  const token = getVaultToken(activeProfileId);
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  const timeoutMs = SLOW_PATHS.some((p) => path.startsWith(p)) ? SLOW_TIMEOUT_MS : DEFAULT_TIMEOUT_MS;
  try {
    return await fetch(`${getApiBase()}${path}`, {
      ...init,
      headers,
      signal: init.signal ?? AbortSignal.timeout(timeoutMs),
    });
  } catch (err) {
    if (err instanceof DOMException && (err.name === 'TimeoutError' || err.name === 'AbortError')) {
      throw new Error("Le moteur Aura ne répond pas. Relancez l'application si le problème persiste.");
    }
    if (err instanceof TypeError) {
      throw new Error("Impossible de joindre le moteur Aura (serveur arrêté ?).");
    }
    throw err;
  }
}

/**
 * Attend que le moteur réponde sur /health. Au lancement de l'application desktop, la fenêtre
 * est prête avant le sidecar (décompression PyInstaller + migrations) : sans cette attente, la
 * première requête échoue et l'interface s'affiche vide sans proposer le déverrouillage.
 */
export async function waitForEngine(maxWaitMs = 45_000): Promise<boolean> {
  const deadline = Date.now() + maxWaitMs;
  while (Date.now() < deadline) {
    try {
      const res = await fetch(`${getApiBase()}/health`, { signal: AbortSignal.timeout(2_000) });
      if (res.ok) return true;
    } catch {
      // moteur pas encore démarré
    }
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
  return false;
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
  // Profils totalement isolés (1 base SQLCipher par profil)
  async getProfiles(): Promise<ProfilesListResponse> {
    const res = await apiFetch('/profiles');
    return handleResponse<ProfilesListResponse>(res, true);
  },

  async createProfile(name: string, activate = true): Promise<ProfilesListResponse> {
    const res = await apiFetch('/profiles', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, activate }),
    });
    return handleResponse<ProfilesListResponse>(res);
  },

  async renameProfile(profileId: string, name: string): Promise<Profile> {
    const res = await apiFetch(`/profiles/${encodeURIComponent(profileId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name }),
    });
    return handleResponse<Profile>(res);
  },

  async activateProfile(profileId: string): Promise<ProfilesListResponse> {
    const res = await apiFetch(`/profiles/${encodeURIComponent(profileId)}/activate`, {
      method: 'POST',
    });
    return handleResponse<ProfilesListResponse>(res, true);
  },

  async deleteProfile(profileId: string): Promise<{ deleted_id: string; active_profile_id: string }> {
    const res = await apiFetch(`/profiles/${encodeURIComponent(profileId)}`, {
      method: 'DELETE',
    });
    return handleResponse<{ deleted_id: string; active_profile_id: string }>(res);
  },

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

  async classifyTransaction(
    raw_text: string,
    transaction_date?: string,
    account_id?: number | null,
    is_refund = false
  ): Promise<TransactionClassifiedResponse> {
    const res = await apiFetch('/transactions/classify', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        raw_text,
        transaction_date,
        account_id: account_id ?? null,
        is_refund,
      }),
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

  async setTransactionBudgetScope(id: number, mode: BudgetScopeMode): Promise<Transaction> {
    const res = await apiFetch(`/transactions/${id}/budget-scope`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode }),
    });
    return handleResponse<Transaction>(res);
  },

  async deleteTransaction(id: number): Promise<{ status: string; id: number; new_bank_balance?: number }> {
    const res = await apiFetch(`/transactions/${id}`, {
      method: 'DELETE',
    });
    return handleResponse<{ status: string; id: number; new_bank_balance?: number }>(res);
  },

  // Ingestion Fichiers & Texte copié
  async previewIngestFile(file: File): Promise<IngestionPreviewResponse> {
    const formData = new FormData();
    formData.append('file', file);
    const res = await apiFetch('/transactions/ingest/preview', {
      method: 'POST',
      body: formData,
    });
    return handleResponse<IngestionPreviewResponse>(res);
  },

  async previewIngestText(text: string): Promise<IngestionPreviewResponse> {
    const res = await apiFetch('/transactions/ingest/preview-text', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
    });
    return handleResponse<IngestionPreviewResponse>(res);
  },

  async confirmIngest(
    source_type: IngestionSourceType,
    items: PreviewTransactionItem[],
    account_id?: number | null
  ): Promise<BulkIngestionResponse> {
    const res = await apiFetch('/transactions/ingest/confirm', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ source_type, items, account_id: account_id ?? null }),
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

  // Comptes multiples & patrimoine
  async getAccounts(includeArchived = false): Promise<Account[]> {
    const res = await apiFetch(`/accounts${includeArchived ? '?include_archived=true' : ''}`);
    return handleResponse<Account[]>(res);
  },

  async createAccount(account: AccountCreate): Promise<Account> {
    const res = await apiFetch('/accounts', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(account),
    });
    return handleResponse<Account>(res);
  },

  async updateAccount(id: number, patch: AccountUpdate): Promise<Account> {
    const res = await apiFetch(`/accounts/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    });
    return handleResponse<Account>(res);
  },

  async deleteAccount(id: number): Promise<{ status: 'deleted' | 'archived'; id: number }> {
    const res = await apiFetch(`/accounts/${id}`, { method: 'DELETE' });
    return handleResponse<{ status: 'deleted' | 'archived'; id: number }>(res);
  },

  async getNetWorth(): Promise<NetWorthSummary> {
    const res = await apiFetch('/accounts/summary');
    return handleResponse<NetWorthSummary>(res);
  },

  async getTransfers(): Promise<AccountTransfer[]> {
    const res = await apiFetch('/accounts/transfers');
    return handleResponse<AccountTransfer[]>(res);
  },

  async createTransfer(transfer: {
    from_account_id: number;
    to_account_id: number;
    amount: number;
    date?: string;
    label?: string;
  }): Promise<AccountTransfer> {
    const res = await apiFetch('/accounts/transfers', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(transfer),
    });
    return handleResponse<AccountTransfer>(res);
  },

  async deleteTransfer(id: number): Promise<{ status: string; id: number }> {
    const res = await apiFetch(`/accounts/transfers/${id}`, { method: 'DELETE' });
    return handleResponse<{ status: string; id: number }>(res);
  },

  async mergeAccount(sourceId: number, targetId: number): Promise<Account> {
    const res = await apiFetch(`/accounts/${sourceId}/merge-into/${targetId}`, { method: 'POST' });
    return handleResponse<Account>(res);
  },

  // Synchronisation bancaire Open Banking (Enable Banking)
  async getBankConfig(): Promise<BankConfig> {
    const res = await apiFetch('/bank/config');
    return handleResponse<BankConfig>(res);
  },

  async updateBankConfig(config: {
    app_id?: string;
    private_key?: string;
    redirect_url?: string;
    include_pending?: boolean;
  }): Promise<BankConfig> {
    const res = await apiFetch('/bank/config', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(config),
    });
    return handleResponse<BankConfig>(res);
  },

  async testBankConfig(country = 'FR'): Promise<BankConfigTestResponse> {
    const res = await apiFetch('/bank/config/test', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ country }),
    });
    return handleResponse<BankConfigTestResponse>(res);
  },

  async getBankInstitutions(country: string): Promise<BankInstitution[]> {
    const res = await apiFetch(`/bank/institutions?country=${encodeURIComponent(country)}`);
    return handleResponse<BankInstitution[]>(res);
  },

  async getBankConnections(): Promise<BankConnection[]> {
    const res = await apiFetch('/bank/connections');
    return handleResponse<BankConnection[]>(res);
  },

  async connectBank(aspsp_name: string, country: string): Promise<{ connection_id: number; auth_url: string; opened_in_browser: boolean }> {
    const res = await apiFetch('/bank/connections', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ aspsp_name, country, open_browser: true }),
    });
    return handleResponse<{ connection_id: number; auth_url: string; opened_in_browser: boolean }>(res);
  },

  async openBankAuthBrowser(connectionId: number): Promise<{ opened: boolean; auth_url: string }> {
    const res = await apiFetch(`/bank/connections/${connectionId}/open-browser`, {
      method: 'POST',
    });
    return handleResponse<{ opened: boolean; auth_url: string }>(res);
  },

  async completeBankCallback(
    callback_url_or_code: string,
    connection_id?: number | null
  ): Promise<BankCallbackCompleteResponse> {
    const res = await apiFetch('/bank/callback/complete', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        callback_url_or_code,
        ...(connection_id != null ? { connection_id } : {}),
      }),
    });
    return handleResponse<BankCallbackCompleteResponse>(res);
  },


  /** Pose une question en langage naturel à l'assistant (avec contexte multi-tour optionnel) */
  async askAssistant(
    question: string,
    context?: AssistantConversationContext | null
  ): Promise<AssistantAnswer> {
    const res = await apiFetch('/assistant/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question, ...(context ? { context } : {}) }),
    });
    return handleResponse<AssistantAnswer>(res);
  },

  async getBudgetInsights(): Promise<BudgetInsightsResponse> {
    const res = await apiFetch('/budget/insights');
    return handleResponse<BudgetInsightsResponse>(res);
  },

  async bulkUpdateTransactions(
    payload: TransactionBulkActionRequest
  ): Promise<TransactionBulkActionResponse> {
    const res = await apiFetch('/transactions/bulk', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    return handleResponse<TransactionBulkActionResponse>(res);
  },

  async getEncryptionKeyInfo(): Promise<EncryptionKeyInfo> {
    const res = await apiFetch('/backup/key-info');
    return handleResponse<EncryptionKeyInfo>(res);
  },

  async exportTransactionsCsv(): Promise<Blob> {
    const res = await apiFetch('/backup/export/csv');
    if (!res.ok) {
      throw new Error('Impossible de générer le fichier CSV.');
    }
    return res.blob();
  },

  async exportJsonBackup(): Promise<Record<string, unknown>> {
    const res = await apiFetch('/backup/export/json');
    return handleResponse<Record<string, unknown>>(res);
  },

  async exportEncryptedBackup(password: string): Promise<EncryptedBackupBundle> {
    const res = await apiFetch('/backup/export/encrypted', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password }),
    });
    return handleResponse<EncryptedBackupBundle>(res);
  },

  async restoreEncryptedBackup(
    password: string,
    bundle: Record<string, unknown>
  ): Promise<BackupRestoreResponse> {
    const res = await apiFetch('/backup/restore/encrypted', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password, bundle }),
    });
    return handleResponse<BackupRestoreResponse>(res);
  },

  async getBalanceHistory(): Promise<BalanceHistory> {
    const res = await apiFetch('/accounts/balance-history');
    return handleResponse<BalanceHistory>(res);
  },

  async startBankSync(id: number): Promise<BankSyncProgress> {
    const res = await apiFetch(`/bank/connections/${id}/sync/start`, { method: 'POST' });
    return handleResponse<BankSyncProgress>(res);
  },

  async getBankSyncProgress(): Promise<BankSyncProgress[]> {
    const res = await apiFetch('/bank/sync/progress');
    return handleResponse<BankSyncProgress[]>(res);
  },

  async syncAllBanks(): Promise<BankSyncResult[]> {
    const res = await apiFetch('/bank/sync-all', { method: 'POST' });
    return handleResponse<BankSyncResult[]>(res);
  },

  async disconnectBank(id: number): Promise<{ status: string; id: number }> {
    const res = await apiFetch(`/bank/connections/${id}`, { method: 'DELETE' });
    return handleResponse<{ status: string; id: number }>(res);
  },

  // Fournisseur IA (Ollama local ou cloud compatible OpenAI)
  async getAIConfig(): Promise<AIConfig> {
    const res = await apiFetch('/ai/config');
    return handleResponse<AIConfig>(res);
  },

  async updateAIConfig(config: AIConfigUpdate): Promise<AIConfig> {
    const res = await apiFetch('/ai/config', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(config),
    });
    return handleResponse<AIConfig>(res);
  },

  async listAIModels(): Promise<string[]> {
    const res = await apiFetch('/ai/models');
    return handleResponse<string[]>(res);
  },

  async testAIProvider(): Promise<AITestResponse> {
    const res = await apiFetch('/ai/test', { method: 'POST' });
    return handleResponse<AITestResponse>(res);
  },

  // Onboarding & Mode Démo
  async getOnboardingStatus(): Promise<OnboardingStatus> {
    const res = await apiFetch('/onboarding/status');
    return handleResponse<OnboardingStatus>(res);
  },

  async completeOnboarding(payload: OnboardingCompletePayload): Promise<BudgetSettings> {
    const res = await apiFetch('/onboarding/complete', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    return handleResponse<BudgetSettings>(res);
  },

  async skipOnboarding(): Promise<{ status: string; onboarding_completed: boolean }> {
    const res = await apiFetch('/onboarding/skip', { method: 'POST' });
    return handleResponse<{ status: string; onboarding_completed: boolean }>(res);
  },

  async seedDemoData(): Promise<DemoSeedResponse> {
    const res = await apiFetch('/onboarding/demo', { method: 'POST' });
    return handleResponse<DemoSeedResponse>(res);
  },

  // Plafonds d'enveloppes par catégorie
  async getCategoryBudgets(): Promise<CategoryBudget[]> {
    const res = await apiFetch('/category-budgets');
    return handleResponse<CategoryBudget[]>(res);
  },

  async upsertCategoryBudget(category: CategoryType, monthly_limit: number): Promise<CategoryBudget> {
    const res = await apiFetch('/category-budgets', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ category, monthly_limit }),
    });
    return handleResponse<CategoryBudget>(res);
  },

  async deleteCategoryBudget(category: string): Promise<{ status: string; category: string }> {
    const res = await apiFetch(`/category-budgets/${encodeURIComponent(category)}`, { method: 'DELETE' });
    return handleResponse<{ status: string; category: string }>(res);
  },

  // Dépenses partagées & avances de frais
  async splitTransaction(
    txId: number,
    payload: { my_share: number; person_or_note?: string }
  ): Promise<TransactionSplitResponse> {
    const res = await apiFetch(`/transactions/${txId}/split`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    return handleResponse<TransactionSplitResponse>(res);
  },

  async settleAdvance(txId: number): Promise<AdvanceSettleResponse> {
    const res = await apiFetch(`/transactions/${txId}/settle-advance`, { method: 'POST' });
    return handleResponse<AdvanceSettleResponse>(res);
  },

  // Bilan de fin de cycle (« Aura Replay / Wrapped »)
  async getCycleRecap(offset = 0): Promise<CycleRecapResponse> {
    const res = await apiFetch(`/budget/cycle-recap?offset=${offset}`);
    return handleResponse<CycleRecapResponse>(res);
  },

  // Budgets hebdomadaires, menus de la semaine & liste de courses
  async getWeeklyOverview(weekStart?: string): Promise<WeeklyOverviewResponse> {
    const qs = weekStart ? `?week_start=${encodeURIComponent(weekStart)}` : '';
    const res = await apiFetch(`/weekly/overview${qs}`);
    return handleResponse<WeeklyOverviewResponse>(res);
  },

  async getWeeklyBudgets(weekStart?: string): Promise<WeeklyBudget[]> {
    const qs = weekStart ? `?week_start=${encodeURIComponent(weekStart)}` : '';
    const res = await apiFetch(`/weekly/budgets${qs}`);
    return handleResponse<WeeklyBudget[]>(res);
  },

  async createWeeklyBudget(payload: {
    name: string;
    category: WeeklyBudgetScope;
    weekly_limit: number;
    is_active?: boolean;
  }): Promise<WeeklyBudget> {
    const res = await apiFetch('/weekly/budgets', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    return handleResponse<WeeklyBudget>(res);
  },

  async updateWeeklyBudget(
    id: number,
    patch: Partial<{ name: string; category: WeeklyBudgetScope; weekly_limit: number; is_active: boolean }>
  ): Promise<WeeklyBudget> {
    const res = await apiFetch(`/weekly/budgets/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    });
    return handleResponse<WeeklyBudget>(res);
  },

  async deleteWeeklyBudget(id: number): Promise<{ status: string; id: number }> {
    const res = await apiFetch(`/weekly/budgets/${id}`, { method: 'DELETE' });
    return handleResponse<{ status: string; id: number }>(res);
  },

  async upsertWeeklyMeal(payload: {
    week_start: string;
    day_of_week: number;
    slot: MealSlotType;
    meal_name: string;
    meal_type: MealOriginType;
    estimated_cost: number;
    ingredients?: string | null;
    is_prepared?: boolean;
  }): Promise<MealPlanEntry> {
    const res = await apiFetch('/weekly/meals', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    return handleResponse<MealPlanEntry>(res);
  },

  async deleteWeeklyMeal(id: number): Promise<{ status: string; id: number }> {
    const res = await apiFetch(`/weekly/meals/${id}`, { method: 'DELETE' });
    return handleResponse<{ status: string; id: number }>(res);
  },

  async copyPreviousWeekMeals(
    weekStart: string,
    overwrite = false
  ): Promise<{ copied_count: number; week_start: string }> {
    const res = await apiFetch('/weekly/meals/copy-previous', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ week_start: weekStart, overwrite }),
    });
    return handleResponse<{ copied_count: number; week_start: string }>(res);
  },

  async seedExcelWeeklyTemplate(
    weekStart: string
  ): Promise<{ seeded_meals: number; seeded_budget: boolean; week_start: string }> {
    const res = await apiFetch('/weekly/meals/seed-excel-template', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ week_start: weekStart }),
    });
    return handleResponse<{ seeded_meals: number; seeded_budget: boolean; week_start: string }>(res);
  },

  async createWeeklyShoppingItem(payload: {
    week_start: string;
    name: string;
    quantity?: string | null;
    estimated_price?: number;
    is_checked?: boolean;
    source_meal?: string | null;
  }): Promise<WeeklyShoppingItem> {
    const res = await apiFetch('/weekly/shopping', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    return handleResponse<WeeklyShoppingItem>(res);
  },

  async updateWeeklyShoppingItem(
    id: number,
    patch: Partial<{ name: string; quantity: string | null; estimated_price: number; is_checked: boolean }>
  ): Promise<WeeklyShoppingItem> {
    const res = await apiFetch(`/weekly/shopping/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    });
    return handleResponse<WeeklyShoppingItem>(res);
  },

  async deleteWeeklyShoppingItem(id: number): Promise<{ status: string; id: number }> {
    const res = await apiFetch(`/weekly/shopping/${id}`, { method: 'DELETE' });
    return handleResponse<{ status: string; id: number }>(res);
  },

  async generateShoppingFromMeals(
    weekStart: string
  ): Promise<{ added_count: number; items: WeeklyShoppingItem[] }> {
    const res = await apiFetch('/weekly/shopping/from-meals', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ week_start: weekStart }),
    });
    return handleResponse<{ added_count: number; items: WeeklyShoppingItem[] }>(res);
  },

  async checkoutWeeklyShopping(payload: {
    week_start: string;
    merchant?: string;
    amount?: number;
    only_checked?: boolean;
    account_id?: number | null;
    tx_date?: string;
  }): Promise<WeeklyShoppingCheckoutResponse> {
    const res = await apiFetch('/weekly/shopping/checkout', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    return handleResponse<WeeklyShoppingCheckoutResponse>(res);
  },
};

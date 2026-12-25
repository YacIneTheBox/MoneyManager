export type CategoryType =
  | 'Dining'
  | 'Groceries'
  | 'Transport'
  | 'Utilities'
  | 'Entertainment'
  | 'Shopping'
  | 'Health'
  | 'Subscriptions'
  | 'Other';

export const CATEGORIES: CategoryType[] = [
  'Dining',
  'Groceries',
  'Transport',
  'Utilities',
  'Entertainment',
  'Shopping',
  'Health',
  'Subscriptions',
  'Other',
];

export type RolloverMode = 'smooth' | 'carry_over' | 'sweep_to_savings';

export interface BudgetSettings {
  current_bank_balance: number;
  monthly_income: number;
  savings_target_percent: number;
  fixed_bills: number;
  payday_day: number;
  rollover_mode: RolloverMode;
  round_up_savings_enabled: boolean;
  preferred_llm_model: string;
  preferred_vision_model: string;
  onboarding_completed?: boolean;
  auto_lock_minutes?: number;
}

export type AIProvider = 'ollama' | 'openai' | 'groq' | 'mistral' | 'custom';

export interface AIProviderPreset {
  id: AIProvider;
  label: string;
  base_url: string;
  text_model: string;
  vision_model: string;
  is_local: boolean;
}

export interface AIConfig {
  provider: AIProvider;
  api_base_url: string | null;
  text_model: string | null;
  vision_model: string | null;
  has_api_key: boolean;
  api_key_hint: string | null;
  presets: AIProviderPreset[];
}

export interface AIConfigUpdate {
  provider: AIProvider;
  api_base_url?: string | null;
  text_model?: string | null;
  vision_model?: string | null;
  /** undefined = conserver la clé, '' = la supprimer */
  api_key?: string;
}

export interface AITestResponse {
  ok: boolean;
  provider: string;
  model: string;
  detail: string;
}

export interface BudgetCalculationRequest {
  monthly_income: number;
  savings_target_percent: number;
  fixed_bills: number;
  days_in_month: number;
  current_day: number;
  payday_day: number;
  rollover_mode: RolloverMode;
  round_up_savings_enabled: boolean;
  already_spent_liquid: number;
  upcoming_event_reserves: number;
}

export interface BudgetCalculationResponse {
  daily_liquid_limit: number;
  total_savings_amount: number;
  remaining_liquid_pool: number;
  database_spent_total: number;
  excluded_cycle_spent?: number;
  monthly_income?: number;
  fixed_bills_total?: number;
  base_savings_amount?: number;
  initial_monthly_pool?: number;
  average_remaining_daily?: number;
  cycle_start?: string;
  cycle_end?: string;
  remaining_days_in_cycle?: number;
  current_bank_balance?: number;
  rollover_mode: string;
  base_daily_allowance: number;
  accumulated_rollover_surplus: number;
  swept_rollover_savings: number;
  round_up_savings_total: number;
  median_daily_spend: number;
  amortized_bulk_daily: number;
  raw_mean_daily_spend: number;
  raw_daily_limit?: number;
  daily_deficit?: number;
}

export interface Transaction {
  id: number;
  date: string;
  raw_text: string;
  clean_merchant: string;
  amount: number;
  category: CategoryType;
  is_recurring: boolean;
  account_id: number | null;
  /** Hors budget : retirée uniquement de la somme totale du compte, sans diminuer le reste à vivre du mois */
  exclude_from_budget: boolean;
  /** Date utilisée pour le cycle budgétaire si l'opération est rattachée à un autre cycle */
  budget_date: string | null;
  /** Étiquettes #tag extraites du libellé */
  tags?: string[];
}

export type BudgetScopeMode = 'normal' | 'excluded' | 'previous_cycle' | 'next_cycle';

export type AccountType =
  | 'checking'
  | 'savings'
  | 'livret_a'
  | 'ldds'
  | 'pel'
  | 'investment'
  | 'cash'
  | 'other';

export const ACCOUNT_TYPE_LABELS: Record<AccountType, string> = {
  checking: 'Compte courant',
  savings: 'Épargne',
  livret_a: 'Livret A',
  ldds: 'LDDS',
  pel: 'PEL / CEL',
  investment: 'Investissement (PEA, AV…)',
  cash: 'Espèces',
  other: 'Autre',
};

export interface Account {
  id: number;
  name: string;
  type: AccountType;
  institution: string | null;
  balance: number;
  currency: string;
  include_in_budget: boolean;
  is_primary: boolean;
  is_archived: boolean;
  transaction_count: number;
  bank_connection_id: number | null;
  last_synced_at: string | null;
}

export interface BankConfig {
  provider: string;
  configured: boolean;
  app_id: string | null;
  has_private_key: boolean;
  redirect_url: string;
  default_redirect_url: string;
  recommended_https_redirect_url: string;
  include_pending: boolean;
}

export interface BankConfigTestResponse {
  ok: boolean;
  message: string;
  institutions_count: number;
  redirect_url: string;
  redirect_is_https: boolean;
  warnings: string[];
}

export interface BankCallbackCompleteResponse {
  connection_id: number;
  aspsp_name: string;
  status: string;
  account_count: number;
  message: string;
}

export interface BankInstitution {
  name: string;
  country: string;
  logo: string | null;
  max_consent_days: number | null;
}

export type BankConnectionStatus = 'pending' | 'active' | 'expired' | 'error' | 'revoked';

export interface BankConnection {
  id: number;
  provider: string;
  aspsp_name: string;
  aspsp_country: string;
  status: BankConnectionStatus;
  valid_until: string | null;
  created_at: string;
  last_sync_at: string | null;
  last_error: string | null;
  account_ids: number[];
}

export type AssistantIntent =
  | 'spending'
  | 'balance'
  | 'allowance_today'
  | 'daily_target'
  | 'projection'
  | 'purchase'
  | 'fixed_bills'
  | 'savings_goals'
  | 'upcoming_events'
  | 'net_worth'
  | 'comparison'
  | 'breakdown'
  | 'action_proposal'
  | 'unknown';

export type AssistantActionKind =
  | 'add_expense'
  | 'add_fixed_bill'
  | 'add_savings_goal'
  | 'add_calendar_event';

export interface AssistantProposedAction {
  kind: AssistantActionKind;
  button_label: string;
  summary: string;
  payload: Record<string, unknown>;
}

export interface AssistantConversationContext {
  previous_intent?: AssistantIntent | null;
  previous_category?: string | null;
  previous_categories?: string[] | null;
  previous_merchant?: string | null;
  previous_start?: string | null;
  previous_end?: string | null;
  previous_item?: string | null;
  previous_amount?: number | null;
}

export interface AssistantMatchedTransaction {
  id: number;
  date: string;
  clean_merchant: string;
  amount: number;
  category: string;
}

export interface AssistantAnswer {
  intent: AssistantIntent;
  /** rules = compris par les règles intégrées ; ai = compris par l'IA ; none = non compris */
  source: 'rules' | 'ai' | 'none';
  understood: string;
  value: number | null;
  /** Unité affichée après le montant (« / jour »), vide sinon */
  value_suffix: string;
  /** Verdict d'un achat envisagé */
  verdict: 'comfortable' | 'tight' | 'danger' | null;
  answer: string;
  details: string[];
  transaction_count: number;
  transaction_ids: number[];
  matched_transactions?: AssistantMatchedTransaction[];
  period_start: string | null;
  period_end: string | null;
  target_date: string | null;
  daily_pace: number | null;
  event_reserves: number;
  suggestions: string[];
  query_context?: AssistantConversationContext | null;
  ai_warning?: string | null;
  proposed_action?: AssistantProposedAction | null;
}

export interface BalancePoint {
  date: string;
  balance: number;
  /** true = solde réellement relevé ce jour-là ; false = reconstitué à partir des opérations */
  recorded: boolean;
}

export interface BalanceHistory {
  cycle_start: string;
  cycle_end: string;
  today: string;
  points: BalancePoint[];
  projection: BalancePoint[];
  daily_pace: number;
}

export interface BankSyncProgress {
  connection_id: number;
  status: 'running' | 'done' | 'error';
  phase: 'fetching' | 'classifying' | 'saving' | 'finished';
  done: number;
  total: number;
  started_at: string | null;
  finished_at: string | null;
  result: BankSyncResult | null;
  error: string | null;
}

export interface BankSyncResult {
  connection_id: number;
  imported_count: number;
  matched_count: number;
  skipped_count: number;
  accounts_updated: number;
  error: string | null;
}

export interface AccountCreate {
  name: string;
  type: AccountType;
  institution?: string | null;
  balance?: number;
  include_in_budget?: boolean | null;
  is_primary?: boolean;
}

export type AccountUpdate = Partial<
  Omit<Account, 'id' | 'currency' | 'transaction_count' | 'bank_connection_id' | 'last_synced_at'>
>;

export interface NetWorthSummary {
  net_worth: number;
  budget_balance: number;
  savings_balance: number;
  by_type: { type: AccountType; total: number; count: number }[];
  accounts: Account[];
}

export interface AccountTransfer {
  id: number;
  date: string;
  from_account_id: number;
  to_account_id: number;
  amount: number;
  label: string | null;
}

export interface TransactionClassifiedResponse {
  id?: number;
  clean_merchant: string;
  amount: number;
  category: CategoryType;
  is_recurring: boolean;
  transaction_date?: string;
  is_duplicate: boolean;
  new_bank_balance?: number;
}

export interface PreviewTransactionItem {
  date: string;
  clean_merchant: string;
  amount: number;
  category: CategoryType;
  is_recurring: boolean;
  raw_text: string;
  is_duplicate: boolean;
  is_suspicious: boolean;
  suspicion_reason?: string;
}

export type IngestionSourceType = 'csv' | 'pdf' | 'image' | 'text';

export interface IngestionPreviewResponse {
  source_type: IngestionSourceType;
  items: PreviewTransactionItem[];
  duplicate_count: number;
  suspicious_count: number;
  notes: string[];
}

export interface BulkIngestionResponse {
  source_type: IngestionSourceType;
  imported_count: number;
  skipped_count: number;
  transactions: Transaction[];
  new_bank_balance?: number;
  notes: string[];
}

export interface GoalDelayImpact {
  goal_id: number;
  goal_name: string;
  delay_days: number;
  new_completion_date?: string;
}

export interface PurchaseCheckResponse {
  item_name: string;
  purchase_amount: number;
  verdict: 'comfortable' | 'tight' | 'danger';
  verdict_title: string;
  verdict_explanation: string;
  current_daily_limit: number;
  new_daily_limit: number;
  daily_limit_drop: number;
  remaining_days_in_cycle: number;
  current_bank_balance: number;
  bank_balance_after_purchase: number;
  remaining_pool_after_purchase: number;
  goals_impact: GoalDelayImpact[];
}

export interface StressTimelinePoint {
  date: string;
  day_offset: number;
  baseline_balance: number;
  stressed_balance: number;
}

export interface StressTestResponse {
  scenario_name: string;
  resilience_status: 'safe' | 'warning' | 'overdraft';
  goes_into_overdraft: boolean;
  overdraft_date?: string;
  lowest_stressed_balance: number;
  lowest_balance_date: string;
  baseline_daily_limit: number;
  stressed_daily_limit: number;
  daily_limit_delta: number;
  recommended_max_daily_spend: number;
  recommended_savings_percent_to_absorb: number;
  recommendations: string[];
  timeline: StressTimelinePoint[];
}

export interface SavingsTierComparison {
  savings_percent: number;
  monthly_savings_amount: number;
  daily_allowance: number;
  projected_bank_balance: number;
  projected_saved_portion: number;
}

export interface BalancePredictionResponse {
  reference_date: string;
  target_date: string;
  days_until_target: number;
  paydays_crossed: number;
  payday_day: number;
  current_bank_balance: number;
  savings_target_percent: number;
  projected_balance_target_plan: number;
  cumulative_savings_set_aside: number;
  projected_liquid_checking: number;
  target_daily_allowance: number;
  real_daily_burn_rate: number;
  median_daily_spend: number;
  amortized_bulk_daily: number;
  raw_mean_daily_spend: number;
  projected_balance_real_pace: number;
  comparison_tiers: SavingsTierComparison[];
}

export interface CalendarEvent {
  id: number;
  title: string;
  date: string;
  estimated_cost: number;
}

export interface UpcomingEvent {
  id?: number;
  title: string;
  date: string;
  estimated_cost: number;
}

export interface FixedBill {
  id: number;
  name: string;
  amount: number;
  category: CategoryType;
  is_active: boolean;
}

export interface SavingsGoal {
  id: number;
  name: string;
  target_amount: number;
  current_saved: number;
  remaining_needed: number;
  progress_percent: number;
  days_to_reach?: number;
  estimated_completion_date?: string;
}

export interface MerchantRule {
  id: number;
  merchant_key: string;
  clean_merchant: string;
  category: string;
  is_recurring: boolean;
}

export interface CalendarBudgetSyncResponse {
  events_found: UpcomingEvent[];
  total_event_reserves: number;
  recalculated_budget: BudgetCalculationResponse;
}

export interface VaultStatusResponse {
  has_password: boolean;
  is_locked: boolean;
}

export interface VaultUnlockResponse {
  token: string;
  expires_in_seconds: number;
}

export interface DetectedSubscription {
  merchant: string;
  category: CategoryType;
  average_amount: number;
  last_amount: number;
  occurrence_count: number;
  already_in_fixed_bills: boolean;
  price_increase_percent: number | null;
}

export interface CategoryPaceAlert {
  category: CategoryType;
  category_label: string;
  current_cycle_spent: number;
  previous_cycle_spent: number;
  projected_cycle_spent: number;
  delta_percent: number;
  status: 'ok' | 'warning' | 'overrun';
  message: string;
}

export interface TagSpendSummary {
  tag: string;
  total: number;
  count: number;
}

export interface PendingAdvanceItem {
  id: number;
  date: string;
  clean_merchant: string;
  amount: number;
  person_or_note?: string | null;
}

export interface BudgetInsightsResponse {
  detected_subscriptions: DetectedSubscription[];
  category_alerts: CategoryPaceAlert[];
  refunds_total_cycle: number;
  tags_summary: TagSpendSummary[];
  pending_advances?: PendingAdvanceItem[];
  pending_advances_total?: number;
}

export interface TransactionBulkActionRequest {
  transaction_ids: number[];
  action: 'delete' | 'set_category' | 'set_budget_scope' | 'add_tag';
  category?: CategoryType;
  budget_scope?: BudgetScopeMode;
  tag?: string;
}

export interface TransactionBulkActionResponse {
  affected_count: number;
  action: string;
  new_bank_balance: number;
}

export interface EncryptionKeyInfo {
  encryption_enabled: boolean;
  sqlcipher_available: boolean;
  key_source: 'env' | 'file' | 'disabled';
  key_file_path: string | null;
  key_fingerprint: string | null;
}

export interface EncryptedBackupBundle {
  format: string;
  kdf: string;
  iterations: number;
  cipher: string;
  created_at: string;
  salt: string;
  nonce: string;
  ciphertext: string;
}

export interface BackupRestoreResponse {
  restored_accounts: number;
  restored_transactions: number;
  restored_fixed_bills: number;
  restored_savings_goals: number;
  restored_calendar_events: number;
  restored_merchant_rules: number;
  new_bank_balance: number;
}

export interface OnboardingStatus {
  needs_onboarding: boolean;
  has_data: boolean;
  onboarding_completed: boolean;
}

export interface OnboardingCompletePayload {
  monthly_income: number;
  payday_day: number;
  current_bank_balance: number;
  savings_target_percent: number;
  fixed_bills_items?: { name: string; amount: number; category: CategoryType }[];
  savings_account_balance?: number | null;
}

export interface DemoSeedResponse {
  accounts_created: number;
  transactions_created: number;
  fixed_bills_created: number;
  savings_goals_created: number;
  events_created: number;
  category_budgets_created: number;
  new_bank_balance: number;
}

export interface TransactionSplitResponse {
  personal_transaction: Transaction;
  advance_transaction: Transaction;
  advanced_amount: number;
}

export interface AdvanceSettleResponse {
  settled_advance: Transaction;
  reimbursement_transaction: Transaction;
  new_bank_balance: number;
}

export interface CategoryBudget {
  id: number;
  category: CategoryType;
  category_label: string;
  monthly_limit: number;
  spent_this_cycle: number;
  remaining: number;
  progress_percent: number;
  status: 'ok' | 'warning' | 'overrun';
}

export interface Profile {
  id: string;
  name: string;
  is_default: boolean;
  is_active: boolean;
  created_at: string;
}

export interface ProfilesListResponse {
  active_profile_id: string;
  profiles: Profile[];
}

export interface CycleRecapTopItem {
  label: string;
  amount: number;
  share_percent: number;
}

export interface CycleRecapFixedBillItem {
  id: number;
  name: string;
  category: CategoryType | string;
  category_label: string;
  amount: number;
}

export interface CycleRecapCategoryItem {
  category: CategoryType | string;
  category_label: string;
  amount: number;
  gross_amount: number;
  refunded_amount: number;
  transaction_count: number;
  share_percent: number;
  monthly_limit: number | null;
  limit_progress_percent: number | null;
  previous_cycle_amount: number;
  vs_previous_percent: number | null;
}

export interface CycleRecapMerchantItem {
  merchant: string;
  category: CategoryType | string;
  category_label: string;
  amount: number;
  transaction_count: number;
  share_percent: number;
}

export interface CycleRecapDayItem {
  date: string;
  amount: number;
  transaction_count: number;
}

export interface CycleRecapResponse {
  cycle_start: string;
  cycle_end: string;
  offset: number;
  is_complete: boolean;
  reference_date?: string | null;
  days_elapsed?: number;
  days_total?: number;
  days_remaining?: number;
  zero_spend_days?: number;
  monthly_income?: number;
  fixed_bills_total?: number;
  fixed_bills_items?: CycleRecapFixedBillItem[];
  recurring_transactions_total?: number;
  target_savings_percent?: number;
  target_savings_amount?: number;
  initial_variable_pool?: number;
  gross_spent?: number;
  remaining_variable_pool?: number;
  average_daily_spent?: number;
  projected_total_spent?: number;
  projected_net_savings?: number;
  biggest_day_date?: string | null;
  biggest_day_spent?: number;
  total_spent: number;
  transaction_count: number;
  median_daily_spend: number;
  net_savings_achieved: number;
  savings_rate_achieved: number;
  round_up_savings: number;
  refunds_received: number;
  previous_cycle_spent: number;
  vs_previous_percent: number | null;
  regularity_score: number;
  top_merchants: CycleRecapTopItem[];
  top_categories: CycleRecapTopItem[];
  categories_breakdown?: CycleRecapCategoryItem[];
  merchants_breakdown?: CycleRecapMerchantItem[];
  daily_spending?: CycleRecapDayItem[];
  transactions?: Transaction[];
  highlight: string;
}

// Budgets hebdomadaires, menus de la semaine & liste de courses
export type WeeklyBudgetScope = 'ALL' | 'FOOD' | CategoryType;
export type MealSlotType = 'morning' | 'noon' | 'evening';
export type MealOriginType = 'home' | 'crous' | 'out' | 'skip';

export interface WeeklyBudget {
  id: number;
  name: string;
  category: WeeklyBudgetScope;
  category_label: string;
  weekly_limit: number;
  is_active: boolean;
  spent_this_week: number;
  previous_week_spent: number;
  vs_previous_percent: number | null;
  remaining: number;
  daily_target: number;
  daily_allowance_remaining: number;
  equivalent_monthly_4w: number;
  equivalent_monthly_real: number;
  progress_percent: number;
  status: 'ok' | 'warning' | 'overrun';
}

export interface MealPlanEntry {
  id: number;
  week_start: string;
  day_of_week: number;
  slot: MealSlotType;
  meal_name: string;
  meal_type: MealOriginType;
  estimated_cost: number;
  ingredients: string | null;
  is_prepared: boolean;
}

export interface WeeklyShoppingItem {
  id: number;
  week_start: string;
  name: string;
  quantity: string | null;
  estimated_price: number;
  is_checked: boolean;
  source_meal: string | null;
}

export interface WeeklyDayBreakdownItem {
  date: string;
  day_of_week: number;
  day_label: string;
  total_spent: number;
  food_spent: number;
  planned_meals_cost: number;
  planned_meals_count: number;
}

export interface WeeklyFoodKPI {
  food_weekly_limit: number | null;
  actual_food_spent: number;
  planned_meals_count: number;
  covered_slots_count: number;
  total_slots: number;
  unplanned_slots_count: number;
  prepared_meals_count: number;
  crous_meals_count: number;
  home_meals_count: number;
  out_meals_count: number;
  skip_meals_count: number;
  planned_home_meals_cost: number;
  planned_out_and_crous_cost: number;
  planned_meals_total_cost: number;
  shopping_list_total: number;
  shopping_checked_total: number;
  shopping_items_count: number;
  shopping_checked_count: number;
  projected_week_food_cost: number;
  average_planned_meal_cost: number;
  remaining_vs_actual: number | null;
  remaining_vs_projected: number | null;
  max_cost_per_unplanned_meal: number | null;
}

export interface WeeklyOverviewResponse {
  week_start: string;
  week_end: string;
  is_current_week: boolean;
  days_remaining_in_week: number;
  weekly_budgets: WeeklyBudget[];
  daily_breakdown: WeeklyDayBreakdownItem[];
  meals: MealPlanEntry[];
  shopping_items: WeeklyShoppingItem[];
  food_kpi: WeeklyFoodKPI;
}

export interface WeeklyShoppingCheckoutResponse {
  transaction: Transaction;
  checked_items_count: number;
  new_bank_balance: number;
}


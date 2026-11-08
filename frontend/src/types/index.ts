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

export interface IngestionPreviewResponse {
  source_type: 'csv' | 'pdf' | 'image';
  items: PreviewTransactionItem[];
  duplicate_count: number;
  suspicious_count: number;
  notes: string[];
}

export interface BulkIngestionResponse {
  source_type: 'csv' | 'pdf' | 'image';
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


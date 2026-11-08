import React, { createContext, useContext, useEffect, useState, useCallback } from 'react';
import { api } from '../services/api';
import {
  BudgetCalculationResponse,
  BudgetSettings,
  CalendarEvent,
  FixedBill,
  MerchantRule,
  SavingsGoal,
  Transaction,
} from '../types';

interface NotificationState {
  message: string;
  type: 'success' | 'error' | 'info';
}

interface BudgetContextType {
  settings: BudgetSettings | null;
  budget: BudgetCalculationResponse | null;
  transactions: Transaction[];
  savingsGoals: SavingsGoal[];
  fixedBills: FixedBill[];
  calendarEvents: CalendarEvent[];
  merchantRules: MerchantRule[];
  loading: boolean;
  syncing: boolean;
  notification: NotificationState | null;
  refreshAll: () => Promise<void>;
  syncBudget: () => Promise<void>;
  updateSettings: (newSettings: BudgetSettings) => Promise<void>;
  showNotification: (message: string, type?: 'success' | 'error' | 'info') => void;
  clearNotification: () => void;
}

const BudgetContext = createContext<BudgetContextType | undefined>(undefined);

export const BudgetProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [settings, setSettings] = useState<BudgetSettings | null>(null);
  const [budget, setBudget] = useState<BudgetCalculationResponse | null>(null);
  const [transactions, setTransactions] = useState<Transaction[]>([]);
  const [savingsGoals, setSavingsGoals] = useState<SavingsGoal[]>([]);
  const [fixedBills, setFixedBills] = useState<FixedBill[]>([]);
  const [calendarEvents, setCalendarEvents] = useState<CalendarEvent[]>([]);
  const [merchantRules, setMerchantRules] = useState<MerchantRule[]>([]);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [notification, setNotification] = useState<NotificationState | null>(null);

  const showNotification = useCallback((message: string, type: 'success' | 'error' | 'info' = 'info') => {
    setNotification({ message, type });
  }, []);

  const clearNotification = useCallback(() => {
    setNotification(null);
  }, []);

  const refreshAll = useCallback(async () => {
    try {
      setSyncing(true);
      const [fetchedSettings, fetchedTxs, fetchedGoals, fetchedBills, fetchedRules] = await Promise.all([
        api.getSettings(),
        api.getTransactions(),
        api.getSavingsGoals(),
        api.getFixedBills(),
        api.getMerchantRules(),
      ]);

      setSettings(fetchedSettings);
      setTransactions(fetchedTxs);
      setSavingsGoals(fetchedGoals);
      setFixedBills(fetchedBills);
      setMerchantRules(fetchedRules);

      const now = new Date();
      const currentDay = now.getDate();
      const daysInMonth = new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate();

      const syncResult = await api.syncCalendarBudget({
        monthly_income: fetchedSettings.monthly_income,
        savings_target_percent: fetchedSettings.savings_target_percent,
        fixed_bills: fetchedSettings.fixed_bills,
        days_in_month: daysInMonth,
        current_day: currentDay,
        payday_day: fetchedSettings.payday_day,
        rollover_mode: fetchedSettings.rollover_mode,
        round_up_savings_enabled: fetchedSettings.round_up_savings_enabled,
        already_spent_liquid: 0,
        upcoming_event_reserves: 0,
      });

      setBudget(syncResult.recalculated_budget);

      const events = await api.getCalendarEvents(now.getFullYear(), now.getMonth() + 1);
      setCalendarEvents(events);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de synchronisation globale', 'error');
    } finally {
      setLoading(false);
      setSyncing(false);
    }
  }, [showNotification]);

  const syncBudget = useCallback(async () => {
    if (!settings) return;
    try {
      setSyncing(true);
      const now = new Date();
      const currentDay = now.getDate();
      const daysInMonth = new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate();

      const [syncResult, fetchedSettings, fetchedTxs] = await Promise.all([
        api.syncCalendarBudget({
          monthly_income: settings.monthly_income,
          savings_target_percent: settings.savings_target_percent,
          fixed_bills: settings.fixed_bills,
          days_in_month: daysInMonth,
          current_day: currentDay,
          payday_day: settings.payday_day,
          rollover_mode: settings.rollover_mode,
          round_up_savings_enabled: settings.round_up_savings_enabled,
          already_spent_liquid: 0,
          upcoming_event_reserves: 0,
        }),
        api.getSettings(),
        api.getTransactions(),
      ]);

      setBudget(syncResult.recalculated_budget);
      setSettings(fetchedSettings);
      setTransactions(fetchedTxs);
      showNotification('Budget et calendrier synchronisés', 'success');
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Échec de synchronisation du budget', 'error');
    } finally {
      setSyncing(false);
    }
  }, [settings, showNotification]);

  const handleUpdateSettings = useCallback(
    async (newSettings: BudgetSettings) => {
      try {
        setSyncing(true);
        const updated = await api.updateSettings(newSettings);
        setSettings(updated);
        showNotification('Paramètres enregistrés avec succès', 'success');
        await syncBudget();
      } catch (err) {
        showNotification(err instanceof Error ? err.message : 'Erreur lors de la sauvegarde des paramètres', 'error');
      } finally {
        setSyncing(false);
      }
    },
    [showNotification, syncBudget]
  );

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  return (
    <BudgetContext.Provider
      value={{
        settings,
        budget,
        transactions,
        savingsGoals,
        fixedBills,
        calendarEvents,
        merchantRules,
        loading,
        syncing,
        notification,
        refreshAll,
        syncBudget,
        updateSettings: handleUpdateSettings,
        showNotification,
        clearNotification,
      }}
    >
      {children}
    </BudgetContext.Provider>
  );
};

export const useBudget = (): BudgetContextType => {
  const context = useContext(BudgetContext);
  if (!context) {
    throw new Error('useBudget doit être utilisé à l’intérieur d’un BudgetProvider');
  }
  return context;
};

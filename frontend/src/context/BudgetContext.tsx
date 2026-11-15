import React, { createContext, useContext, useEffect, useState, useCallback } from 'react';
import { api, waitForEngine } from '../services/api';
import {
  Account,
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

/** État du moteur local : la fenêtre s'ouvre souvent avant que le sidecar ne réponde */
export type EngineStatus = 'starting' | 'ready' | 'unreachable';

interface BudgetContextType {
  engineStatus: EngineStatus;
  settings: BudgetSettings | null;
  budget: BudgetCalculationResponse | null;
  transactions: Transaction[];
  savingsGoals: SavingsGoal[];
  fixedBills: FixedBill[];
  calendarEvents: CalendarEvent[];
  merchantRules: MerchantRule[];
  accounts: Account[];
  /** Compte cible des imports et saisies rapides (null = compte principal) */
  importAccountId: number | null;
  setImportAccountId: (id: number | null) => void;
  refreshAccounts: () => Promise<void>;
  loading: boolean;
  syncing: boolean;
  vaultHasPassword: boolean;
  vaultLocked: boolean;
  notification: NotificationState | null;
  refreshAll: () => Promise<void>;
  syncBudget: (activeSettings?: BudgetSettings) => Promise<void>;
  updateSettings: (newSettings: BudgetSettings) => Promise<void>;
  unlockVault: (password: string) => Promise<void>;
  lockVault: () => Promise<void>;
  refreshVaultStatus: () => Promise<void>;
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
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [importAccountId, setImportAccountId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [engineStatus, setEngineStatus] = useState<EngineStatus>('starting');
  const [vaultHasPassword, setVaultHasPassword] = useState(false);
  const [vaultLocked, setVaultLocked] = useState(false);
  const [notification, setNotification] = useState<NotificationState | null>(null);

  const showNotification = useCallback((message: string, type: 'success' | 'error' | 'info' = 'info') => {
    setNotification({ message, type });
  }, []);

  const clearNotification = useCallback(() => {
    setNotification(null);
  }, []);

  const refreshVaultStatus = useCallback(async () => {
    try {
      const status = await api.getVaultStatus();
      setVaultHasPassword(status.has_password);
      setVaultLocked(status.is_locked);
    } catch {
      // Ignore
    }
  }, []);

  const refreshAccounts = useCallback(async () => {
    try {
      const fetched = await api.getAccounts();
      setAccounts(fetched);
      setImportAccountId((current) => (current && fetched.some((a) => a.id === current) ? current : null));
    } catch {
      // Ignore : la liste des comptes sera rechargée à la prochaine synchronisation
    }
  }, []);

  const refreshAll = useCallback(async () => {
    try {
      setSyncing(true);
      setEngineStatus((s) => (s === 'ready' ? s : 'starting'));
      if (!(await waitForEngine())) {
        setEngineStatus('unreachable');
        return;
      }
      setEngineStatus('ready');
      const status = await api.getVaultStatus();
      setVaultHasPassword(status.has_password);
      setVaultLocked(status.is_locked);

      if (status.is_locked) {
        setLoading(false);
        setSyncing(false);
        return;
      }

      const [fetchedSettings, fetchedTxs, fetchedGoals, fetchedBills, fetchedRules, fetchedAccounts] =
        await Promise.all([
          api.getSettings(),
          api.getTransactions(),
          api.getSavingsGoals(),
          api.getFixedBills(),
          api.getMerchantRules(),
          api.getAccounts(),
        ]);
      setAccounts(fetchedAccounts);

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

  const unlockVault = useCallback(
    async (password: string) => {
      await api.unlockVault(password);
      setVaultLocked(false);
      await refreshAll();
      showNotification('Coffre-fort déverrouillé', 'success');
    },
    [refreshAll, showNotification]
  );

  const lockVault = useCallback(async () => {
    await api.lockVault();
    setVaultLocked(true);
    showNotification('Coffre-fort verrouillé', 'info');
  }, [showNotification]);

  const syncBudget = useCallback(
    async (activeSettingsParam?: BudgetSettings) => {
      try {
        setSyncing(true);
        const currentSettings = activeSettingsParam || (await api.getSettings());
        setSettings(currentSettings);

        const now = new Date();
        const currentDay = now.getDate();
        const daysInMonth = new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate();

        const [syncResult, fetchedTxs] = await Promise.all([
          api.syncCalendarBudget({
            monthly_income: currentSettings.monthly_income,
            savings_target_percent: currentSettings.savings_target_percent,
            fixed_bills: currentSettings.fixed_bills,
            days_in_month: daysInMonth,
            current_day: currentDay,
            payday_day: currentSettings.payday_day,
            rollover_mode: currentSettings.rollover_mode,
            round_up_savings_enabled: currentSettings.round_up_savings_enabled,
            already_spent_liquid: 0,
            upcoming_event_reserves: 0,
          }),
          api.getTransactions(),
        ]);

        setBudget(syncResult.recalculated_budget);
        setTransactions(fetchedTxs);
        await refreshAccounts();
      } catch (err) {
        showNotification(err instanceof Error ? err.message : 'Échec de synchronisation du budget', 'error');
      } finally {
        setSyncing(false);
      }
    },
    [showNotification, refreshAccounts]
  );

  const handleUpdateSettings = useCallback(
    async (newSettings: BudgetSettings) => {
      try {
        setSyncing(true);
        const updated = await api.updateSettings(newSettings);
        setSettings(updated);
        showNotification('Paramètres enregistrés avec succès', 'success');
        await syncBudget(updated);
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

  // Synchronisation bancaire automatique à l'ouverture (au plus toutes les 12 h :
  // la DSP2 limite les accès sans l'utilisateur à 4 par jour et par compte)
  const autoBankSyncDone = React.useRef(false);
  useEffect(() => {
    if (loading || vaultLocked || autoBankSyncDone.current) return;
    autoBankSyncDone.current = true;
    (async () => {
      try {
        const connections = await api.getBankConnections();
        const staleBefore = Date.now() - 12 * 3600 * 1000;
        const stale = connections.some(
          (c) => c.status === 'active' && (!c.last_sync_at || new Date(`${c.last_sync_at}Z`).getTime() < staleBefore),
        );
        if (!stale) return;
        const results = await api.syncAllBanks();
        const imported = results.reduce((n, r) => n + r.imported_count, 0);
        const failed = results.filter((r) => r.error);
        if (imported > 0) showNotification(`Synchronisation bancaire : ${imported} nouvelle(s) opération(s)`, 'success');
        if (failed.length > 0) showNotification(`Synchronisation bancaire : ${failed[0].error}`, 'error');
        if (imported > 0) await syncBudget();
      } catch {
        // Silencieux : la synchronisation reste disponible manuellement dans l'onglet Comptes
      }
    })();
  }, [loading, vaultLocked, showNotification, syncBudget]);

  useEffect(() => {
    const onVaultLocked = () => {
      setVaultLocked(true);
    };
    window.addEventListener('aura-vault-locked', onVaultLocked);
    return () => window.removeEventListener('aura-vault-locked', onVaultLocked);
  }, []);

  return (
    <BudgetContext.Provider
      value={{
        engineStatus,
        settings,
        budget,
        transactions,
        savingsGoals,
        fixedBills,
        calendarEvents,
        merchantRules,
        accounts,
        importAccountId,
        setImportAccountId,
        refreshAccounts,
        loading,
        syncing,
        vaultHasPassword,
        vaultLocked,
        notification,
        refreshAll,
        syncBudget,
        updateSettings: handleUpdateSettings,
        unlockVault,
        lockVault,
        refreshVaultStatus,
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

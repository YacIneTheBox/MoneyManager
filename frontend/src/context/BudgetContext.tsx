import React, { createContext, useContext, useEffect, useState, useCallback } from 'react';
import { api, waitForEngine } from '../services/api';
import { budgetScopeBadge, budgetScopeOf } from '../components/transactions/budgetScope';
import {
  Account,
  BudgetCalculationResponse,
  BudgetScopeMode,
  BudgetSettings,
  CalendarEvent,
  FixedBill,
  MerchantRule,
  SavingsGoal,
  Transaction,
} from '../types';

export type NotificationType = 'success' | 'error' | 'info';

export interface NotificationAction {
  label: string;
  onClick: () => void | Promise<void>;
}

export interface NotificationItem {
  id: number;
  message: string;
  type: NotificationType;
  action?: NotificationAction;
  /** Appelé quand la notification se ferme sans que l'action ait été choisie */
  onExpire?: () => void;
}

const MAX_VISIBLE_NOTIFICATIONS = 4;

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
  notifications: NotificationItem[];
  refreshAll: () => Promise<void>;
  syncBudget: (activeSettings?: BudgetSettings) => Promise<void>;
  updateSettings: (newSettings: BudgetSettings) => Promise<void>;
  unlockVault: (password: string) => Promise<void>;
  lockVault: () => Promise<void>;
  refreshVaultStatus: () => Promise<void>;
  /** Supprime une opération avec possibilité d'annuler pendant quelques secondes */
  deleteTransactionWithUndo: (tx: Transaction) => void;
  /** Saisie rapide en langage naturel (« Carrefour 23,40 ») classée par l'IA ; renvoie true si enregistrée */
  addQuickExpense: (text: string, accountId?: number | null) => Promise<boolean>;
  /** Change le cycle budgétaire d'une opération (annulable depuis la notification) */
  setBudgetScope: (tx: Transaction, mode: BudgetScopeMode) => Promise<void>;
  showNotification: (
    message: string,
    type?: NotificationType,
    action?: NotificationAction,
    onExpire?: () => void
  ) => void;
  /** Ferme une notification ; viaAction = l'utilisateur a cliqué sur son bouton d'action */
  dismissNotification: (id: number, viaAction?: boolean) => void;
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
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  // Opérations supprimées dont le délai d'annulation court encore : masquées à chaque rechargement
  const pendingDeletes = React.useRef<Set<number>>(new Set());
  const applyFetchedTransactions = useCallback((list: Transaction[]) => {
    setTransactions(list.filter((t) => !pendingDeletes.current.has(t.id)));
  }, []);
  const notificationSeq = React.useRef(0);

  // Les notifications s'empilent (une nouvelle n'efface plus la précédente)
  // Liste tenue aussi dans une ref : les rappels d'expiration doivent s'exécuter une seule fois,
  // hors des fonctions de mise à jour d'état (que React peut rejouer)
  const notificationsRef = React.useRef<NotificationItem[]>([]);
  const commitNotifications = useCallback((next: NotificationItem[]) => {
    notificationsRef.current = next;
    setNotifications(next);
  }, []);

  const showNotification = useCallback(
    (message: string, type: NotificationType = 'info', action?: NotificationAction, onExpire?: () => void) => {
      const id = ++notificationSeq.current;
      const all = [...notificationsRef.current, { id, message, type, action, onExpire }];
      const dropped = all.slice(0, Math.max(0, all.length - MAX_VISIBLE_NOTIFICATIONS));
      commitNotifications(all.slice(-MAX_VISIBLE_NOTIFICATIONS));
      dropped.forEach((n) => n.onExpire?.());
    },
    [commitNotifications]
  );

  const dismissNotification = useCallback(
    (id: number, viaAction = false) => {
      const item = notificationsRef.current.find((n) => n.id === id);
      if (!item) return;
      commitNotifications(notificationsRef.current.filter((n) => n.id !== id));
      if (!viaAction) item.onExpire?.();
    },
    [commitNotifications]
  );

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
      applyFetchedTransactions(fetchedTxs);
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

        const [syncResult, fetchedTxs, fetchedBills] = await Promise.all([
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
          // La liste des charges change avec le total déduit : on la recharge en même temps
          api.getFixedBills(),
        ]);

        setBudget(syncResult.recalculated_budget);
        applyFetchedTransactions(fetchedTxs);
        setFixedBills(fetchedBills);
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

  // Suppression différée : l'opération disparaît tout de suite de l'écran, mais n'est supprimée
  // côté moteur qu'à la fermeture de la notification. Tant que « Annuler » est visible,
  // l'annulation est donc garantie (survol, délai d'affichage…).
  const deleteTransactionWithUndo = useCallback(
    (tx: Transaction) => {
      pendingDeletes.current.add(tx.id);
      setTransactions((list) => list.filter((t) => t.id !== tx.id));
      showNotification(
        `« ${tx.clean_merchant} » supprimée (${tx.amount.toFixed(2)} €)`,
        'info',
        {
          label: 'Annuler',
          onClick: () => {
            pendingDeletes.current.delete(tx.id);
            setTransactions((list) =>
              list.some((t) => t.id === tx.id)
                ? list
                : [...list, tx].sort((a, b) => b.date.localeCompare(a.date) || b.id - a.id)
            );
          },
        },
        async () => {
          try {
            await api.deleteTransaction(tx.id);
          } catch (err) {
            showNotification(err instanceof Error ? err.message : 'Erreur de suppression', 'error');
          } finally {
            pendingDeletes.current.delete(tx.id);
            await syncBudget();
          }
        }
      );
    },
    [showNotification, syncBudget]
  );

  const setBudgetScope = useCallback(
    async (tx: Transaction, mode: BudgetScopeMode) => {
      const previous = budgetScopeOf(tx);
      try {
        const updated = await api.setTransactionBudgetScope(tx.id, mode);
        const message =
          mode === 'excluded'
            ? `« ${tx.clean_merchant} » est hors budget`
            : mode === 'normal'
              ? `« ${tx.clean_merchant} » compte à nouveau dans son cycle`
              : `« ${tx.clean_merchant} » ${budgetScopeBadge(updated)?.toLowerCase()}`;
        showNotification(message, 'success', {
          label: 'Annuler',
          onClick: async () => {
            try {
              await api.setTransactionBudgetScope(tx.id, previous);
            } catch (err) {
              showNotification(err instanceof Error ? err.message : 'Annulation impossible', 'error');
            }
            await syncBudget();
          },
        });
        await syncBudget();
      } catch (err) {
        showNotification(err instanceof Error ? err.message : 'Modification impossible', 'error');
      }
    },
    [showNotification, syncBudget]
  );

  const addQuickExpense = useCallback(
    async (text: string, accountId?: number | null) => {
      try {
        const res = await api.classifyTransaction(text.trim(), undefined, accountId ?? importAccountId);
        if (res.is_duplicate) {
          showNotification(`Déjà enregistrée : ${res.clean_merchant} (${res.amount.toFixed(2)} €)`, 'info');
          return true;
        }
        const createdId = res.id;
        showNotification(
          `${res.clean_merchant} · -${res.amount.toFixed(2)} € (${res.category})`,
          'success',
          createdId
            ? {
                label: 'Annuler',
                onClick: async () => {
                  try {
                    await api.deleteTransaction(createdId);
                    showNotification('Saisie annulée', 'info');
                  } catch (err) {
                    showNotification(err instanceof Error ? err.message : 'Annulation impossible', 'error');
                  }
                  await syncBudget();
                },
              }
            : undefined
        );
        await syncBudget();
        return true;
      } catch (err) {
        showNotification(err instanceof Error ? err.message : 'Erreur de classification', 'error');
        return false;
      }
    },
    [importAccountId, showNotification, syncBudget]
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
        notifications,
        refreshAll,
        syncBudget,
        updateSettings: handleUpdateSettings,
        unlockVault,
        lockVault,
        refreshVaultStatus,
        deleteTransactionWithUndo,
        addQuickExpense,
        setBudgetScope,
        showNotification,
        dismissNotification,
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

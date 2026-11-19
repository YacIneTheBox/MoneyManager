import React, { useState } from 'react';
import { AlertTriangle, Loader2, RefreshCw } from 'lucide-react';
import { BudgetProvider, useBudget } from './context/BudgetContext';
import { Header } from './components/layout/Header';
import { NavigationTabs, TabId } from './components/layout/NavigationTabs';
import { DashboardTab } from './components/dashboard/DashboardTab';
import { TransactionsTab } from './components/transactions/TransactionsTab';
import { SimulationsTab } from './components/simulations/SimulationsTab';
import { CalendarTab } from './components/calendar/CalendarTab';
import { SavingsTab } from './components/savings/SavingsTab';
import { SettingsTab } from './components/settings/SettingsTab';
import { AccountsTab } from './components/accounts/AccountsTab';
import { Toast } from './components/common/Toast';
import { ConfirmProvider } from './components/common/ConfirmDialog';
import { QuickAddDialog } from './components/common/QuickAddDialog';
import { AssistantPanel } from './components/assistant/AssistantPanel';
import { VaultLockModal } from './components/auth/VaultLockModal';

const StartupScreen: React.FC<{ unreachable: boolean; onRetry: () => void }> = ({ unreachable, onRetry }) => (
  <div className="min-h-screen flex items-center justify-center bg-obsidian-950 text-slate-100 font-sans p-4">
    <div className="flex flex-col items-center text-center max-w-sm">
      <div className="w-16 h-16 rounded-2xl bg-gradient-to-tr from-gold-600 via-gold-400 to-amber-200 flex items-center justify-center shadow-lg shadow-gold-500/20 text-obsidian-950 mb-5">
        {unreachable ? (
          <AlertTriangle className="w-8 h-8 stroke-[2.5]" />
        ) : (
          <Loader2 className="w-8 h-8 stroke-[2.5] animate-spin" />
        )}
      </div>
      <h1 className="text-xl font-extrabold text-white tracking-tight">
        Aura<span className="text-gold-400">Money</span>
      </h1>
      <p className="text-sm text-slate-400 mt-2 leading-relaxed">
        {unreachable
          ? 'Le moteur local ne répond pas. Fermez puis relancez l’application si le problème persiste.'
          : 'Démarrage du moteur local…'}
      </p>
      {unreachable && (
        <button
          onClick={onRetry}
          className="mt-5 inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-gold-500 hover:bg-gold-400 text-obsidian-950 text-sm font-bold transition-colors"
        >
          <RefreshCw className="w-4 h-4" /> Réessayer
        </button>
      )}
    </div>
  </div>
);

export const AppContent: React.FC = () => {
  const { vaultLocked, engineStatus, loading, refreshAll } = useBudget();
  const [activeTab, setActiveTabState] = useState<TabId>('dashboard');
  const setActiveTab = React.useCallback((tab: TabId) => {
    setActiveTabState(tab);
    window.scrollTo({ top: 0 });
  }, []);

  if (engineStatus !== 'ready' || (loading && !vaultLocked)) {
    return (
      <>
        <StartupScreen unreachable={engineStatus === 'unreachable'} onRetry={() => void refreshAll()} />
        <Toast />
      </>
    );
  }

  if (vaultLocked) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-obsidian-950 text-slate-100 font-sans">
        <VaultLockModal />
        <Toast />
      </div>
    );
  }

  return (
    <div className="min-h-screen flex flex-col bg-obsidian-950 text-slate-100 antialiased selection:bg-gold-500 selection:text-obsidian-950 font-sans">
      <Header />
      <NavigationTabs activeTab={activeTab} onTabChange={setActiveTab} />

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6">
        {activeTab === 'dashboard' && <DashboardTab onNavigateToTab={setActiveTab} />}
        {activeTab === 'transactions' && <TransactionsTab />}
        {activeTab === 'accounts' && <AccountsTab />}
        {activeTab === 'simulations' && <SimulationsTab />}
        {activeTab === 'calendar' && <CalendarTab />}
        {activeTab === 'savings' && <SavingsTab />}
        {activeTab === 'settings' && <SettingsTab />}
      </main>

      <QuickAddDialog />
      <AssistantPanel />
      <Toast />
    </div>
  );
};

export const App: React.FC = () => {
  return (
    <BudgetProvider>
      <ConfirmProvider>
        <AppContent />
      </ConfirmProvider>
    </BudgetProvider>
  );
};

export default App;

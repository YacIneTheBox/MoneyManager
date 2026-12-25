import React, { useEffect, useState } from 'react';
import { AlertTriangle, Loader2, RefreshCw } from 'lucide-react';
import { BudgetProvider, useBudget } from './context/BudgetContext';
import { Header } from './components/layout/Header';
import { DesktopSidebar, MobileBottomNav, TabId } from './components/layout/NavigationTabs';
import { DashboardTab } from './components/dashboard/DashboardTab';
import { TransactionsTab } from './components/transactions/TransactionsTab';
import { SimulationsTab } from './components/simulations/SimulationsTab';
import { CalendarTab } from './components/calendar/CalendarTab';
import { SavingsTab } from './components/savings/SavingsTab';
import { SettingsTab } from './components/settings/SettingsTab';
import { AccountsTab } from './components/accounts/AccountsTab';
import { TransfersTab } from './components/transfers/TransfersTab';
import { AnalysesTab } from './components/analyses/AnalysesTab';
import { WeeklyTab } from './components/weekly/WeeklyTab';
import { Toast } from './components/common/Toast';
import { ConfirmProvider } from './components/common/ConfirmDialog';
import { QuickAddDialog } from './components/common/QuickAddDialog';
import { AssistantPanel } from './components/assistant/AssistantPanel';
import { VaultLockModal } from './components/auth/VaultLockModal';
import { OnboardingModal } from './components/onboarding/OnboardingModal';
import { api } from './services/api';
import { applyThemeToDocument, getStoredTheme } from './utils/theme';

const StartupScreen: React.FC<{ unreachable: boolean; onRetry: () => void }> = ({ unreachable, onRetry }) => (
  <div className="min-h-screen flex items-center justify-center bg-obsidian-950 text-white font-sans p-4">
    <div className="flex flex-col items-center text-center max-w-sm bg-obsidian-900 border border-obsidian-800 rounded-3xl p-8 shadow-sm">
      <div className="w-14 h-14 rounded-full bg-emerald-500 text-white flex items-center justify-center shadow-md mb-5">
        {unreachable ? (
          <AlertTriangle className="w-7 h-7 stroke-[2.2]" />
        ) : (
          <Loader2 className="w-7 h-7 stroke-[2.2] animate-spin" />
        )}
      </div>
      <h1 className="text-xl font-extrabold text-white tracking-tight">Aura Money</h1>
      <p className="text-sm text-slate-400 mt-2 leading-relaxed">
        {unreachable
          ? 'Le moteur local ne répond pas. Fermez puis relancez l’application si le problème persiste.'
          : 'Démarrage du moteur local chiffré…'}
      </p>
      {unreachable && (
        <button
          onClick={onRetry}
          className="btn-ink mt-5 min-h-[44px] inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-600 text-white text-sm font-semibold transition-colors"
        >
          <RefreshCw className="w-4 h-4" /> Réessayer
        </button>
      )}
    </div>
  </div>
);

export const AppContent: React.FC = () => {
  const { vaultLocked, engineStatus, loading, refreshAll, activeProfile } = useBudget();
  const [activeTab, setActiveTabState] = useState<TabId>('dashboard');
  const [showOnboarding, setShowOnboarding] = useState(false);

  const setActiveTab = React.useCallback((tab: TabId) => {
    setActiveTabState(tab);
    window.scrollTo({ top: 0 });
  }, []);

  useEffect(() => {
    applyThemeToDocument(getStoredTheme());
    const media = window.matchMedia?.('(prefers-color-scheme: dark)');
    const onSystemChange = () => {
      if (getStoredTheme() === 'system') applyThemeToDocument('system');
    };
    media?.addEventListener?.('change', onSystemChange);
    return () => media?.removeEventListener?.('change', onSystemChange);
  }, []);

  useEffect(() => {
    if (engineStatus === 'ready' && !vaultLocked && !loading) {
      api
        .getOnboardingStatus()
        .then((s) => setShowOnboarding(s.needs_onboarding))
        .catch(() => {});
    }
  }, [engineStatus, vaultLocked, loading, activeProfile?.id]);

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
      <div className="min-h-screen flex items-center justify-center bg-obsidian-950 text-white font-sans">
        <VaultLockModal />
        <Toast />
      </div>
    );
  }

  return (
    <div className="min-h-screen flex bg-obsidian-950 text-white antialiased selection:bg-emerald-500 selection:text-white font-sans">
      <DesktopSidebar activeTab={activeTab} onTabChange={setActiveTab} />

      <div className="flex-1 flex flex-col min-w-0 pb-20 lg:pb-0">
        <Header activeTab={activeTab} onTabChange={setActiveTab} />

        <main className="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6">
          {activeTab === 'dashboard' && <DashboardTab onNavigateToTab={setActiveTab} />}
          {activeTab === 'accounts' && <AccountsTab onNavigateToTab={setActiveTab} />}
          {activeTab === 'transfers' && <TransfersTab onNavigateToTab={setActiveTab} />}
          {activeTab === 'analyses' && <AnalysesTab onNavigateToTab={setActiveTab} />}
          {activeTab === 'weekly' && <WeeklyTab />}
          {activeTab === 'transactions' && <TransactionsTab />}
          {activeTab === 'simulations' && <SimulationsTab />}
          {activeTab === 'calendar' && <CalendarTab />}
          {activeTab === 'savings' && <SavingsTab />}
          {activeTab === 'settings' && <SettingsTab />}
        </main>
      </div>

      <MobileBottomNav activeTab={activeTab} onTabChange={setActiveTab} />
      <QuickAddDialog />
      <AssistantPanel />
      {showOnboarding && <OnboardingModal onComplete={() => setShowOnboarding(false)} />}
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

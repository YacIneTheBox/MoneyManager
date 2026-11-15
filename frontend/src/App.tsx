import React, { useState } from 'react';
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
import { VaultLockModal } from './components/auth/VaultLockModal';

export const AppContent: React.FC = () => {
  const { vaultLocked } = useBudget();
  const [activeTab, setActiveTab] = useState<TabId>('dashboard');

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

      <Toast />
    </div>
  );
};

export const App: React.FC = () => {
  return (
    <BudgetProvider>
      <AppContent />
    </BudgetProvider>
  );
};

export default App;

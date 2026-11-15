import React from 'react';
import {
  BarChart3,
  CreditCard,
  Sparkles,
  CalendarDays,
  Target,
  Settings as SettingsIcon,
  Landmark,
} from 'lucide-react';

export type TabId =
  | 'dashboard'
  | 'transactions'
  | 'accounts'
  | 'simulations'
  | 'calendar'
  | 'savings'
  | 'settings';

interface NavigationTabsProps {
  activeTab: TabId;
  onTabChange: (tab: TabId) => void;
}

const TABS: { id: TabId; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { id: 'dashboard', label: 'Tableau de bord', icon: BarChart3 },
  { id: 'transactions', label: 'Transactions & Import', icon: CreditCard },
  { id: 'accounts', label: 'Comptes & Patrimoine', icon: Landmark },
  { id: 'simulations', label: 'Simulations & Avenir', icon: Sparkles },
  { id: 'calendar', label: 'Calendrier', icon: CalendarDays },
  { id: 'savings', label: 'Tirelires & Charges', icon: Target },
  { id: 'settings', label: 'Paramètres', icon: SettingsIcon },
];

export const NavigationTabs: React.FC<NavigationTabsProps> = ({
  activeTab,
  onTabChange,
}) => {
  return (
    <div className="border-b border-obsidian-800 bg-obsidian-900/60 backdrop-blur-sm">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex overflow-x-auto no-scrollbar gap-1 pt-1">
        {TABS.map((tab) => {
          const Icon = tab.icon;
          const isActive = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              onClick={() => onTabChange(tab.id)}
              className={`flex items-center gap-2 px-4 py-2.5 text-xs font-semibold rounded-t-lg transition border-b-2 whitespace-nowrap ${
                isActive
                  ? 'border-gold-400 text-gold-400 bg-gold-400/10'
                  : 'border-transparent text-slate-400 hover:text-slate-200 hover:bg-obsidian-800/40'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              <span>{tab.label}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
};

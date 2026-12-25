import React from 'react';
import {
  ArrowRightLeft,
  BarChart3,
  CalendarDays,
  CreditCard,
  Home,
  Landmark,
  LineChart,
  Plus,
  Settings as SettingsIcon,
  Target,
  Utensils,
} from 'lucide-react';
import { openQuickAdd } from '../common/quickAdd';
import { ProfileSwitcher } from './ProfileSwitcher';

export type TabId =
  | 'dashboard'
  | 'accounts'
  | 'transfers'
  | 'analyses'
  | 'weekly'
  | 'transactions'
  | 'simulations'
  | 'calendar'
  | 'savings'
  | 'settings';

export type NavIcon = React.ComponentType<{ className?: string }>;

export interface NavItem {
  id: TabId;
  label: string;
  shortLabel?: string;
  icon: NavIcon;
}

export const PRIMARY_TABS: NavItem[] = [
  { id: 'dashboard', label: 'Accueil', icon: Home },
  { id: 'analyses', label: 'Bilans', icon: BarChart3 },
  { id: 'accounts', label: 'Comptes', icon: Landmark },
  { id: 'transfers', label: 'Virements', icon: ArrowRightLeft },
];

export const SECONDARY_TABS: NavItem[] = [
  { id: 'weekly', label: 'Semaine & Menus', shortLabel: 'Semaine', icon: Utensils },
  { id: 'transactions', label: 'Opérations & Import', shortLabel: 'Opérations', icon: CreditCard },
  { id: 'savings', label: 'Tirelires & Charges', shortLabel: 'Tirelires', icon: Target },
  { id: 'simulations', label: 'Simulateur & Stress', shortLabel: 'Simulateur', icon: LineChart },
  { id: 'calendar', label: 'Calendrier', icon: CalendarDays },
  { id: 'settings', label: 'Paramètres', icon: SettingsIcon },
];

export const TAB_TITLES: Record<TabId, string> = {
  dashboard: 'Accueil',
  accounts: 'Comptes & Patrimoine',
  transfers: 'Virements internes',
  analyses: 'Bilans mensuels',
  weekly: 'Budgets Hebdo & Menus',
  transactions: 'Opérations & Import',
  savings: 'Tirelires & Charges fixes',
  simulations: 'Simulateur & Stress-Test',
  calendar: 'Calendrier budgétaire',
  settings: 'Paramètres & Coffre',
};

interface NavProps {
  activeTab: TabId;
  onTabChange: (tab: TabId) => void;
}

export const DesktopSidebar: React.FC<NavProps> = ({ activeTab, onTabChange }) => {
  return (
    <aside className="hidden lg:flex w-60 shrink-0 flex-col justify-between bg-obsidian-900 border-r border-obsidian-800 sticky top-0 h-screen p-4">
      <div className="space-y-5 overflow-y-auto no-scrollbar">
        <div className="space-y-3">
          <button
            type="button"
            onClick={() => onTabChange('dashboard')}
            className="flex items-center gap-2.5 px-1 text-left w-full rounded-xl"
          >
            <div className="w-9 h-9 rounded-xl bg-emerald-500 text-white flex items-center justify-center font-extrabold text-sm shrink-0">
              A
            </div>
            <div className="min-w-0">
              <p className="text-sm font-extrabold text-white tracking-tight truncate">Aura Money</p>
              <p className="text-xs text-slate-400 truncate">Registre local chiffré</p>
            </div>
          </button>

          <ProfileSwitcher />
        </div>

        <nav aria-label="Navigation principale" className="space-y-1">
          {PRIMARY_TABS.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onTabChange(item.id)}
                aria-current={active ? 'page' : undefined}
                className={`w-full min-h-[44px] px-3 rounded-xl flex items-center gap-2.5 text-xs font-bold ${
                  active
                    ? 'bg-emerald-500/15 text-emerald-400'
                    : 'text-slate-400 hover:text-white hover:bg-obsidian-850'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="pt-3 border-t border-obsidian-800 space-y-1">
          <p className="px-3 pb-1 text-xs font-semibold text-slate-400">Plus d&apos;écrans</p>
          {SECONDARY_TABS.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onTabChange(item.id)}
                aria-current={active ? 'page' : undefined}
                className={`w-full min-h-[40px] px-3 rounded-xl flex items-center gap-2.5 text-xs font-semibold ${
                  active
                    ? 'bg-emerald-500/15 text-emerald-400'
                    : 'text-slate-400 hover:text-white hover:bg-obsidian-850'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span className="truncate">{item.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="space-y-2.5 pt-3 border-t border-obsidian-800">
        <button
          type="button"
          onClick={openQuickAdd}
          className="btn-ink w-full min-h-[44px] px-3 rounded-xl bg-emerald-500 hover:bg-emerald-600 text-white text-xs font-bold flex items-center justify-center gap-2"
        >
          <Plus className="w-4 h-4" />
          Nouvelle opération
        </button>
        <div className="px-3 py-2.5 rounded-xl bg-obsidian-850 border border-obsidian-800 text-xs space-y-0.5">
          <p className="font-semibold text-white">Coffre local AES-256</p>
          <p className="text-slate-400">Chiffrement actif sur cet appareil</p>
        </div>
      </div>
    </aside>
  );
};

export const MobileBottomNav: React.FC<NavProps> = ({ activeTab, onTabChange }) => {
  return (
    <nav
      aria-label="Navigation mobile"
      className="fixed bottom-0 inset-x-0 z-40 lg:hidden bg-obsidian-900/95 backdrop-blur-md border-t border-obsidian-800 grid grid-cols-4 px-2 py-1.5"
    >
      {PRIMARY_TABS.map((item) => {
        const Icon = item.icon;
        const active = activeTab === item.id;
        return (
          <button
            key={item.id}
            type="button"
            onClick={() => onTabChange(item.id)}
            aria-current={active ? 'page' : undefined}
            className={`min-h-[48px] flex flex-col items-center justify-center gap-0.5 rounded-xl ${
              active ? 'text-emerald-400 bg-emerald-500/10' : 'text-slate-400 hover:text-white'
            }`}
          >
            <Icon className="w-5 h-5" />
            <span className="text-[11px] font-bold">{item.label}</span>
          </button>
        );
      })}
    </nav>
  );
};

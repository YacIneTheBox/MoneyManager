import React from 'react';
import {
  BarChart3,
  CreditCard,
  Sparkles,
  CalendarDays,
  Target,
  Settings as SettingsIcon,
  Landmark,
  Wallet,
  LineChart,
} from 'lucide-react';

/** Écrans de l'application (les liens internes ciblent un écran précis) */
export type TabId =
  | 'dashboard'
  | 'transactions'
  | 'accounts'
  | 'simulations'
  | 'calendar'
  | 'savings'
  | 'settings';

type Icon = React.ComponentType<{ className?: string }>;

interface Section {
  id: TabId;
  label: string;
  icon: Icon;
}

interface Group {
  label: string;
  icon: Icon;
  sections: Section[];
}

/** Onglets principaux : certains regroupent plusieurs écrans, affichés en sous-onglets */
export const NAV_GROUPS: Group[] = [
  { label: 'Tableau de bord', icon: BarChart3, sections: [{ id: 'dashboard', label: 'Tableau de bord', icon: BarChart3 }] },
  {
    label: 'Opérations',
    icon: CreditCard,
    sections: [{ id: 'transactions', label: 'Opérations & Import', icon: CreditCard }],
  },
  {
    label: 'Comptes & Épargne',
    icon: Wallet,
    sections: [
      { id: 'accounts', label: 'Comptes & Patrimoine', icon: Landmark },
      { id: 'savings', label: 'Tirelires & Charges fixes', icon: Target },
    ],
  },
  {
    label: 'Prévisions',
    icon: LineChart,
    sections: [
      { id: 'simulations', label: 'Simulations', icon: Sparkles },
      { id: 'calendar', label: 'Calendrier', icon: CalendarDays },
    ],
  },
  { label: 'Paramètres', icon: SettingsIcon, sections: [{ id: 'settings', label: 'Paramètres', icon: SettingsIcon }] },
];

export const groupOf = (tab: TabId): Group => NAV_GROUPS.find((g) => g.sections.some((s) => s.id === tab)) ?? NAV_GROUPS[0];

interface NavigationTabsProps {
  activeTab: TabId;
  onTabChange: (tab: TabId) => void;
}

export const NavigationTabs: React.FC<NavigationTabsProps> = ({ activeTab, onTabChange }) => {
  const activeGroup = groupOf(activeTab);
  // Mémorise le dernier sous-onglet ouvert dans chaque groupe
  const lastInGroup = React.useRef<Record<string, TabId>>({});
  lastInGroup.current[activeGroup.label] = activeTab;

  return (
    <div className="border-b border-obsidian-800 bg-obsidian-900/60 backdrop-blur-sm">
      <nav
        aria-label="Navigation principale"
        className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex overflow-x-auto no-scrollbar gap-1 pt-1"
      >
        {NAV_GROUPS.map((group) => {
          const Icon = group.icon;
          const isActive = group === activeGroup;
          return (
            <button
              key={group.label}
              onClick={() => onTabChange(lastInGroup.current[group.label] ?? group.sections[0].id)}
              aria-current={isActive ? 'page' : undefined}
              className={`flex items-center gap-2 px-4 py-2.5 text-xs font-semibold rounded-t-lg transition border-b-2 whitespace-nowrap ${
                isActive
                  ? 'border-gold-400 text-gold-400 bg-gold-400/10'
                  : 'border-transparent text-slate-400 hover:text-slate-200 hover:bg-obsidian-800/40'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              <span>{group.label}</span>
            </button>
          );
        })}
      </nav>

      {activeGroup.sections.length > 1 && (
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-2 flex gap-1.5 overflow-x-auto no-scrollbar">
          {activeGroup.sections.map((section) => {
            const Icon = section.icon;
            const isActive = section.id === activeTab;
            return (
              <button
                key={section.id}
                onClick={() => onTabChange(section.id)}
                aria-current={isActive ? 'page' : undefined}
                className={`flex items-center gap-1.5 px-3 py-1.5 text-[11px] font-semibold rounded-lg border transition whitespace-nowrap ${
                  isActive
                    ? 'bg-obsidian-800 text-white border-obsidian-700'
                    : 'border-transparent text-slate-400 hover:text-slate-200 hover:bg-obsidian-800/50'
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                {section.label}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
};

import React, { useEffect, useRef, useState } from 'react';
import {
  Eye,
  EyeOff,
  Lock,
  Monitor,
  Moon,
  Plus,
  RefreshCw,
  SlidersHorizontal,
  Sparkles,
  Sun,
} from 'lucide-react';
import { useBudget } from '../../context/BudgetContext';
import { openAssistant } from '../assistant/assistantEvents';
import { openQuickAdd } from '../common/quickAdd';
import { getStoredTheme, setStoredTheme, ThemeMode } from '../../utils/theme';
import { SECONDARY_TABS, TAB_TITLES, TabId } from './NavigationTabs';
import { ProfileSwitcher } from './ProfileSwitcher';

interface HeaderProps {
  activeTab: TabId;
  onTabChange: (tab: TabId) => void;
}

export const Header: React.FC<HeaderProps> = ({ activeTab, onTabChange }) => {
  const {
    budget,
    activeProfile,
    syncing,
    syncBudget,
    vaultHasPassword,
    lockVault,
    privacyMode,
    togglePrivacyMode,
  } = useBudget();
  const [themeMode, setThemeMode] = useState<ThemeMode>(() => getStoredTheme());
  const [toolsOpen, setToolsOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!toolsOpen) return;
    const onOutside = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setToolsOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setToolsOpen(false);
    document.addEventListener('mousedown', onOutside);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onOutside);
      document.removeEventListener('keydown', onKey);
    };
  }, [toolsOpen]);

  const cycleTheme = () => {
    const order: ThemeMode[] = ['light', 'dark', 'system'];
    const next = order[(order.indexOf(themeMode) + 1) % order.length];
    setThemeMode(next);
    setStoredTheme(next);
  };

  const themeLabel =
    themeMode === 'light'
      ? 'Thème Clair (passer en Sombre)'
      : themeMode === 'dark'
        ? 'Thème Sombre (passer en Auto OS)'
        : 'Thème Auto OS (passer en Clair)';

  const remainingDays = budget?.remaining_days_in_cycle;
  const btnClass =
    'min-h-[40px] min-w-[40px] px-2.5 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-800 text-slate-300 hover:text-white flex items-center justify-center';

  return (
    <header className="sticky top-0 z-30 h-14 bg-obsidian-900/95 backdrop-blur-md border-b border-obsidian-800">
      <div className="max-w-6xl mx-auto h-full px-4 sm:px-6 lg:px-8 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <button
            type="button"
            onClick={() => onTabChange('dashboard')}
            className="lg:hidden w-8 h-8 rounded-xl bg-emerald-500 text-white flex items-center justify-center font-extrabold text-xs shrink-0"
            aria-label="Accueil Aura Money"
          >
            A
          </button>
          <div className="flex items-center gap-2.5 min-w-0">
            <h1 className="text-sm sm:text-base font-extrabold tracking-tight text-white truncate">
              {TAB_TITLES[activeTab]}
            </h1>
            {remainingDays !== undefined && (
              <span className="hidden sm:inline-flex items-center px-2.5 py-0.5 rounded-lg text-xs font-semibold bg-emerald-500/15 text-emerald-400 tabular-nums shrink-0">
                {remainingDays} j avant paie
              </span>
            )}
            {activeProfile && (
              <span className="hidden lg:inline-flex items-center px-2 py-0.5 rounded-lg text-[11px] font-semibold bg-obsidian-850 border border-obsidian-800 text-slate-300 shrink-0">
                {activeProfile.name}
              </span>
            )}
          </div>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <div className="lg:hidden">
            <ProfileSwitcher compact />
          </div>
          <button
            type="button"
            onClick={openQuickAdd}
            title="Nouvelle opération (Ctrl+N)"
            className="lg:hidden btn-ink min-h-[40px] px-3 rounded-xl bg-emerald-500 hover:bg-emerald-600 text-white flex items-center gap-1 text-xs font-bold"
          >
            <Plus className="w-4 h-4" />
            <span>Ajouter</span>
          </button>

          <button
            type="button"
            onClick={openAssistant}
            title="Demander à Aura (Ctrl+K)"
            className="min-h-[40px] px-3 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 text-slate-200 border border-obsidian-800 flex items-center gap-1.5 text-xs font-semibold"
          >
            <Sparkles className="w-4 h-4 text-emerald-400" />
            <span className="hidden sm:inline">Aura IA</span>
            <kbd className="hidden xl:inline font-mono text-[11px] text-slate-400 ml-0.5">⌘K</kbd>
          </button>

          <button
            type="button"
            onClick={togglePrivacyMode}
            title={privacyMode ? 'Afficher les montants' : 'Masquer les montants'}
            aria-label={privacyMode ? 'Afficher les montants' : 'Masquer les montants'}
            aria-pressed={privacyMode}
            className={btnClass}
          >
            {privacyMode ? <EyeOff className="w-4 h-4 text-emerald-400" /> : <Eye className="w-4 h-4" />}
          </button>

          <button
            type="button"
            onClick={cycleTheme}
            title={themeLabel}
            aria-label={themeLabel}
            className={btnClass}
          >
            {themeMode === 'light' ? (
              <Sun className="w-4 h-4" />
            ) : themeMode === 'dark' ? (
              <Moon className="w-4 h-4" />
            ) : (
              <Monitor className="w-4 h-4" />
            )}
          </button>

          {vaultHasPassword && (
            <button
              type="button"
              onClick={() => void lockVault()}
              title="Verrouiller Aura Vault"
              aria-label="Verrouiller Aura Vault"
              className="min-h-[40px] min-w-[40px] rounded-xl bg-amber-500/15 hover:bg-amber-500/25 text-amber-400 border border-amber-500/30 flex items-center justify-center"
            >
              <Lock className="w-4 h-4" />
            </button>
          )}

          <button
            type="button"
            onClick={() => void syncBudget()}
            disabled={syncing}
            title={syncing ? 'Actualisation…' : 'Actualiser les comptes'}
            aria-label="Actualiser les comptes"
            className={`${btnClass} disabled:opacity-50 relative`}
          >
            <RefreshCw className={`w-4 h-4 ${syncing ? 'animate-spin text-emerald-400' : ''}`} />
            <span
              className={`absolute top-1.5 right-1.5 w-1.5 h-1.5 rounded-full ${
                syncing ? 'bg-amber-500' : 'bg-emerald-500'
              }`}
            />
          </button>

          <div ref={menuRef} className="relative lg:hidden">
            <button
              type="button"
              onClick={() => setToolsOpen((v) => !v)}
              aria-expanded={toolsOpen}
              aria-label="Plus d'écrans"
              className={btnClass}
            >
              <SlidersHorizontal className="w-4 h-4" />
            </button>
            {toolsOpen && (
              <div className="origin-top-right absolute right-0 mt-2 w-56 rounded-xl bg-obsidian-900 border border-obsidian-800 shadow-2xl p-1.5 space-y-1 z-50 animate-toast-in">
                {SECONDARY_TABS.map((item) => {
                  const Icon = item.icon;
                  const active = activeTab === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => {
                        setToolsOpen(false);
                        onTabChange(item.id);
                      }}
                      className={`w-full min-h-[42px] px-3 rounded-xl flex items-center gap-2.5 text-xs font-semibold ${
                        active
                          ? 'bg-emerald-500/15 text-emerald-400'
                          : 'text-slate-300 hover:bg-obsidian-850 hover:text-white'
                      }`}
                    >
                      <Icon className="w-4 h-4 shrink-0" />
                      <span>{item.label}</span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      </div>
    </header>
  );
};

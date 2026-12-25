export type ThemeMode = 'light' | 'dark' | 'system';

const THEME_KEY = 'aura_theme_mode';
export const AURA_THEME_EVENT = 'aurathemechange';

export function getStoredTheme(): ThemeMode {
  try {
    const raw = localStorage.getItem(THEME_KEY);
    if (raw === 'light' || raw === 'dark' || raw === 'system') return raw;
  } catch {
    // ignore
  }
  return 'light';
}

export function resolveEffectiveTheme(mode: ThemeMode): 'light' | 'dark' {
  if (mode === 'light' || mode === 'dark') return mode;
  if (typeof window !== 'undefined' && window.matchMedia?.('(prefers-color-scheme: dark)').matches) {
    return 'dark';
  }
  return 'light';
}

export function applyThemeToDocument(mode: ThemeMode): 'light' | 'dark' {
  const effective = resolveEffectiveTheme(mode);
  if (typeof document !== 'undefined') {
    const root = document.documentElement;
    if (effective === 'dark') {
      root.classList.remove('theme-nordic');
      root.classList.add('theme-dark', 'dark');
    } else {
      root.classList.remove('theme-dark', 'dark');
      root.classList.add('theme-nordic');
    }
    if (typeof window !== 'undefined') {
      window.dispatchEvent(new CustomEvent(AURA_THEME_EVENT, { detail: { mode, effective } }));
    }
  }
  return effective;
}

export function setStoredTheme(mode: ThemeMode): 'light' | 'dark' {
  try {
    localStorage.setItem(THEME_KEY, mode);
  } catch {
    // ignore
  }
  return applyThemeToDocument(mode);
}

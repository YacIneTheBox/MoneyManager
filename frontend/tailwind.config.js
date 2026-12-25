/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Plus Jakarta Sans"', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'monospace'],
      },
      colors: {
        // Variables CSS dynamiques : Nordique Clair (Vert Forêt) <-> Obsidian Sombre (Or)
        gold: {
          50: 'rgb(var(--c-gold-50) / <alpha-value>)',
          100: 'rgb(var(--c-gold-100) / <alpha-value>)',
          200: 'rgb(var(--c-gold-200) / <alpha-value>)',
          300: 'rgb(var(--c-gold-300) / <alpha-value>)',
          400: 'rgb(var(--c-gold-400) / <alpha-value>)',
          500: 'rgb(var(--c-gold-500) / <alpha-value>)',
          600: 'rgb(var(--c-gold-600) / <alpha-value>)',
          700: 'rgb(var(--c-gold-700) / <alpha-value>)',
          800: 'rgb(var(--c-gold-800) / <alpha-value>)',
          900: 'rgb(var(--c-gold-900) / <alpha-value>)',
        },
        obsidian: {
          950: 'rgb(var(--c-obs-950) / <alpha-value>)',
          900: 'rgb(var(--c-obs-900) / <alpha-value>)',
          850: 'rgb(var(--c-obs-850) / <alpha-value>)',
          800: 'rgb(var(--c-obs-800) / <alpha-value>)',
          750: 'rgb(var(--c-obs-750) / <alpha-value>)',
          700: 'rgb(var(--c-obs-700) / <alpha-value>)',
          600: 'rgb(var(--c-obs-600) / <alpha-value>)',
          500: 'rgb(var(--c-obs-500) / <alpha-value>)',
        },
        ink: {
          900: '#14181F',
          700: '#334155',
          500: '#64748B',
        },
      },
      boxShadow: {
        'gold-glow': '0 8px 24px -8px rgba(20, 108, 67, 0.22)',
        'gold-subtle': '0 1px 3px rgba(20, 24, 31, 0.04), 0 8px 24px -12px rgba(20, 24, 31, 0.08)',
        'card-dark': '0 1px 3px rgba(20, 24, 31, 0.04), 0 8px 24px -12px rgba(20, 24, 31, 0.08)',
      },
    },
  },
  plugins: [],
};

import React, { useEffect } from 'react';
import { useBudget } from '../../context/BudgetContext';
import { AlertCircle, CheckCircle2, Info, X } from 'lucide-react';

export const Toast: React.FC = () => {
  const { notification, clearNotification } = useBudget();

  useEffect(() => {
    if (!notification) return;
    const timer = setTimeout(() => {
      clearNotification();
    }, 4500);
    return () => clearTimeout(timer);
  }, [notification, clearNotification]);

  if (!notification) return null;

  const bgStyles = {
    success: 'bg-emerald-950/90 border-emerald-500/30 text-emerald-300',
    error: 'bg-rose-950/90 border-rose-500/30 text-rose-300',
    info: 'bg-obsidian-850/90 border-gold-400/30 text-gold-300',
  }[notification.type];

  const IconComponent = {
    success: CheckCircle2,
    error: AlertCircle,
    info: Info,
  }[notification.type];

  return (
    <div
      role="alert"
      className={`fixed bottom-6 right-6 z-50 flex items-center gap-3 px-4 py-3 rounded-xl border backdrop-blur-md shadow-2xl transition-all duration-300 animate-slide-up ${bgStyles}`}
    >
      <IconComponent className="w-4 h-4 shrink-0" />
      <span className="text-xs font-medium max-w-sm">{notification.message}</span>
      <button
        onClick={clearNotification}
        className="p-1 rounded hover:bg-white/10 transition text-slate-400 hover:text-white"
        aria-label="Fermer"
      >
        <X className="w-3.5 h-3.5" />
      </button>
    </div>
  );
};

import React, { useEffect, useState } from 'react';
import { NotificationItem, useBudget } from '../../context/BudgetContext';
import { AlertCircle, CheckCircle2, Info, X } from 'lucide-react';

const STYLES = {
  success: 'bg-emerald-950/90 border-emerald-500/30 text-emerald-300',
  error: 'bg-rose-950/90 border-rose-500/30 text-rose-300',
  info: 'bg-obsidian-850/90 border-gold-400/30 text-gold-300',
};

const ICONS = {
  success: CheckCircle2,
  error: AlertCircle,
  info: Info,
};

// Les erreurs et les notifications avec action restent plus longtemps à l'écran
const durationFor = (n: NotificationItem) => (n.action ? 8000 : n.type === 'error' ? 7000 : 4500);

const ToastItem: React.FC<{ item: NotificationItem; onDismiss: (id: number, viaAction?: boolean) => void }> = ({ item, onDismiss }) => {
  const [paused, setPaused] = useState(false);

  useEffect(() => {
    if (paused) return;
    const timer = setTimeout(() => onDismiss(item.id), durationFor(item));
    return () => clearTimeout(timer);
  }, [item, paused, onDismiss]);

  const Icon = ICONS[item.type];

  return (
    <div
      role={item.type === 'error' ? 'alert' : 'status'}
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      className={`pointer-events-auto flex items-center gap-3 pl-4 pr-2 py-3 rounded-xl border backdrop-blur-md shadow-2xl animate-toast-in ${STYLES[item.type]}`}
    >
      <Icon className="w-4 h-4 shrink-0" />
      <span className="text-xs font-medium max-w-sm flex-1">{item.message}</span>
      {item.action && (
        <button
          onClick={async () => {
            onDismiss(item.id, true);
            await item.action?.onClick();
          }}
          className="text-xs font-bold px-2.5 py-1 rounded-lg bg-white/10 hover:bg-white/20 text-white transition shrink-0"
        >
          {item.action.label}
        </button>
      )}
      <button
        onClick={() => onDismiss(item.id)}
        className="p-1 rounded hover:bg-white/10 transition text-slate-400 hover:text-white shrink-0"
        aria-label="Fermer"
      >
        <X className="w-3.5 h-3.5" />
      </button>
    </div>
  );
};

export const Toast: React.FC = () => {
  const { notifications, dismissNotification } = useBudget();
  if (notifications.length === 0) return null;

  return (
    <div className="fixed bottom-24 right-6 z-[60] flex flex-col items-end gap-2 pointer-events-none">
      {notifications.map((n) => (
        <ToastItem key={n.id} item={n} onDismiss={dismissNotification} />
      ))}
    </div>
  );
};

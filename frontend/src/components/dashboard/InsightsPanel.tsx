import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  PlusCircle,
  RefreshCw,
  Repeat,
  Split,
  Tag,
  TrendingUp,
} from 'lucide-react';
import { api } from '../../services/api';
import { BudgetInsightsResponse, DetectedSubscription } from '../../types';
import { useBudget } from '../../context/BudgetContext';

export const InsightsPanel: React.FC = () => {
  const { transactions, fixedBills, refreshAll, showNotification } = useBudget();
  const [insights, setInsights] = useState<BudgetInsightsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [addingMerchant, setAddingMerchant] = useState<string | null>(null);
  const [settlingId, setSettlingId] = useState<number | null>(null);

  const load = async () => {
    try {
      setLoading(true);
      const data = await api.getBudgetInsights();
      setInsights(data);
    } catch {
      // Silencieux si la base est vide ou verrouillée
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [transactions.length, fixedBills.length]);

  const handleTrackSubscription = async (sub: DetectedSubscription) => {
    try {
      setAddingMerchant(sub.merchant);
      await api.createFixedBill({
        name: sub.merchant,
        amount: sub.last_amount,
        category: sub.category,
        is_active: true,
      });
      showNotification(`« ${sub.merchant} » (${sub.last_amount.toFixed(2)} €/mois) ajouté aux charges fixes.`, 'success');
      await refreshAll();
      await load();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : "Impossible d'ajouter la charge fixe.", 'error');
    } finally {
      setAddingMerchant(null);
    }
  };

  const handleSettleAdvance = async (advId: number, merchant: string, amount: number) => {
    try {
      setSettlingId(advId);
      await api.settleAdvance(advId);
      showNotification(`Avance remboursée (+${amount.toFixed(2)} € recrédités) : ${merchant}`, 'success');
      await refreshAll();
      await load();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Impossible de solder cette avance.', 'error');
    } finally {
      setSettlingId(null);
    }
  };

  if (!insights) return null;

  const activeAlerts = insights.category_alerts.filter((a) => a.status !== 'ok');
  const untrackedSubs = insights.detected_subscriptions.filter(
    (s) => !s.already_in_fixed_bills || s.price_increase_percent
  );
  const pendingAdvances = insights.pending_advances ?? [];
  const hasContent =
    activeAlerts.length > 0 ||
    untrackedSubs.length > 0 ||
    pendingAdvances.length > 0 ||
    insights.tags_summary.length > 0 ||
    insights.refunds_total_cycle > 0;

  if (!hasContent) return null;

  return (
    <section className="bg-obsidian-900 border border-obsidian-800 rounded-3xl p-6 space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-sm font-bold text-white flex items-center gap-2">
            <TrendingUp className="w-4 h-4 text-gold-400" />
            Radar budgétaire, avances &amp; abonnements
          </h3>
          <p className="text-xs text-slate-400">
            Détection automatique des dérives, avances en attente de remboursement, abonnements récurrents et tags.
          </p>
        </div>
        <button
          type="button"
          onClick={load}
          disabled={loading}
          className="p-2 rounded-full text-slate-400 hover:text-gold-400 hover:bg-obsidian-850 transition"
          title="Actualiser le radar"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
        </button>
      </div>

      {pendingAdvances.length > 0 && (
        <div className="space-y-2">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
            <Split className="w-3.5 h-3.5 text-gold-400" />
            Avances à récupérer ({(insights.pending_advances_total ?? 0).toFixed(2)} €)
          </p>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {pendingAdvances.map((adv) => (
              <div
                key={adv.id}
                className="flex items-center justify-between gap-3 p-3 rounded-2xl bg-obsidian-850 border border-obsidian-800"
              >
                <div className="min-w-0">
                  <p className="text-xs font-semibold text-white truncate">{adv.clean_merchant}</p>
                  <p className="text-[11px] text-slate-400">
                    {adv.date} · <strong className="font-mono text-white">{adv.amount.toFixed(2)} €</strong> hors budget
                  </p>
                </div>
                <button
                  type="button"
                  disabled={settlingId === adv.id}
                  onClick={() => void handleSettleAdvance(adv.id, adv.clean_merchant, adv.amount)}
                  className="btn-ink shrink-0 inline-flex items-center gap-1 text-[11px] font-bold px-3 py-1.5 rounded-full bg-gold-500 hover:bg-gold-600 text-white transition disabled:opacity-50"
                >
                  <Check className="w-3.5 h-3.5" />
                  Remboursé
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {activeAlerts.length > 0 && (
        <div className="space-y-2">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Enveloppes en vigilance
          </p>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {activeAlerts.slice(0, 4).map((alert) => (
              <div
                key={alert.category}
                className={`flex items-start gap-2.5 p-3 rounded-2xl border text-xs ${
                  alert.status === 'overrun'
                    ? 'bg-rose-950/25 border-rose-500/30 text-rose-200'
                    : 'bg-amber-950/25 border-amber-500/30 text-amber-200'
                }`}
              >
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold">{alert.category_label}</p>
                  <p className="text-[11px] opacity-90 mt-0.5">{alert.message}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {untrackedSubs.length > 0 && (
        <div className="space-y-2">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
            <Repeat className="w-3.5 h-3.5 text-gold-400" />
            Abonnements &amp; récurrences détectés
          </p>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {untrackedSubs.slice(0, 4).map((sub) => (
              <div
                key={sub.merchant}
                className="flex items-center justify-between gap-3 p-3 rounded-2xl bg-obsidian-850 border border-obsidian-800"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <p className="text-xs font-semibold text-slate-100 truncate">{sub.merchant}</p>
                    {sub.price_increase_percent && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-rose-500/20 text-rose-300 font-semibold">
                        +{sub.price_increase_percent} %
                      </span>
                    )}
                  </div>
                  <p className="text-[11px] text-slate-400">
                    {sub.last_amount.toFixed(2)} € · {sub.occurrence_count} occurrence
                    {sub.occurrence_count > 1 ? 's' : ''}
                  </p>
                </div>
                {!sub.already_in_fixed_bills ? (
                  <button
                    type="button"
                    disabled={addingMerchant === sub.merchant}
                    onClick={() => void handleTrackSubscription(sub)}
                    className="shrink-0 inline-flex items-center gap-1 text-[11px] font-semibold px-2.5 py-1.5 rounded-full bg-gold-500/15 text-gold-400 border border-gold-400/30 hover:bg-gold-500/25 transition disabled:opacity-50"
                  >
                    <PlusCircle className="w-3.5 h-3.5" />
                    Suivre
                  </button>
                ) : (
                  <span className="shrink-0 inline-flex items-center gap-1 text-[10px] text-emerald-400">
                    <CheckCircle2 className="w-3.5 h-3.5" /> Suivi
                  </span>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {(insights.refunds_total_cycle > 0 || insights.tags_summary.length > 0) && (
        <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-obsidian-800/80">
          {insights.refunds_total_cycle > 0 && (
            <span className="text-xs px-2.5 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 font-medium">
              Remboursements du cycle : +{insights.refunds_total_cycle.toFixed(2)} €
            </span>
          )}
          {insights.tags_summary.slice(0, 6).map((t) => (
            <span
              key={t.tag}
              className="inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded-full bg-obsidian-850 border border-obsidian-750 text-slate-300"
            >
              <Tag className="w-3 h-3 text-gold-400" />#{t.tag} · {t.total.toFixed(2)} €
            </span>
          ))}
        </div>
      )}
    </section>
  );
};

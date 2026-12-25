import React, { useState } from 'react';
import { ArrowRight, CheckCircle2, Loader2, Sparkles, Wand2, X } from 'lucide-react';
import { api } from '../../services/api';
import { CategoryType } from '../../types';
import { useBudget } from '../../context/BudgetContext';

interface OnboardingModalProps {
  onComplete: () => void;
}

export const OnboardingModal: React.FC<OnboardingModalProps> = ({ onComplete }) => {
  const { refreshAll, showNotification } = useBudget();
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [busy, setBusy] = useState(false);

  const [income, setIncome] = useState('2400');
  const [payday, setPayday] = useState('1');
  const [balance, setBalance] = useState('1450');
  const [savingsPct, setSavingsPct] = useState('20');
  const [livretBalance, setLivretBalance] = useState('');
  const [rentAmount, setRentAmount] = useState('750');
  const [telecomAmount, setTelecomAmount] = useState('39');

  const handleLoadDemo = async () => {
    try {
      setBusy(true);
      const res = await api.seedDemoData();
      await refreshAll();
      showNotification(
        `Mode démo activé : ${res.transactions_created} opérations, charges fixes et enveloppes chargées !`,
        'success'
      );
      onComplete();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Impossible de charger la démo.', 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleSkip = async () => {
    try {
      setBusy(true);
      await api.skipOnboarding();
      onComplete();
    } catch {
      onComplete();
    } finally {
      setBusy(false);
    }
  };

  const handleFinish = async (e: React.FormEvent) => {
    e.preventDefault();
    const parsedIncome = parseFloat(income) || 2000;
    const parsedPayday = Math.max(1, Math.min(31, parseInt(payday, 10) || 1));
    const parsedBalance = parseFloat(balance) || 0;
    const parsedSavPct = Math.max(0, Math.min(80, parseFloat(savingsPct) || 0));
    const parsedLivret = livretBalance.trim() ? parseFloat(livretBalance) : null;

    const bills: { name: string; amount: number; category: CategoryType }[] = [];
    if ((parseFloat(rentAmount) || 0) > 0) {
      bills.push({ name: 'Loyer & logement', amount: parseFloat(rentAmount), category: 'Utilities' });
    }
    if ((parseFloat(telecomAmount) || 0) > 0) {
      bills.push({ name: 'Internet & mobile', amount: parseFloat(telecomAmount), category: 'Utilities' });
    }

    try {
      setBusy(true);
      await api.completeOnboarding({
        monthly_income: parsedIncome,
        payday_day: parsedPayday,
        current_bank_balance: parsedBalance,
        savings_target_percent: parsedSavPct,
        fixed_bills_items: bills,
        savings_account_balance: parsedLivret,
      });
      await refreshAll();
      showNotification('Bienvenue sur Aura Money ! Ton budget est configuré.', 'success');
      onComplete();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Configuration impossible.', 'error');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-obsidian-950/70 backdrop-blur-sm p-4 animate-fade-in">
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Bienvenue sur Aura Money"
        className="w-full max-w-xl bg-obsidian-900 border border-obsidian-800 rounded-3xl p-6 sm:p-8 shadow-2xl space-y-6"
      >
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-11 h-11 rounded-full bg-gold-500 text-white flex items-center justify-center font-extrabold text-base shadow-sm">
              A
            </div>
            <div>
              <span className="text-[11px] font-semibold uppercase tracking-wider text-gold-400">
                Étape {step} sur 3 · 100 % local &amp; chiffré
              </span>
              <h2 className="text-xl font-extrabold text-white">Bienvenue sur Aura Money</h2>
            </div>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleSkip()}
            className="p-1.5 rounded-full text-slate-400 hover:text-white hover:bg-obsidian-850"
            title="Passer l'introduction"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Option rapide Mode Démo dès l'étape 1 */}
        {step === 1 && (
          <div className="p-4 rounded-2xl bg-obsidian-850 border border-obsidian-800 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="text-xs">
              <p className="font-bold text-white flex items-center gap-1.5">
                <Wand2 className="w-4 h-4 text-gold-400" />
                Tu veux d'abord tester l'application ?
              </p>
              <p className="text-slate-400 mt-0.5">
                Charge un exemple réaliste (opérations, enveloppes, tirelires, abonnements) en 1 clic.
              </p>
            </div>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleLoadDemo()}
              className="btn-ink shrink-0 inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-gold-500 hover:bg-gold-600 text-white text-xs font-bold transition disabled:opacity-50"
            >
              {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
              Explorer en démo
            </button>
          </div>
        )}

        <form onSubmit={handleFinish} className="space-y-5 text-xs">
          {step === 1 && (
            <div className="space-y-4">
              <p className="text-slate-400">
                Indique ton revenu mensuel et le jour où tombe ta paie pour caler automatiquement tes cycles budgétaires.
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block font-semibold text-slate-200 mb-1.5">Revenu mensuel net (€)</label>
                  <input
                    type="number"
                    min="1"
                    step="50"
                    value={income}
                    onChange={(e) => setIncome(e.target.value)}
                    className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3.5 py-2.5 text-sm font-mono font-bold text-white outline-none focus:border-gold-400"
                  />
                </div>
                <div>
                  <label className="block font-semibold text-slate-200 mb-1.5">Jour de paie (1 à 31)</label>
                  <input
                    type="number"
                    min="1"
                    max="31"
                    value={payday}
                    onChange={(e) => setPayday(e.target.value)}
                    className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3.5 py-2.5 text-sm font-mono font-bold text-white outline-none focus:border-gold-400"
                  />
                </div>
              </div>
            </div>
          )}

          {step === 2 && (
            <div className="space-y-4">
              <p className="text-slate-400">
                Renseigne ton solde courant actuel et la part de ton revenu que tu souhaites mettre à l'abri chaque mois.
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block font-semibold text-slate-200 mb-1.5">Solde compte courant (€)</label>
                  <input
                    type="number"
                    step="10"
                    value={balance}
                    onChange={(e) => setBalance(e.target.value)}
                    className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3.5 py-2.5 text-sm font-mono font-bold text-white outline-none focus:border-gold-400"
                  />
                </div>
                <div>
                  <label className="block font-semibold text-slate-200 mb-1.5">Épargne protégée (%)</label>
                  <input
                    type="number"
                    min="0"
                    max="80"
                    value={savingsPct}
                    onChange={(e) => setSavingsPct(e.target.value)}
                    className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3.5 py-2.5 text-sm font-mono font-bold text-white outline-none focus:border-gold-400"
                  />
                </div>
              </div>
              <div>
                <label className="block font-semibold text-slate-200 mb-1.5">
                  Épargne existante — Livret A (optionnel, hors budget quotidien)
                </label>
                <input
                  type="number"
                  min="0"
                  step="100"
                  value={livretBalance}
                  onChange={(e) => setLivretBalance(e.target.value)}
                  placeholder="Ex : 3500"
                  className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3.5 py-2.5 text-sm font-mono text-white outline-none focus:border-gold-400"
                />
              </div>
            </div>
          )}

          {step === 3 && (
            <div className="space-y-4">
              <p className="text-slate-400">
                Ajoute tes deux principales charges fixes mensuelles (tu pourras les compléter à tout moment).
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block font-semibold text-slate-200 mb-1.5">Loyer / Crédit logement (€)</label>
                  <input
                    type="number"
                    min="0"
                    step="10"
                    value={rentAmount}
                    onChange={(e) => setRentAmount(e.target.value)}
                    className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3.5 py-2.5 text-sm font-mono font-bold text-white outline-none focus:border-gold-400"
                  />
                </div>
                <div>
                  <label className="block font-semibold text-slate-200 mb-1.5">Internet &amp; Mobile (€)</label>
                  <input
                    type="number"
                    min="0"
                    step="1"
                    value={telecomAmount}
                    onChange={(e) => setTelecomAmount(e.target.value)}
                    className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3.5 py-2.5 text-sm font-mono font-bold text-white outline-none focus:border-gold-400"
                  />
                </div>
              </div>
            </div>
          )}

          <div className="flex items-center justify-between pt-3 border-t border-obsidian-800">
            {step > 1 ? (
              <button
                type="button"
                onClick={() => setStep((s) => (s === 3 ? 2 : 1))}
                className="px-4 py-2 rounded-full text-slate-400 hover:text-white font-semibold"
              >
                ← Retour
              </button>
            ) : (
              <button
                type="button"
                onClick={() => void handleSkip()}
                className="px-3 py-2 text-slate-400 hover:text-white font-medium"
              >
                Passer pour l'instant
              </button>
            )}

            {step < 3 ? (
              <button
                type="button"
                onClick={() => setStep((s) => (s === 1 ? 2 : 3))}
                className="btn-ink inline-flex items-center gap-1.5 px-5 py-2.5 rounded-full bg-[#14181F] text-white font-bold transition"
              >
                Continuer <ArrowRight className="w-4 h-4" />
              </button>
            ) : (
              <button
                type="submit"
                disabled={busy}
                className="btn-ink inline-flex items-center gap-1.5 px-5 py-2.5 rounded-full bg-gold-500 hover:bg-gold-600 text-white font-bold transition disabled:opacity-50"
              >
                {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : <CheckCircle2 className="w-4 h-4" />}
                Lancer mon budget
              </button>
            )}
          </div>
        </form>
      </div>
    </div>
  );
};

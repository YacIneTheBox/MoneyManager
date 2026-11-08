import React, { useState } from 'react';
import { useBudget } from '../../context/BudgetContext';
import { api } from '../../services/api';
import {
  BalancePredictionResponse,
  PurchaseCheckResponse,
  StressTestResponse,
} from '../../types';
import {
  Sparkles,
  ShieldAlert,
  TrendingDown,
  CheckCircle,
  AlertTriangle,
  XCircle,
  ArrowRight,
  Flame,
  Calendar,
  Layers,
  Activity,
} from 'lucide-react';

export const SimulationsTab: React.FC = () => {
  const { settings, budget, syncBudget, showNotification } = useBudget();
  const [activeSubTab, setActiveSubTab] = useState<'purchase' | 'stress' | 'projection'>('purchase');

  // 1. Simulateur d'achat
  const [purchaseItem, setPurchaseItem] = useState('');
  const [purchaseAmount, setPurchaseAmount] = useState('');
  const [purchaseLoading, setPurchaseLoading] = useState(false);
  const [purchaseResult, setPurchaseResult] = useState<PurchaseCheckResponse | null>(null);

  // 2. Stress-testing
  const [stressScenario, setStressScenario] = useState('Scénario Imprévu');
  const [stressExpense, setStressExpense] = useState('450');
  const [stressFixedDelta, setStressFixedDelta] = useState('0');
  const [stressIncomeDelta, setStressIncomeDelta] = useState('0');
  const [stressHorizon, setStressHorizon] = useState('60');
  const [stressLoading, setStressLoading] = useState(false);
  const [stressResult, setStressResult] = useState<StressTestResponse | null>(null);

  // 3. Projection
  const [targetDate, setTargetDate] = useState(() => {
    const d = new Date();
    d.setMonth(d.getMonth() + 3);
    return d.toISOString().split('T')[0];
  });
  const [predictionLoading, setPredictionLoading] = useState(false);
  const [predictionResult, setPredictionResult] = useState<BalancePredictionResponse | null>(null);

  // --- ACTIONS 1: ACHAT ---
  const handleCheckPurchase = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!purchaseItem.trim() && !purchaseAmount) return;

    try {
      setPurchaseLoading(true);
      const amt = purchaseAmount ? parseFloat(purchaseAmount) : undefined;
      const res = await api.checkPurchase(purchaseItem, amt);
      setPurchaseResult(res);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de simulation', 'error');
    } finally {
      setPurchaseLoading(false);
    }
  };

  const handleConvertPurchaseToTransaction = async () => {
    if (!purchaseResult) return;
    try {
      await api.classifyTransaction(
        `${purchaseResult.item_name} ${purchaseResult.purchase_amount.toFixed(2)}€`
      );
      showNotification('Achat converti en dépense réelle', 'success');
      setPurchaseResult(null);
      setPurchaseItem('');
      setPurchaseAmount('');
      await syncBudget();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de conversion', 'error');
    }
  };

  // --- ACTIONS 2: STRESS-TEST ---
  const applyStressPreset = (
    name: string,
    expense: string,
    fixedDelta: string,
    incomeDelta: string
  ) => {
    setStressScenario(name);
    setStressExpense(expense);
    setStressFixedDelta(fixedDelta);
    setStressIncomeDelta(incomeDelta);
  };

  const handleRunStressTest = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setStressLoading(true);
      const res = await api.runStressTest({
        scenario_name: stressScenario,
        unexpected_expense: parseFloat(stressExpense) || 0,
        fixed_bills_delta: parseFloat(stressFixedDelta) || 0,
        income_delta: parseFloat(stressIncomeDelta) || 0,
        horizon_days: parseInt(stressHorizon, 10) || 60,
      });
      setStressResult(res);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de stress-test', 'error');
    } finally {
      setStressLoading(false);
    }
  };

  // --- ACTIONS 3: PROJECTION ---
  const handlePredictBalance = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!settings) return;
    try {
      setPredictionLoading(true);
      const res = await api.predictBalance({
        current_bank_balance: settings.current_bank_balance,
        target_date: targetDate,
        monthly_income: settings.monthly_income,
        savings_target_percent: settings.savings_target_percent,
        fixed_bills: settings.fixed_bills,
        payday_day: settings.payday_day,
      });
      setPredictionResult(res);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de projection', 'error');
    } finally {
      setPredictionLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* SOUS-NAVIGATION DES SIMULATIONS */}
      <div className="flex items-center gap-2 border-b border-obsidian-800 pb-3">
        <button
          onClick={() => setActiveSubTab('purchase')}
          className={`flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold transition ${
            activeSubTab === 'purchase'
              ? 'bg-gold-400/20 text-gold-300 border border-gold-400/40'
              : 'bg-obsidian-850 text-slate-400 hover:text-white border border-obsidian-750'
          }`}
        >
          <Sparkles className="w-3.5 h-3.5" />
          <span>Simulateur d'Achat Instantané</span>
        </button>

        <button
          onClick={() => setActiveSubTab('stress')}
          className={`flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold transition ${
            activeSubTab === 'stress'
              ? 'bg-gold-400/20 text-gold-300 border border-gold-400/40'
              : 'bg-obsidian-850 text-slate-400 hover:text-white border border-obsidian-750'
          }`}
        >
          <ShieldAlert className="w-3.5 h-3.5" />
          <span>Stress-Testing (60 Jours)</span>
        </button>

        <button
          onClick={() => setActiveSubTab('projection')}
          className={`flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold transition ${
            activeSubTab === 'projection'
              ? 'bg-gold-400/20 text-gold-300 border border-gold-400/40'
              : 'bg-obsidian-850 text-slate-400 hover:text-white border border-obsidian-750'
          }`}
        >
          <TrendingDown className="w-3.5 h-3.5" />
          <span>Projection de Trésorerie Future</span>
        </button>
      </div>

      {/* ==================================================================== */}
      {/* 1. SIMULATEUR D'ACHAT */}
      {/* ==================================================================== */}
      {activeSubTab === 'purchase' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Formulaire */}
          <div className="lg:col-span-5 bg-obsidian-900 rounded-2xl p-6 border border-obsidian-800 space-y-4">
            <div>
              <h3 className="font-bold text-sm text-white flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-gold-400" />
                "Puis-je me le permettre ?"
              </h3>
              <p className="text-xs text-slate-400 mt-1">
                Testez un achat potentiel avant de sortir votre carte : évaluez la pénalité sur votre budget journalier et le retard sur vos projets d'épargne.
              </p>
            </div>

            <form onSubmit={handleCheckPurchase} className="space-y-4 pt-2">
              <div>
                <label className="text-xs font-semibold text-slate-300 block mb-1">
                  Article ou Projet
                </label>
                <input
                  type="text"
                  value={purchaseItem}
                  onChange={(e) => setPurchaseItem(e.target.value)}
                  placeholder="Ex: Veste en cuir, Casque audio, Restaurant chic..."
                  className="w-full bg-obsidian-950 border border-obsidian-750 focus:border-gold-400 text-xs text-white rounded-xl px-3.5 py-2.5 outline-none"
                />
              </div>

              <div>
                <label className="text-xs font-semibold text-slate-300 block mb-1">
                  Montant en Euros (€)
                </label>
                <input
                  type="number"
                  step="0.01"
                  value={purchaseAmount}
                  onChange={(e) => setPurchaseAmount(e.target.value)}
                  placeholder="Ex: 95.00"
                  className="w-full bg-obsidian-950 border border-obsidian-750 focus:border-gold-400 text-xs text-white rounded-xl px-3.5 py-2.5 outline-none font-mono"
                />
              </div>

              <button
                type="submit"
                disabled={purchaseLoading || (!purchaseItem && !purchaseAmount)}
                className="w-full py-3 rounded-xl bg-gradient-to-r from-gold-500 to-gold-400 hover:from-gold-400 hover:to-amber-300 text-obsidian-950 font-bold text-xs flex items-center justify-center gap-2 shadow-lg shadow-gold-500/20 transition disabled:opacity-50"
              >
                <Sparkles className="w-3.5 h-3.5" />
                <span>{purchaseLoading ? 'Calcul de l’impact domino...' : 'Simuler cet achat'}</span>
              </button>
            </form>
          </div>

          {/* Résultat */}
          <div className="lg:col-span-7 bg-obsidian-900 rounded-2xl p-6 border border-obsidian-800 flex flex-col justify-between">
            {purchaseResult ? (
              <div className="space-y-5 animate-fade-in">
                {/* VERDICT BADGE */}
                <div
                  className={`p-4 rounded-xl border flex items-start gap-3.5 ${
                    purchaseResult.verdict === 'comfortable'
                      ? 'bg-emerald-950/40 border-emerald-500/30 text-emerald-300'
                      : purchaseResult.verdict === 'tight'
                      ? 'bg-amber-950/40 border-amber-500/30 text-amber-300'
                      : 'bg-rose-950/40 border-rose-500/30 text-rose-300'
                  }`}
                >
                  {purchaseResult.verdict === 'comfortable' && (
                    <CheckCircle className="w-5 h-5 text-emerald-400 shrink-0 mt-0.5" />
                  )}
                  {purchaseResult.verdict === 'tight' && (
                    <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
                  )}
                  {purchaseResult.verdict === 'danger' && (
                    <XCircle className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
                  )}
                  <div>
                    <span className="font-bold text-sm block">{purchaseResult.verdict_title}</span>
                    <p className="text-xs opacity-90 mt-1 leading-relaxed">
                      {purchaseResult.verdict_explanation}
                    </p>
                  </div>
                </div>

                {/* MÉTRIQUES DOMINO */}
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
                  <div className="bg-obsidian-850 p-3 rounded-xl border border-obsidian-750">
                    <span className="text-slate-400 text-[11px] block">Limite journalière</span>
                    <span className="font-mono font-bold text-slate-100 text-sm">
                      {purchaseResult.new_daily_limit.toFixed(2)} €/j
                    </span>
                    <span className="text-[10px] text-rose-400 block mt-0.5">
                      (-{purchaseResult.daily_limit_drop.toFixed(2)} €/j)
                    </span>
                  </div>

                  <div className="bg-obsidian-850 p-3 rounded-xl border border-obsidian-750">
                    <span className="text-slate-400 text-[11px] block">Solde bancaire après</span>
                    <span className="font-mono font-bold text-slate-100 text-sm">
                      {purchaseResult.bank_balance_after_purchase.toFixed(2)} €
                    </span>
                    <span className="text-[10px] text-slate-400 block mt-0.5">
                      actuel: {purchaseResult.current_bank_balance.toFixed(2)} €
                    </span>
                  </div>

                  <div className="bg-obsidian-850 p-3 rounded-xl border border-obsidian-750">
                    <span className="text-slate-400 text-[11px] block">Poche liquide restante</span>
                    <span className="font-mono font-bold text-slate-100 text-sm">
                      {purchaseResult.remaining_pool_after_purchase.toFixed(2)} €
                    </span>
                    <span className="text-[10px] text-slate-400 block mt-0.5">sur le cycle</span>
                  </div>
                </div>

                {/* IMPACT SUR LES TIRELIRES */}
                {purchaseResult.goals_impact.length > 0 && (
                  <div>
                    <h4 className="text-xs font-bold uppercase text-slate-400 font-mono mb-2">
                      Impact sur vos Objectifs d'Épargne
                    </h4>
                    <div className="space-y-2">
                      {purchaseResult.goals_impact.map((g) => (
                        <div
                          key={g.goal_id}
                          className="flex items-center justify-between p-2.5 rounded-xl bg-obsidian-850/60 border border-obsidian-750 text-xs"
                        >
                          <span className="font-semibold text-slate-200">{g.goal_name}</span>
                          <div className="text-right">
                            <span className="font-mono text-amber-400 font-bold">
                              +{g.delay_days} jours de délai
                            </span>
                            {g.new_completion_date && (
                              <span className="text-[10px] text-slate-500 block">
                                Reporté au {g.new_completion_date}
                              </span>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <button
                  onClick={handleConvertPurchaseToTransaction}
                  className="w-full py-2.5 rounded-xl bg-obsidian-800 hover:bg-obsidian-750 border border-obsidian-700 text-gold-300 font-semibold text-xs flex items-center justify-center gap-2 transition"
                >
                  <ArrowRight className="w-4 h-4 text-gold-400" />
                  <span>J'ai fait cet achat : enregistrer comme dépense réelle</span>
                </button>
              </div>
            ) : (
              <div className="h-full flex flex-col items-center justify-center text-center p-8 text-slate-500">
                <Sparkles className="w-10 h-10 mb-2 opacity-30 text-gold-400" />
                <span className="text-sm font-semibold text-slate-400">En attente d'une simulation</span>
                <p className="text-xs max-w-sm mt-1">
                  Indiquez un article et son prix à gauche pour analyser instantanément son effet domino sur votre fin de mois.
                </p>
              </div>
            )}
          </div>
        </div>
      )}

      {/* ==================================================================== */}
      {/* 2. STRESS-TESTING FINANCIER */}
      {/* ==================================================================== */}
      {activeSubTab === 'stress' && (
        <div className="space-y-6">
          {/* PRÉRÉGLAGES RAPIDES */}
          <div className="bg-obsidian-900 rounded-2xl p-4 border border-obsidian-800 flex flex-wrap gap-2 items-center text-xs">
            <span className="text-slate-400 font-semibold mr-2 flex items-center gap-1.5">
              <Activity className="w-4 h-4 text-gold-400" />
              Scénarios Prédéfinis :
            </span>
            <button
              onClick={() => applyStressPreset('Panne Automobile', '600', '0', '0')}
              className="px-3 py-1.5 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 text-slate-300"
            >
              Panne Voiture (600€)
            </button>
            <button
              onClick={() => applyStressPreset('Inflation Courses', '0', '75', '0')}
              className="px-3 py-1.5 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 text-slate-300"
            >
              Inflation Factures (+75€/m)
            </button>
            <button
              onClick={() => applyStressPreset('Baisse de Revenus', '0', '0', '-250')}
              className="px-3 py-1.5 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 text-slate-300"
            >
              Baisse Salaire (-250€/m)
            </button>
            <button
              onClick={() => applyStressPreset('Coup Dur Cumulé', '800', '60', '-150')}
              className="px-3 py-1.5 rounded-xl bg-rose-950/40 hover:bg-rose-900/40 border border-rose-500/30 text-rose-300 font-semibold"
            >
              Coup Dur Cumulé (800€ + charges)
            </button>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            {/* Formulaire paramètres */}
            <div className="lg:col-span-4 bg-obsidian-900 rounded-2xl p-5 border border-obsidian-800 space-y-4">
              <h3 className="font-bold text-sm text-white">Paramètres du Choc</h3>

              <form onSubmit={handleRunStressTest} className="space-y-3.5 text-xs">
                <div>
                  <label className="text-slate-300 block mb-1">Nom du scénario</label>
                  <input
                    type="text"
                    value={stressScenario}
                    onChange={(e) => setStressScenario(e.target.value)}
                    className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-white outline-none focus:border-gold-400"
                  />
                </div>

                <div>
                  <label className="text-slate-300 block mb-1">Dépense ponctuelle imprévue (€)</label>
                  <input
                    type="number"
                    value={stressExpense}
                    onChange={(e) => setStressExpense(e.target.value)}
                    className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-white font-mono outline-none focus:border-gold-400"
                  />
                </div>

                <div>
                  <label className="text-slate-300 block mb-1">Hausse charges fixes mensuelles (€)</label>
                  <input
                    type="number"
                    value={stressFixedDelta}
                    onChange={(e) => setStressFixedDelta(e.target.value)}
                    className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-white font-mono outline-none focus:border-gold-400"
                  />
                </div>

                <div>
                  <label className="text-slate-300 block mb-1">Baisse de revenu mensuel (€)</label>
                  <input
                    type="number"
                    value={stressIncomeDelta}
                    onChange={(e) => setStressIncomeDelta(e.target.value)}
                    className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-white font-mono outline-none focus:border-gold-400"
                  />
                </div>

                <div>
                  <label className="text-slate-300 block mb-1">Horizon temporel (jours)</label>
                  <select
                    value={stressHorizon}
                    onChange={(e) => setStressHorizon(e.target.value)}
                    className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-slate-200 outline-none focus:border-gold-400"
                  >
                    <option value="30">30 jours (1 mois)</option>
                    <option value="60">60 jours (2 mois)</option>
                    <option value="90">90 jours (3 mois)</option>
                  </select>
                </div>

                <button
                  type="submit"
                  disabled={stressLoading}
                  className="w-full py-2.5 rounded-xl bg-gold-400 hover:bg-gold-300 text-obsidian-950 font-bold text-xs flex items-center justify-center gap-2 transition disabled:opacity-50 mt-4"
                >
                  <ShieldAlert className="w-3.5 h-3.5" />
                  <span>{stressLoading ? 'Calcul de résistance...' : 'Lancer le stress-test'}</span>
                </button>
              </form>
            </div>

            {/* Résultats & Graphique de trajectoire */}
            <div className="lg:col-span-8 bg-obsidian-900 rounded-2xl p-6 border border-obsidian-800 flex flex-col justify-between">
              {stressResult ? (
                <div className="space-y-5 animate-fade-in">
                  <div className="flex items-center justify-between">
                    <div>
                      <h4 className="font-bold text-sm text-white">
                        {stressResult.scenario_name}
                      </h4>
                      <span className="text-xs text-slate-400">
                        Point bas de trésorerie :{' '}
                        <strong className="text-slate-100 font-mono">
                          {stressResult.lowest_stressed_balance.toFixed(2)} €
                        </strong>{' '}
                        le {stressResult.lowest_balance_date}
                      </span>
                    </div>

                    <span
                      className={`text-xs font-bold px-3 py-1 rounded-full border ${
                        stressResult.resilience_status === 'safe'
                          ? 'bg-emerald-950 border-emerald-500/40 text-emerald-300'
                          : stressResult.resilience_status === 'warning'
                          ? 'bg-amber-950 border-amber-500/40 text-amber-300'
                          : 'bg-rose-950 border-rose-500/40 text-rose-300'
                      }`}
                    >
                      {stressResult.resilience_status === 'safe'
                        ? 'Trésorerie Résiliente'
                        : stressResult.resilience_status === 'warning'
                        ? 'Marge Très Faible'
                        : 'Découvert Inévitable'}
                    </span>
                  </div>

                  {/* SVG TRAJECTOIRE COMPARATIVE */}
                  <div className="bg-obsidian-950 p-4 rounded-xl border border-obsidian-800">
                    <span className="text-[11px] font-mono text-slate-400 block mb-2">
                      Courbe de Trésorerie (Baseline vs Choc Imprévu)
                    </span>
                    <div className="h-44 w-full">
                      <svg className="w-full h-full" viewBox="0 0 500 120" preserveAspectRatio="none">
                        {/* Ligne de zéro / Découvert */}
                        <line x1="0" y1="100" x2="500" y2="100" stroke="#334155" strokeDasharray="4 4" strokeWidth="1" />
                        
                        {/* Trajectoires calculées */}
                        {(() => {
                          const pts = stressResult.timeline;
                          if (pts.length < 2) return null;
                          const maxVal = Math.max(...pts.map((p) => Math.max(p.baseline_balance, p.stressed_balance)), 2000);
                          const minVal = Math.min(...pts.map((p) => Math.min(p.baseline_balance, p.stressed_balance)), -200);
                          const range = Math.max(1, maxVal - minVal);

                          const getY = (val: number) => {
                            const normalized = (val - minVal) / range;
                            return 115 - normalized * 110;
                          };

                          const baselinePoints = pts
                            .map((p, idx) => `${(idx / (pts.length - 1)) * 500},${getY(p.baseline_balance)}`)
                            .join(' ');

                          const stressedPoints = pts
                            .map((p, idx) => `${(idx / (pts.length - 1)) * 500},${getY(p.stressed_balance)}`)
                            .join(' ');

                          return (
                            <>
                              <polyline fill="none" stroke="#64748B" strokeWidth="2" strokeDasharray="3 3" points={baselinePoints} />
                              <polyline
                                fill="none"
                                stroke={stressResult.goes_into_overdraft ? '#F43F5E' : '#FACC15'}
                                strokeWidth="2.5"
                                points={stressedPoints}
                              />
                            </>
                          );
                        })()}
                      </svg>
                    </div>
                    <div className="flex items-center justify-between text-[10px] text-slate-400 mt-1">
                      <span className="flex items-center gap-1.5">
                        <span className="w-3 h-0.5 bg-slate-500 inline-block border-dashed" /> Baseline habituelle
                      </span>
                      <span className="flex items-center gap-1.5">
                        <span className="w-3 h-1 bg-gold-400 inline-block rounded" /> Trajectoire sous stress
                      </span>
                    </div>
                  </div>

                  {/* RECOMMANDATIONS DE L'ALGORITHME */}
                  <div className="space-y-1.5">
                    {stressResult.recommendations.map((rec, idx) => (
                      <div
                        key={idx}
                        className="p-2.5 rounded-xl bg-obsidian-850 border border-obsidian-750 text-xs text-slate-200"
                      >
                        {rec}
                      </div>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="h-full flex flex-col items-center justify-center text-center p-8 text-slate-500">
                  <ShieldAlert className="w-10 h-10 mb-2 opacity-30 text-gold-400" />
                  <span className="text-sm font-semibold text-slate-400">Prêt pour le stress-test</span>
                  <p className="text-xs max-w-sm mt-1">
                    Choisissez un scénario de choc financier pour observer la résistance de votre compte bancaire sur 60 jours.
                  </p>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* ==================================================================== */}
      {/* 3. PROJECTION DE TRÉSORERIE */}
      {/* ==================================================================== */}
      {activeSubTab === 'projection' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-4 bg-obsidian-900 rounded-2xl p-5 border border-obsidian-800 space-y-4">
            <h3 className="font-bold text-sm text-white flex items-center gap-2">
              <TrendingDown className="w-4 h-4 text-gold-400" />
              Date Cible Future
            </h3>

            <form onSubmit={handlePredictBalance} className="space-y-3.5 text-xs">
              <div>
                <label className="text-slate-300 block mb-1">Projeter jusqu'au</label>
                <input
                  type="date"
                  value={targetDate}
                  onChange={(e) => setTargetDate(e.target.value)}
                  className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-white font-mono outline-none focus:border-gold-400"
                />
              </div>

              <button
                type="submit"
                disabled={predictionLoading}
                className="w-full py-2.5 rounded-xl bg-gold-400 hover:bg-gold-300 text-obsidian-950 font-bold text-xs flex items-center justify-center gap-2 transition disabled:opacity-50"
              >
                <Calendar className="w-3.5 h-3.5" />
                <span>{predictionLoading ? 'Calcul des flux...' : 'Calculer la projection'}</span>
              </button>
            </form>
          </div>

          <div className="lg:col-span-8 bg-obsidian-900 rounded-2xl p-6 border border-obsidian-800">
            {predictionResult ? (
              <div className="space-y-5 animate-fade-in text-xs">
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  <div className="bg-obsidian-850 p-3 rounded-xl border border-obsidian-750">
                    <span className="text-slate-400 text-[10px] block">Jours jusqu'à la cible</span>
                    <span className="font-mono font-bold text-slate-100 text-sm">
                      {predictionResult.days_until_target} j
                    </span>
                  </div>
                  <div className="bg-obsidian-850 p-3 rounded-xl border border-obsidian-750">
                    <span className="text-slate-400 text-[10px] block">Paies traversées</span>
                    <span className="font-mono font-bold text-slate-100 text-sm">
                      {predictionResult.paydays_crossed}
                    </span>
                  </div>
                  <div className="bg-obsidian-850 p-3 rounded-xl border border-obsidian-750">
                    <span className="text-slate-400 text-[10px] block">Solde projeté (Plan)</span>
                    <span className="font-mono font-bold text-emerald-400 text-sm">
                      {predictionResult.projected_balance_target_plan.toFixed(2)} €
                    </span>
                  </div>
                  <div className="bg-obsidian-850 p-3 rounded-xl border border-obsidian-750">
                    <span className="text-slate-400 text-[10px] block">Solde projeté (Rythme réel)</span>
                    <span className="font-mono font-bold text-amber-400 text-sm">
                      {predictionResult.projected_balance_real_pace.toFixed(2)} €
                    </span>
                  </div>
                </div>

                <div>
                  <h4 className="font-bold text-slate-300 mb-2">
                    Comparaison selon l'effort d'épargne ciblé :
                  </h4>
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="text-slate-400 border-b border-obsidian-750 pb-2">
                          <th className="py-2">Épargne %</th>
                          <th className="py-2">Épargne / mois</th>
                          <th className="py-2">Reste à vivre / jour</th>
                          <th className="py-2 text-right">Solde Final Projeté</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-obsidian-800">
                        {predictionResult.comparison_tiers.map((tier) => (
                          <tr key={tier.savings_percent}>
                            <td className="py-2 font-mono font-bold text-gold-400">
                              {tier.savings_percent}%
                            </td>
                            <td className="py-2 font-mono">{tier.monthly_savings_amount.toFixed(2)} €</td>
                            <td className="py-2 font-mono">{tier.daily_allowance.toFixed(2)} €/j</td>
                            <td className="py-2 font-mono font-bold text-right text-slate-100">
                              {tier.projected_bank_balance.toFixed(2)} €
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            ) : (
              <div className="h-full flex flex-col items-center justify-center text-center p-8 text-slate-500">
                <TrendingDown className="w-10 h-10 mb-2 opacity-30 text-gold-400" />
                <span className="text-sm font-semibold text-slate-400">Prêt pour la projection</span>
                <p className="text-xs max-w-sm mt-1">
                  Sélectionnez une date future pour visualiser la trajectoire de votre trésorerie et ajuster votre taux d'épargne.
                </p>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};

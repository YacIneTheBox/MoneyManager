import React, { useEffect, useState } from 'react';
import { useBudget } from '../../context/BudgetContext';
import { RolloverMode } from '../../types';
import {
  Settings as SettingsIcon,
  Save,
  Cpu,
  Coins,
  Repeat,
  DollarSign,
  ShieldCheck,
} from 'lucide-react';

export const SettingsTab: React.FC = () => {
  const { settings, updateSettings, syncing } = useBudget();

  const [bankBalance, setBankBalance] = useState('1500');
  const [income, setIncome] = useState('2000');
  const [savingsPct, setSavingsPct] = useState('20');
  const [fixedBills, setFixedBills] = useState('800');
  const [paydayDay, setPaydayDay] = useState('1');
  const [rolloverMode, setRolloverMode] = useState<RolloverMode>('smooth');
  const [roundUpEnabled, setRoundUpEnabled] = useState(true);
  const [llmModel, setLlmModel] = useState('qwen2.5:7b-instruct');
  const [visionModel, setVisionModel] = useState('gemma4:e2b');

  useEffect(() => {
    if (settings) {
      setBankBalance(settings.current_bank_balance.toString());
      setIncome(settings.monthly_income.toString());
      setSavingsPct(settings.savings_target_percent.toString());
      setFixedBills(settings.fixed_bills.toString());
      setPaydayDay(settings.payday_day.toString());
      setRolloverMode(settings.rollover_mode || 'smooth');
      setRoundUpEnabled(Boolean(settings.round_up_savings_enabled));
      setLlmModel(settings.preferred_llm_model || 'qwen2.5:7b-instruct');
      setVisionModel(settings.preferred_vision_model || 'gemma4:e2b');
    }
  }, [settings]);

  const handleSelectRolloverMode = async (mode: RolloverMode) => {
    setRolloverMode(mode);
    await updateSettings({
      current_bank_balance: parseFloat(bankBalance) || 0,
      monthly_income: parseFloat(income) || 2000,
      savings_target_percent: parseFloat(savingsPct) || 20,
      fixed_bills: parseFloat(fixedBills) || 0,
      payday_day: Math.max(1, Math.min(31, parseInt(paydayDay, 10) || 1)),
      rollover_mode: mode,
      round_up_savings_enabled: roundUpEnabled,
      preferred_llm_model: llmModel.trim(),
      preferred_vision_model: visionModel.trim(),
    });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await updateSettings({
      current_bank_balance: parseFloat(bankBalance) || 0,
      monthly_income: parseFloat(income) || 2000,
      savings_target_percent: parseFloat(savingsPct) || 20,
      fixed_bills: parseFloat(fixedBills) || 0,
      payday_day: Math.max(1, Math.min(31, parseInt(paydayDay, 10) || 1)),
      rollover_mode: rolloverMode,
      round_up_savings_enabled: roundUpEnabled,
      preferred_llm_model: llmModel.trim(),
      preferred_vision_model: visionModel.trim(),
    });
  };

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <div className="bg-obsidian-900 rounded-2xl p-6 border border-obsidian-800 shadow-xl">
        <div className="flex items-center gap-3 border-b border-obsidian-800 pb-4 mb-6">
          <div className="w-10 h-10 rounded-xl bg-gold-400/10 border border-gold-400/20 text-gold-400 flex items-center justify-center">
            <SettingsIcon className="w-5 h-5" />
          </div>
          <div>
            <h3 className="font-bold text-base text-white">Paramètres &amp; Moteur Budgétaire</h3>
            <p className="text-xs text-slate-400">
              Personnalisez vos cycles de paie, vos modes de report et vos modèles d'intelligence artificielle locale.
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-6 text-xs">
          {/* 1. REVENUS & DÉCOUPAGE */}
          <div>
            <h4 className="font-bold text-xs uppercase tracking-wider text-slate-400 font-mono mb-3 flex items-center gap-2">
              <DollarSign className="w-4 h-4 text-gold-400" />
              Revenus &amp; Trésorerie
            </h4>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div>
                <label className="text-slate-300 block mb-1 font-semibold">
                  Solde Bancaire Actuel (€)
                </label>
                <input
                  type="number"
                  step="0.01"
                  value={bankBalance}
                  onChange={(e) => setBankBalance(e.target.value)}
                  className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3.5 py-2.5 text-white font-mono outline-none focus:border-gold-400"
                />
              </div>

              <div>
                <label className="text-slate-300 block mb-1 font-semibold">
                  Revenu Mensuel Net (€)
                </label>
                <input
                  type="number"
                  step="10"
                  value={income}
                  onChange={(e) => setIncome(e.target.value)}
                  className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3.5 py-2.5 text-white font-mono outline-none focus:border-gold-400"
                />
              </div>

              <div>
                <label className="text-slate-300 block mb-1 font-semibold">
                  Jour de Paie (1 à 31)
                </label>
                <input
                  type="number"
                  min="1"
                  max="31"
                  value={paydayDay}
                  onChange={(e) => setPaydayDay(e.target.value)}
                  className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3.5 py-2.5 text-white font-mono outline-none focus:border-gold-400"
                />
                <span className="text-[10px] text-slate-500 mt-1 block">
                  Définit les bornes exactes du cycle budgétaire
                </span>
              </div>
            </div>
          </div>

          {/* 2. ÉPARGNE & CHARGES */}
          <div className="pt-4 border-t border-obsidian-800">
            <h4 className="font-bold text-xs uppercase tracking-wider text-slate-400 font-mono mb-3 flex items-center gap-2">
              <Coins className="w-4 h-4 text-gold-400" />
              Effort d'Épargne &amp; Charges Fixes
            </h4>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="text-slate-300 block mb-1 font-semibold">
                  Épargne Cible (%) : <strong className="text-gold-400">{savingsPct}%</strong>
                </label>
                <input
                  type="range"
                  min="0"
                  max="60"
                  step="1"
                  value={savingsPct}
                  onChange={(e) => setSavingsPct(e.target.value)}
                  className="w-full accent-gold-400"
                />
                <div className="flex justify-between text-[10px] text-slate-500 font-mono mt-1">
                  <span>0%</span>
                  <span>20% (conseillé)</span>
                  <span>60%</span>
                </div>
              </div>

              <div>
                <label className="text-slate-300 block mb-1 font-semibold">
                  Total des Charges Fixes Mensuelles (€)
                </label>
                <input
                  type="number"
                  step="0.01"
                  value={fixedBills}
                  onChange={(e) => setFixedBills(e.target.value)}
                  className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3.5 py-2.5 text-white font-mono outline-none focus:border-gold-400"
                />
                <span className="text-[10px] text-slate-500 mt-1 block">
                  Synchronisé automatiquement avec l'onglet "Tirelires &amp; Charges"
                </span>
              </div>
            </div>
          </div>

          {/* 3. SMART ROLLOVER & MICRO-ÉPARGNE */}
          <div className="pt-4 border-t border-obsidian-800">
            <h4 className="font-bold text-xs uppercase tracking-wider text-slate-400 font-mono mb-3 flex items-center gap-2">
              <Repeat className="w-4 h-4 text-gold-400" />
              Mode de Report (Smart Rollover) &amp; Micro-Épargne
            </h4>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 mb-4">
              <button
                type="button"
                onClick={() => handleSelectRolloverMode('smooth')}
                className={`p-3.5 rounded-xl border cursor-pointer transition flex flex-col justify-between text-left ${
                  rolloverMode === 'smooth'
                    ? 'bg-obsidian-850 border-gold-400 shadow-gold-glow'
                    : 'bg-obsidian-950 border-obsidian-800 hover:border-obsidian-750'
                }`}
              >
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <span className="font-bold text-white">1. Lissage (Smooth)</span>
                    {rolloverMode === 'smooth' && (
                      <span className="text-[10px] text-gold-400 font-bold font-mono">✓ ACTIF</span>
                    )}
                  </div>
                  <p className="text-[11px] text-slate-400 leading-relaxed">
                    Le solde disponible est lissé équitablement sur tous les jours restants du cycle.
                  </p>
                </div>
                <span className="text-[10px] text-gold-400 font-semibold mt-2 block">Recommandé</span>
              </button>

              <button
                type="button"
                onClick={() => handleSelectRolloverMode('carry_over')}
                className={`p-3.5 rounded-xl border cursor-pointer transition flex flex-col justify-between text-left ${
                  rolloverMode === 'carry_over'
                    ? 'bg-obsidian-850 border-gold-400 shadow-gold-glow'
                    : 'bg-obsidian-950 border-obsidian-800 hover:border-obsidian-750'
                }`}
              >
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <span className="font-bold text-white">2. Report Direct</span>
                    {rolloverMode === 'carry_over' && (
                      <span className="text-[10px] text-gold-400 font-bold font-mono">✓ ACTIF</span>
                    )}
                  </div>
                  <p className="text-[11px] text-slate-400 leading-relaxed">
                    Tout euro non dépensé hier s'ajoute directement à la dotation libre d'aujourd'hui.
                  </p>
                </div>
                <span className="text-[10px] text-slate-500 font-semibold mt-2 block">Ponctuel</span>
              </button>

              <button
                type="button"
                onClick={() => handleSelectRolloverMode('sweep_to_savings')}
                className={`p-3.5 rounded-xl border cursor-pointer transition flex flex-col justify-between text-left ${
                  rolloverMode === 'sweep_to_savings'
                    ? 'bg-obsidian-850 border-gold-400 shadow-gold-glow'
                    : 'bg-obsidian-950 border-obsidian-800 hover:border-obsidian-750'
                }`}
              >
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <span className="font-bold text-white">3. Épargne Forcée</span>
                    {rolloverMode === 'sweep_to_savings' && (
                      <span className="text-[10px] text-gold-400 font-bold font-mono">✓ ACTIF</span>
                    )}
                  </div>
                  <p className="text-[11px] text-slate-400 leading-relaxed">
                    Tout excédent des jours passés est automatiquement verrouillé et basculé en épargne.
                  </p>
                </div>
                <span className="text-[10px] text-emerald-400 font-semibold mt-2 block">Discipline</span>
              </button>
            </div>

            {/* Checkbox Micro-épargne */}
            <div className="bg-obsidian-950 p-4 rounded-xl border border-obsidian-800 flex items-center justify-between">
              <div>
                <span className="font-bold text-slate-200 block">
                  Micro-épargne par Arrondi à l'Euro Supérieur (Round-Up)
                </span>
                <span className="text-[11px] text-slate-400">
                  Arrondit chaque dépense variable à l'euro supérieur et place les centimes dans votre cagnotte virtuelle.
                </span>
              </div>
              <input
                type="checkbox"
                checked={roundUpEnabled}
                onChange={(e) => setRoundUpEnabled(e.target.checked)}
                className="w-5 h-5 rounded text-gold-400 bg-obsidian-900 border-obsidian-700"
              />
            </div>
          </div>

          {/* 4. MODÈLES IA OLLAMA */}
          <div className="pt-4 border-t border-obsidian-800">
            <h4 className="font-bold text-xs uppercase tracking-wider text-slate-400 font-mono mb-3 flex items-center gap-2">
              <Cpu className="w-4 h-4 text-gold-400" />
              Intelligence Artificielle Locale (Ollama)
            </h4>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="text-slate-300 block mb-1 font-semibold">
                  Modèle Texte (Classification &amp; Événements)
                </label>
                <input
                  type="text"
                  value={llmModel}
                  onChange={(e) => setLlmModel(e.target.value)}
                  placeholder="qwen2.5:7b-instruct"
                  className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3.5 py-2.5 text-white font-mono outline-none focus:border-gold-400"
                />
              </div>

              <div>
                <label className="text-slate-300 block mb-1 font-semibold">
                  Modèle Multimodal / Vision (Captures &amp; Relevés scannés)
                </label>
                <input
                  type="text"
                  value={visionModel}
                  onChange={(e) => setVisionModel(e.target.value)}
                  placeholder="gemma4:e2b"
                  className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3.5 py-2.5 text-white font-mono outline-none focus:border-gold-400"
                />
              </div>
            </div>
          </div>

          <div className="pt-4 flex justify-end">
            <button
              type="submit"
              disabled={syncing}
              className="px-6 py-3 rounded-xl bg-gradient-to-r from-gold-500 to-gold-400 hover:from-gold-400 hover:to-amber-300 text-obsidian-950 font-bold text-xs flex items-center gap-2 shadow-lg shadow-gold-500/20 transition disabled:opacity-50"
            >
              <Save className="w-4 h-4" />
              <span>{syncing ? 'Enregistrement...' : 'Enregistrer les paramètres'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};

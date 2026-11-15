import React, { useState } from 'react';
import { useBudget } from '../../context/BudgetContext';
import { useConfirm } from '../common/ConfirmDialog';
import { api } from '../../services/api';
import { CATEGORIES, CategoryType, FixedBill, SavingsGoal } from '../../types';
import {
  Target,
  PiggyBank,
  Plus,
  Trash2,
  CheckCircle,
  Coins,
  Receipt,
  ToggleLeft,
  ToggleRight,
  TrendingUp,
} from 'lucide-react';

export const SavingsTab: React.FC = () => {
  const { savingsGoals, fixedBills, refreshAll, syncBudget, showNotification } = useBudget();
  const confirm = useConfirm();

  // Création Tirelire
  const [goalName, setGoalName] = useState('');
  const [goalTarget, setGoalTarget] = useState('');
  const [goalSaved, setGoalSaved] = useState('0');
  const [isSubmittingGoal, setIsSubmittingGoal] = useState(false);

  // Création Charge Fixe
  const [billName, setBillName] = useState('');
  const [billAmount, setBillAmount] = useState('');
  const [billCategory, setBillCategory] = useState<CategoryType>('Utilities');
  const [isSubmittingBill, setIsSubmittingBill] = useState(false);

  const handleCreateGoal = async (e: React.FormEvent) => {
    e.preventDefault();
    const target = parseFloat(goalTarget);
    if (!goalName.trim() || isNaN(target) || target <= 0) {
      showNotification('Veuillez spécifier un nom et un objectif cible valide', 'error');
      return;
    }

    try {
      setIsSubmittingGoal(true);
      await api.createSavingsGoal({
        name: goalName.trim(),
        target_amount: target,
        current_saved: parseFloat(goalSaved) || 0,
      });
      showNotification('Tirelire créée avec succès', 'success');
      setGoalName('');
      setGoalTarget('');
      setGoalSaved('0');
      await refreshAll();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur', 'error');
    } finally {
      setIsSubmittingGoal(false);
    }
  };

  const handleDeleteGoal = async (id: number) => {
    const ok = await confirm({
      title: 'Supprimer cette tirelire ?',
      message: 'Le montant déjà mis de côté n’est pas modifié sur vos comptes.',
      confirmLabel: 'Supprimer',
      danger: true,
    });
    if (!ok) return;
    try {
      await api.deleteSavingsGoal(id);
      showNotification('Tirelire supprimée', 'info');
      await refreshAll();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur', 'error');
    }
  };

  const handleAddSavingsAmount = async (goal: SavingsGoal, delta: number) => {
    try {
      const nextSaved = Math.max(0, goal.current_saved + delta);
      await api.updateSavingsGoal(goal.id, { current_saved: nextSaved });
      showNotification(`Tirelire mise à jour (+${delta} €)`, 'success');
      await refreshAll();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur', 'error');
    }
  };

  const handleCreateBill = async (e: React.FormEvent) => {
    e.preventDefault();
    const amount = parseFloat(billAmount);
    if (!billName.trim() || isNaN(amount) || amount <= 0) {
      showNotification('Veuillez spécifier un libellé et un montant valide', 'error');
      return;
    }

    try {
      setIsSubmittingBill(true);
      await api.createFixedBill({
        name: billName.trim(),
        amount: amount,
        category: billCategory,
        is_active: true,
      });
      showNotification('Charge fixe ajoutée et déduite du budget', 'success');
      setBillName('');
      setBillAmount('');
      await syncBudget();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur', 'error');
    } finally {
      setIsSubmittingBill(false);
    }
  };

  const handleToggleBill = async (bill: FixedBill) => {
    try {
      await api.updateFixedBill(bill.id, { is_active: !bill.is_active });
      showNotification(
        bill.is_active ? 'Charge désactivée' : 'Charge réactivée dans le budget',
        'info'
      );
      await syncBudget();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur', 'error');
    }
  };

  // Suppression annulable : « Annuler » recrée la charge à l'identique
  const handleDeleteBill = async (bill: FixedBill) => {
    try {
      await api.deleteFixedBill(bill.id);
      showNotification(`« ${bill.name} » supprimée (${bill.amount.toFixed(2)} €/mois)`, 'info', {
        label: 'Annuler',
        onClick: async () => {
          try {
            await api.createFixedBill({
              name: bill.name,
              amount: bill.amount,
              category: bill.category,
              is_active: bill.is_active,
            });
          } catch (err) {
            showNotification(err instanceof Error ? err.message : 'Restauration impossible', 'error');
          }
          await syncBudget();
        },
      });
      await syncBudget();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur', 'error');
    }
  };

  const totalActiveBills = fixedBills
    .filter((b) => b.is_active)
    .reduce((sum, b) => sum + b.amount, 0);

  return (
    <div className="space-y-8">
      {/* ==================================================================== */}
      {/* 1. TIRELIRES D'ÉPARGNE & OBJECTIFS */}
      {/* ==================================================================== */}
      <div className="space-y-4">
        <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-2 border-b border-obsidian-800 pb-3">
          <div>
            <h3 className="font-bold text-base text-white flex items-center gap-2">
              <PiggyBank className="w-5 h-5 text-gold-400" />
              Tirelires d'Épargne &amp; Projets de Vie
            </h3>
            <p className="text-xs text-slate-400">
              Chaque achat simulé ou dépense évalue l'impact direct en jours de retard sur ces projets.
            </p>
          </div>
        </div>

        {/* Formulaire Ajout Tirelire */}
        <form
          onSubmit={handleCreateGoal}
          className="bg-obsidian-900 rounded-2xl p-4 border border-obsidian-800 flex flex-col sm:flex-row gap-3 items-end text-xs"
        >
          <div className="flex-1 w-full">
            <label className="text-slate-300 block mb-1">Nom du projet</label>
            <input
              type="text"
              value={goalName}
              onChange={(e) => setGoalName(e.target.value)}
              placeholder="Ex: Vacances d'été, Apport immobilier, Mac mini..."
              className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-white outline-none focus:border-gold-400"
            />
          </div>

          <div className="w-full sm:w-36">
            <label className="text-slate-300 block mb-1">Montant Cible (€)</label>
            <input
              type="number"
              step="10"
              value={goalTarget}
              onChange={(e) => setGoalTarget(e.target.value)}
              placeholder="Ex: 1200"
              className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-white font-mono outline-none focus:border-gold-400"
            />
          </div>

          <div className="w-full sm:w-36">
            <label className="text-slate-300 block mb-1">Déjà épargné (€)</label>
            <input
              type="number"
              step="10"
              value={goalSaved}
              onChange={(e) => setGoalSaved(e.target.value)}
              placeholder="0"
              className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-white font-mono outline-none focus:border-gold-400"
            />
          </div>

          <button
            type="submit"
            disabled={isSubmittingGoal || !goalName.trim() || !goalTarget}
            className="w-full sm:w-auto px-5 py-2.5 rounded-xl bg-gold-400 hover:bg-gold-300 text-obsidian-950 font-bold text-xs flex items-center justify-center gap-1.5 transition disabled:opacity-50 shrink-0"
          >
            <Plus className="w-4 h-4" />
            <span>Créer la tirelire</span>
          </button>
        </form>

        {/* Grille des Tirelires */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {savingsGoals.map((g) => (
            <div
              key={g.id}
              className="bg-obsidian-900 rounded-2xl p-5 border border-obsidian-800 hover:border-gold-400/30 transition flex flex-col justify-between space-y-4 shadow-lg group"
            >
              <div>
                <div className="flex items-start justify-between gap-2 mb-2">
                  <h4 className="font-bold text-sm text-white">{g.name}</h4>
                  <button
                    onClick={() => handleDeleteGoal(g.id)}
                    title="Supprimer la tirelire"
                    aria-label={`Supprimer la tirelire ${g.name}`}
                    className="p-1 rounded text-slate-500 hover:text-rose-400 opacity-0 group-hover:opacity-100 focus:opacity-100 transition"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>

                <div className="flex items-baseline justify-between mb-2">
                  <span className="text-xl font-mono font-bold text-gold-400">
                    {g.current_saved.toFixed(2)} €
                  </span>
                  <span className="text-xs text-slate-400 font-mono">
                    sur {g.target_amount.toFixed(2)} €
                  </span>
                </div>

                {/* Barre de progression */}
                <div className="w-full bg-obsidian-950 h-2 rounded-full overflow-hidden mb-2">
                  <div
                    className="bg-gradient-to-r from-gold-500 to-emerald-400 h-full rounded-full transition-all duration-500"
                    style={{ width: `${Math.min(100, g.progress_percent)}%` }}
                  />
                </div>

                <div className="flex items-center justify-between text-[11px] text-slate-400">
                  <span>Progression : {g.progress_percent}%</span>
                  <span>Reste : {g.remaining_needed.toFixed(2)} €</span>
                </div>
              </div>

              <div className="pt-3 border-t border-obsidian-800 text-xs flex items-center justify-between">
                <div className="text-[11px]">
                  {g.estimated_completion_date ? (
                    <span className="text-slate-400">
                      Objectif atteint vers{' '}
                      <strong className="text-slate-200">{g.estimated_completion_date}</strong>
                    </span>
                  ) : (
                    <span className="text-emerald-400 font-bold">Objectif atteint !</span>
                  )}
                </div>

                {/* Bouton d'alimentation rapide (+20€, +50€) */}
                <div className="flex items-center gap-1">
                  <button
                    onClick={() => handleAddSavingsAmount(g, 20)}
                    className="px-2 py-1 rounded bg-obsidian-800 hover:bg-gold-400/20 text-slate-300 hover:text-gold-300 font-mono text-[10px] transition"
                  >
                    +20€
                  </button>
                  <button
                    onClick={() => handleAddSavingsAmount(g, 50)}
                    className="px-2 py-1 rounded bg-obsidian-800 hover:bg-gold-400/20 text-slate-300 hover:text-gold-300 font-mono text-[10px] transition"
                  >
                    +50€
                  </button>
                </div>
              </div>
            </div>
          ))}

          {savingsGoals.length === 0 && (
            <div className="col-span-full py-8 text-center text-slate-500 bg-obsidian-900 rounded-2xl border border-obsidian-800">
              <PiggyBank className="w-8 h-8 mx-auto mb-2 opacity-30 text-gold-400" />
              <p className="text-xs">Aucune tirelire active pour le moment. Créez-en une ci-dessus !</p>
            </div>
          )}
        </div>
      </div>

      {/* ==================================================================== */}
      {/* 2. CHARGES FIXES MENSUELLES */}
      {/* ==================================================================== */}
      <div className="space-y-4 pt-4 border-t border-obsidian-800">
        <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-2 border-b border-obsidian-800 pb-3">
          <div>
            <h3 className="font-bold text-base text-white flex items-center gap-2">
              <Receipt className="w-5 h-5 text-gold-400" />
              Charges Fixes Récurrentes
            </h3>
            <p className="text-xs text-slate-400">
              Loyer, abonnements, factures d'énergie automatiquement prélevés sur votre revenu mensuel.
            </p>
          </div>

          <div className="px-3.5 py-1.5 rounded-xl bg-obsidian-900 border border-obsidian-750 text-xs font-mono">
            <span className="text-slate-400">Total prélevé : </span>
            <strong className="text-gold-400 font-bold">{totalActiveBills.toFixed(2)} € / mois</strong>
          </div>
        </div>

        {/* Formulaire Ajout Charge Fixe */}
        <form
          onSubmit={handleCreateBill}
          className="bg-obsidian-900 rounded-2xl p-4 border border-obsidian-800 flex flex-col sm:flex-row gap-3 items-end text-xs"
        >
          <div className="flex-1 w-full">
            <label className="text-slate-300 block mb-1">Libellé de la charge</label>
            <input
              type="text"
              value={billName}
              onChange={(e) => setBillName(e.target.value)}
              placeholder="Ex: Loyer Appartement, Netflix, Box Internet..."
              className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-white outline-none focus:border-gold-400"
            />
          </div>

          <div className="w-full sm:w-36">
            <label className="text-slate-300 block mb-1">Montant (€)</label>
            <input
              type="number"
              step="0.01"
              value={billAmount}
              onChange={(e) => setBillAmount(e.target.value)}
              placeholder="Ex: 650.00"
              className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-white font-mono outline-none focus:border-gold-400"
            />
          </div>

          <div className="w-full sm:w-44">
            <label className="text-slate-300 block mb-1">Catégorie</label>
            <select
              value={billCategory}
              onChange={(e) => setBillCategory(e.target.value as CategoryType)}
              className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-slate-200 outline-none focus:border-gold-400"
            >
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>

          <button
            type="submit"
            disabled={isSubmittingBill || !billName.trim() || !billAmount}
            className="w-full sm:w-auto px-5 py-2.5 rounded-xl bg-gold-400 hover:bg-gold-300 text-obsidian-950 font-bold text-xs flex items-center justify-center gap-1.5 transition disabled:opacity-50 shrink-0"
          >
            <Plus className="w-4 h-4" />
            <span>Ajouter la charge</span>
          </button>
        </form>

        {/* Liste des Charges Fixes */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
          {fixedBills.map((bill) => (
            <div
              key={bill.id}
              className={`p-4 rounded-xl border transition flex items-center justify-between gap-3 text-xs ${
                bill.is_active
                  ? 'bg-obsidian-900 border-obsidian-800'
                  : 'bg-obsidian-950/40 border-obsidian-850 opacity-50'
              }`}
            >
              <div>
                <span className="font-bold text-slate-200 block">{bill.name}</span>
                <span className="text-[10px] text-slate-400 font-mono">
                  {bill.category} &bull; {bill.is_active ? 'Actif' : 'Désactivé'}
                </span>
              </div>

              <div className="flex items-center gap-3">
                <span className="font-mono font-bold text-sm text-slate-100">
                  {bill.amount.toFixed(2)} €
                </span>

                <button
                  onClick={() => handleToggleBill(bill)}
                  title={bill.is_active ? 'Désactiver' : 'Activer'}
                  className="text-slate-400 hover:text-gold-400 transition"
                >
                  {bill.is_active ? (
                    <ToggleRight className="w-6 h-6 text-gold-400" />
                  ) : (
                    <ToggleLeft className="w-6 h-6 text-slate-600" />
                  )}
                </button>

                <button
                  onClick={() => handleDeleteBill(bill)}
                  title="Supprimer la charge"
                  aria-label={`Supprimer la charge ${bill.name}`}
                  className="p-1 rounded text-slate-500 hover:text-rose-400 transition"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};

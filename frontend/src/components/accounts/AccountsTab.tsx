import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ArrowRightLeft,
  Check,
  Edit2,
  Landmark,
  PiggyBank,
  Plus,
  Star,
  Target,
  Trash2,
  Wallet,
  X,
} from 'lucide-react';
import { useBudget } from '../../context/BudgetContext';
import { useConfirm } from '../common/ConfirmDialog';
import { api } from '../../services/api';
import { Account, ACCOUNT_TYPE_LABELS, AccountType, NetWorthSummary } from '../../types';
import { formatEur } from '../../utils/format';
import { TabId } from '../layout/NavigationTabs';
import { SavingsTab } from '../savings/SavingsTab';
import { BankSyncCard } from './BankSyncCard';

const BUDGET_TYPES: AccountType[] = ['checking', 'cash'];

export const AccountsTab: React.FC<{ onNavigateToTab?: (tab: TabId) => void }> = ({
  onNavigateToTab,
}) => {
  const { settings, updateSettings, syncBudget, showNotification, privacyMode } = useBudget();
  const confirm = useConfirm();

  const [section, setSection] = useState<'accounts' | 'savings'>('accounts');
  const [summary, setSummary] = useState<NetWorthSummary | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [showAddForm, setShowAddForm] = useState(false);

  // Création
  const [newName, setNewName] = useState('');
  const [newType, setNewType] = useState<AccountType>('livret_a');
  const [newInstitution, setNewInstitution] = useState('');
  const [newBalance, setNewBalance] = useState('');

  // Édition
  const [editing, setEditing] = useState(false);
  const [editName, setEditName] = useState('');
  const [editBalance, setEditBalance] = useState('');

  // Objectif d'épargne mensuel
  const [draftSavingsPct, setDraftSavingsPct] = useState<number>(
    settings?.savings_target_percent ?? 15
  );

  useEffect(() => {
    if (settings) setDraftSavingsPct(settings.savings_target_percent);
  }, [settings?.savings_target_percent]);

  const accounts = useMemo(() => summary?.accounts ?? [], [summary]);
  const selectedAccount = useMemo(
    () => accounts.find((a) => a.id === selectedId) ?? accounts[0] ?? null,
    [accounts, selectedId]
  );

  const reload = useCallback(async () => {
    try {
      const s = await api.getNetWorth();
      setSummary(s);
      if (s.accounts.length > 0) {
        setSelectedId((cur) => (cur && s.accounts.some((a) => a.id === cur) ? cur : s.accounts[0].id));
      }
    } catch (err) {
      showNotification(
        err instanceof Error ? err.message : 'Erreur de chargement des comptes',
        'error'
      );
    }
  }, [showNotification]);

  useEffect(() => {
    void reload();
  }, [reload]);

  const run = async (action: () => Promise<unknown>, success: string): Promise<boolean> => {
    try {
      setBusy(true);
      await action();
      showNotification(success, 'success');
      await reload();
      await syncBudget();
      return true;
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Opération impossible', 'error');
      return false;
    } finally {
      setBusy(false);
    }
  };

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    void run(
      () =>
        api.createAccount({
          name: newName.trim(),
          type: newType,
          institution: newInstitution.trim() || null,
          balance: parseFloat(newBalance.replace(',', '.')) || 0,
        }),
      `Compte « ${newName.trim()} » créé`
    ).then((ok) => {
      if (!ok) return;
      setNewName('');
      setNewInstitution('');
      setNewBalance('');
      setShowAddForm(false);
    });
  };

  const startEdit = (acc: Account) => {
    setEditName(acc.name);
    setEditBalance(acc.balance.toString());
    setEditing(true);
  };

  const saveEdit = (acc: Account) => {
    const balance = parseFloat(editBalance.replace(',', '.'));
    if (isNaN(balance) || !editName.trim()) {
      showNotification('Nom ou solde invalide', 'error');
      return;
    }
    void run(
      () => api.updateAccount(acc.id, { name: editName.trim(), balance }),
      'Compte mis à jour'
    ).then((ok) => ok && setEditing(false));
  };

  const handleDelete = async (acc: Account) => {
    const archived = acc.transaction_count > 0;
    const ok = await confirm({
      title: archived ? `Archiver « ${acc.name} » ?` : `Supprimer « ${acc.name} » ?`,
      message: archived
        ? 'Ce compte a un historique : il sera archivé sans perte de données.'
        : 'Ce compte n’a aucune opération, il sera supprimé.',
      confirmLabel: archived ? 'Archiver' : 'Supprimer',
      danger: true,
    });
    if (!ok) return;
    void run(
      () => api.deleteAccount(acc.id),
      archived ? 'Compte archivé' : 'Compte supprimé'
    );
  };

  const mergeTargets = (source: Account) =>
    accounts.filter((t) => t.id !== source.id && !t.bank_connection_id);

  const handleMerge = async (source: Account, targetId: number) => {
    const target = accounts.find((t) => t.id === targetId);
    if (!target) return;
    const ok = await confirm({
      title: `Fusionner « ${source.name} » dans « ${target.name} » ?`,
      message: `Les opérations et le solde (${formatEur(source.balance, privacyMode)}) rejoignent « ${target.name} ».`,
      confirmLabel: 'Fusionner',
    });
    if (!ok) return;
    void run(
      () => api.mergeAccount(source.id, targetId),
      `« ${target.name} » est désormais synchronisé`
    );
  };

  const monthlySavingsAmount = Math.round(((settings?.monthly_income ?? 0) * draftSavingsPct) / 100);
  const savingsChanged = Boolean(settings && draftSavingsPct !== settings.savings_target_percent);

  return (
    <div className="space-y-5 text-xs">
      {/* Sous-navigation Comptes <-> Tirelires & Charges fixes */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex rounded-xl bg-obsidian-900 border border-obsidian-800 p-1">
          <button
            type="button"
            onClick={() => setSection('accounts')}
            className={`min-h-[40px] px-3.5 rounded-lg text-xs font-bold inline-flex items-center gap-1.5 transition ${
              section === 'accounts'
                ? 'btn-ink bg-emerald-500 text-white'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            <Landmark className="w-3.5 h-3.5" /> Comptes &amp; Épargne
          </button>
          <button
            type="button"
            onClick={() => setSection('savings')}
            className={`min-h-[40px] px-3.5 rounded-lg text-xs font-bold inline-flex items-center gap-1.5 transition ${
              section === 'savings'
                ? 'btn-ink bg-emerald-500 text-white'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            <Target className="w-3.5 h-3.5" /> Tirelires &amp; Charges fixes
          </button>
        </div>

        {onNavigateToTab && accounts.length >= 2 && (
          <button
            type="button"
            onClick={() => onNavigateToTab('transfers')}
            className="min-h-[40px] px-3.5 rounded-xl bg-obsidian-900 hover:border-emerald-500/40 border border-obsidian-800 text-xs font-semibold text-emerald-400 inline-flex items-center gap-1.5 transition"
          >
            <ArrowRightLeft className="w-3.5 h-3.5" /> Virement interne
          </button>
        )}
      </div>

      {section === 'savings' ? (
        <SavingsTab />
      ) : !summary ? (
        <div className="space-y-4" aria-busy="true">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="skeleton h-28" />
            <div className="skeleton h-28" />
            <div className="skeleton h-28" />
          </div>
          <div className="skeleton h-64" />
        </div>
      ) : (
        <>
          {/* Bandeau Patrimoine unifié avec filets */}
          <section className="bg-obsidian-900 border border-obsidian-800 rounded-xl overflow-hidden grid grid-cols-1 sm:grid-cols-3 divide-y sm:divide-y-0 sm:divide-x divide-obsidian-800">
            <div className="p-4 sm:p-5">
              <div className="flex items-center gap-1.5 text-slate-400 text-xs font-semibold">
                <Landmark className="w-4 h-4 text-emerald-400" /> Patrimoine net
              </div>
              <div className="text-2xl font-extrabold text-white tabular-nums mt-1.5">
                {formatEur(summary.net_worth, privacyMode)}
              </div>
              <div className="text-slate-400 mt-1">{accounts.length} compte(s) actif(s)</div>
            </div>

            <div className="p-4 sm:p-5">
              <div className="flex items-center gap-1.5 text-slate-400 text-xs font-semibold">
                <Wallet className="w-4 h-4 text-emerald-400" /> Somme totale (budget)
              </div>
              <div className="text-2xl font-extrabold text-emerald-400 tabular-nums mt-1.5">
                {formatEur(summary.budget_balance, privacyMode)}
              </div>
              <div className="text-slate-400 mt-1">Comptes courants &amp; espèces</div>
            </div>

            <div className="p-4 sm:p-5">
              <div className="flex items-center gap-1.5 text-slate-400 text-xs font-semibold">
                <PiggyBank className="w-4 h-4 text-emerald-400" /> Épargne &amp; placements
              </div>
              <div className="text-2xl font-extrabold text-white tabular-nums mt-1.5">
                {formatEur(summary.savings_balance, privacyMode)}
              </div>
              <div className="text-slate-400 mt-1 truncate">
                {summary.by_type
                  .filter((t) => !BUDGET_TYPES.includes(t.type))
                  .map((t) => `${ACCOUNT_TYPE_LABELS[t.type]} ${formatEur(t.total, privacyMode)}`)
                  .join(' · ') || 'Aucun compte épargne'}
              </div>
            </div>
          </section>

          {/* Carrousel mobile / Grille desktop des comptes */}
          <section className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-bold text-white">Mes comptes</h2>
              <button
                type="button"
                onClick={() => setShowAddForm((v) => !v)}
                className="min-h-[40px] px-3 rounded-xl bg-obsidian-900 border border-obsidian-800 hover:border-emerald-500/40 text-xs font-semibold text-emerald-400 inline-flex items-center gap-1.5"
              >
                {showAddForm ? <X className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}
                {showAddForm ? 'Fermer' : 'Nouveau compte'}
              </button>
            </div>

            {showAddForm && (
              <form
                onSubmit={handleCreate}
                className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-4 grid grid-cols-1 sm:grid-cols-5 gap-3 items-end animate-toast-in"
              >
                <div>
                  <label htmlFor="acc-new-name" className="block text-[11px] font-semibold text-slate-400 mb-1">
                    Nom du compte
                  </label>
                  <input
                    id="acc-new-name"
                    value={newName}
                    onChange={(e) => setNewName(e.target.value)}
                    placeholder="Ex : Livret A"
                    required
                    className="w-full min-h-[42px] bg-obsidian-950 border border-obsidian-800 rounded-xl px-3 text-xs text-white outline-none focus:border-emerald-500"
                  />
                </div>
                <div>
                  <label htmlFor="acc-new-type" className="block text-[11px] font-semibold text-slate-400 mb-1">
                    Type
                  </label>
                  <select
                    id="acc-new-type"
                    value={newType}
                    onChange={(e) => setNewType(e.target.value as AccountType)}
                    className="w-full min-h-[42px] bg-obsidian-950 border border-obsidian-800 rounded-xl px-3 text-xs text-white outline-none"
                  >
                    {(Object.keys(ACCOUNT_TYPE_LABELS) as AccountType[]).map((t) => (
                      <option key={t} value={t}>
                        {ACCOUNT_TYPE_LABELS[t]}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="acc-new-inst" className="block text-[11px] font-semibold text-slate-400 mb-1">
                    Banque (optionnel)
                  </label>
                  <input
                    id="acc-new-inst"
                    value={newInstitution}
                    onChange={(e) => setNewInstitution(e.target.value)}
                    placeholder="Ex : Ma banque"
                    className="w-full min-h-[42px] bg-obsidian-950 border border-obsidian-800 rounded-xl px-3 text-xs text-white outline-none"
                  />
                </div>
                <div>
                  <label htmlFor="acc-new-bal" className="block text-[11px] font-semibold text-slate-400 mb-1">
                    Solde actuel (€)
                  </label>
                  <input
                    id="acc-new-bal"
                    value={newBalance}
                    onChange={(e) => setNewBalance(e.target.value)}
                    placeholder="0,00"
                    inputMode="decimal"
                    className="w-full min-h-[42px] bg-obsidian-950 border border-obsidian-800 rounded-xl px-3 text-xs font-bold tabular-nums text-white outline-none"
                  />
                </div>
                <button
                  type="submit"
                  disabled={busy}
                  className="btn-ink min-h-[42px] px-4 rounded-xl bg-emerald-500 hover:bg-emerald-600 text-white font-bold flex items-center justify-center gap-1.5 disabled:opacity-50"
                >
                  <Plus className="w-4 h-4" /> Créer le compte
                </button>
              </form>
            )}

            <div className="flex lg:grid lg:grid-cols-3 xl:grid-cols-4 gap-3 overflow-x-auto no-scrollbar pb-1 snap-x">
              {accounts.map((acc) => {
                const active = selectedAccount?.id === acc.id;
                return (
                  <button
                    key={acc.id}
                    type="button"
                    onClick={() => {
                      setSelectedId(acc.id);
                      setEditing(false);
                    }}
                    className={`min-w-[240px] lg:min-w-0 snap-start text-left rounded-xl p-4 border shadow-sm transition ${
                      active
                        ? 'btn-ink bg-emerald-500 text-white border-emerald-600'
                        : 'bg-obsidian-900 border-obsidian-800 hover:border-emerald-500/40'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className={`text-[11px] font-semibold ${active ? 'text-emerald-50' : 'text-slate-400'}`}>
                        {ACCOUNT_TYPE_LABELS[acc.type]}
                      </span>
                      {acc.is_primary && (
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                            active ? 'bg-white/20 text-white' : 'bg-emerald-500/15 text-emerald-400'
                          }`}
                        >
                          PRINCIPAL
                        </span>
                      )}
                    </div>
                    <p className={`text-base font-bold mt-2 truncate ${active ? 'text-white' : 'text-white'}`}>
                      {acc.name}
                    </p>
                    <p className={`text-2xl font-extrabold tabular-nums mt-1 ${active ? 'text-white' : 'text-white'}`}>
                      {formatEur(acc.balance, privacyMode)}
                    </p>
                    <p className={`text-[11px] mt-3 ${active ? 'text-emerald-50' : 'text-slate-400'}`}>
                      {acc.include_in_budget ? 'Inclus au budget' : 'Hors budget'} · {acc.transaction_count} op.
                      {acc.bank_connection_id ? ' · Synchro' : ''}
                    </p>
                  </button>
                );
              })}
            </div>
          </section>

          {/* Réglages du compte sélectionné & Objectifs d'épargne */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
            {selectedAccount && (
              <section className="lg:col-span-6 bg-obsidian-900 border border-obsidian-800 rounded-xl p-5 shadow-sm space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-bold text-white">{selectedAccount.name}</h3>
                    <p className="text-xs text-slate-400">
                      {ACCOUNT_TYPE_LABELS[selectedAccount.type]}
                      {selectedAccount.institution ? ` · ${selectedAccount.institution}` : ''}
                    </p>
                  </div>

                  <div className="flex items-center gap-1.5 flex-wrap">
                    {!selectedAccount.is_primary && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          void run(
                            () => api.updateAccount(selectedAccount.id, { is_primary: true }),
                            `« ${selectedAccount.name} » est désormais le compte principal`
                          )
                        }
                        title="Définir comme compte principal"
                        className="min-h-[40px] px-3 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-800 text-slate-300 hover:text-emerald-400 inline-flex items-center gap-1 text-xs font-semibold"
                      >
                        <Star className="w-3.5 h-3.5" /> Principal
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => (editing ? setEditing(false) : startEdit(selectedAccount))}
                      title="Modifier le nom ou le solde"
                      className="min-h-[40px] min-w-[40px] rounded-xl bg-obsidian-850 border border-obsidian-800 text-slate-300 hover:text-white flex items-center justify-center"
                    >
                      {editing ? <X className="w-4 h-4" /> : <Edit2 className="w-4 h-4" />}
                    </button>
                    {!selectedAccount.is_primary && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleDelete(selectedAccount)}
                        title="Supprimer ou archiver"
                        className="min-h-[40px] min-w-[40px] rounded-xl bg-obsidian-850 border border-obsidian-800 text-slate-300 hover:text-rose-400 flex items-center justify-center"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                </div>

                {editing && (
                  <div className="flex flex-wrap gap-2 p-3 rounded-xl bg-obsidian-950 border border-obsidian-800">
                    <input
                      value={editName}
                      onChange={(e) => setEditName(e.target.value)}
                      className="flex-1 min-w-[140px] min-h-[40px] bg-obsidian-900 border border-obsidian-750 rounded-xl px-3 text-xs text-white outline-none"
                    />
                    <input
                      value={editBalance}
                      onChange={(e) => setEditBalance(e.target.value)}
                      inputMode="decimal"
                      className="w-32 min-h-[40px] bg-obsidian-900 border border-obsidian-750 rounded-xl px-3 text-xs font-bold tabular-nums text-white outline-none"
                    />
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => saveEdit(selectedAccount)}
                      className="btn-ink min-h-[40px] px-3 rounded-xl bg-emerald-500 text-white font-bold inline-flex items-center gap-1"
                    >
                      <Check className="w-4 h-4" /> OK
                    </button>
                  </div>
                )}

                <div className="flex items-center justify-between gap-3 pt-3 border-t border-obsidian-800">
                  <div>
                    <p className="text-xs font-semibold text-white">Inclure dans le budget quotidien</p>
                    <p className="text-[11px] text-slate-400">
                      Alimente votre dotation et votre reste à vivre du cycle
                    </p>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={selectedAccount.include_in_budget}
                    disabled={busy}
                    onClick={() =>
                      void run(
                        () =>
                          api.updateAccount(selectedAccount.id, {
                            include_in_budget: !selectedAccount.include_in_budget,
                          }),
                        selectedAccount.include_in_budget
                          ? `« ${selectedAccount.name} » retiré du budget`
                          : `« ${selectedAccount.name} » inclus au budget`
                      )
                    }
                    className="min-h-[44px] px-2 flex items-center"
                  >
                    <span
                      className={`w-12 h-7 rounded-full p-1 transition flex items-center ${
                        selectedAccount.include_in_budget ? 'bg-emerald-500' : 'bg-obsidian-800'
                      }`}
                    >
                      <span
                        className={`w-5 h-5 rounded-full bg-white shadow transition-transform ${
                          selectedAccount.include_in_budget ? 'translate-x-5' : 'translate-x-0'
                        }`}
                      />
                    </span>
                  </button>
                </div>

                {selectedAccount.bank_connection_id &&
                  !selectedAccount.is_primary &&
                  mergeTargets(selectedAccount).length > 0 && (
                    <div className="pt-3 border-t border-obsidian-800 flex items-center justify-between gap-2">
                      <span className="text-xs text-slate-400">Rattacher à un compte manuel :</span>
                      <select
                        value=""
                        disabled={busy}
                        onChange={(e) => e.target.value && void handleMerge(selectedAccount, Number(e.target.value))}
                        className="min-h-[40px] bg-obsidian-950 border border-obsidian-800 rounded-xl px-3 text-xs text-white"
                      >
                        <option value="">Fusionner avec…</option>
                        {mergeTargets(selectedAccount).map((t) => (
                          <option key={t.id} value={t.id}>
                            {t.name}
                          </option>
                        ))}
                      </select>
                    </div>
                  )}
              </section>
            )}

            {/* Paramètres d'épargne réelle */}
            {settings && (
              <section className="lg:col-span-6 bg-obsidian-900 border border-obsidian-800 rounded-xl p-5 shadow-sm space-y-4">
                <h3 className="text-sm font-bold text-white">Stratégie d&apos;épargne automatique</h3>

                <div className="space-y-2">
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="font-semibold text-white">Objectif d&apos;épargne mensuel</span>
                    <span className="font-bold text-emerald-400 tabular-nums">
                      {draftSavingsPct} % ({formatEur(monthlySavingsAmount, privacyMode)})
                    </span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={40}
                    step={1}
                    value={draftSavingsPct}
                    onChange={(e) => setDraftSavingsPct(Number(e.target.value))}
                    className="w-full h-2 accent-emerald-500 cursor-pointer"
                  />
                  <div className="flex items-center justify-between text-[11px] text-slate-400">
                    <span>Déduit avant le calcul de votre dotation quotidienne</span>
                    {savingsChanged && (
                      <button
                        type="button"
                        onClick={() =>
                          void updateSettings({ ...settings, savings_target_percent: draftSavingsPct })
                        }
                        className="btn-ink min-h-[34px] px-3 rounded-lg bg-emerald-500 text-white font-bold"
                      >
                        Appliquer ({draftSavingsPct} %)
                      </button>
                    )}
                  </div>
                </div>

                <div className="flex items-center justify-between gap-3 pt-3 border-t border-obsidian-800">
                  <div>
                    <p className="text-xs font-semibold text-white">Micro-épargne par arrondi</p>
                    <p className="text-[11px] text-slate-400">
                      Arrondit virtuellement chaque dépense à l&apos;euro supérieur
                    </p>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={settings.round_up_savings_enabled}
                    onClick={() =>
                      void updateSettings({
                        ...settings,
                        round_up_savings_enabled: !settings.round_up_savings_enabled,
                      })
                    }
                    className="min-h-[44px] px-2 flex items-center"
                  >
                    <span
                      className={`w-12 h-7 rounded-full p-1 transition flex items-center ${
                        settings.round_up_savings_enabled ? 'bg-emerald-500' : 'bg-obsidian-800'
                      }`}
                    >
                      <span
                        className={`w-5 h-5 rounded-full bg-white shadow transition-transform ${
                          settings.round_up_savings_enabled ? 'translate-x-5' : 'translate-x-0'
                        }`}
                      />
                    </span>
                  </button>
                </div>
              </section>
            )}
          </div>

          {/* Synchronisation Open Banking */}
          <BankSyncCard
            onChanged={async () => {
              await reload();
              await syncBudget();
            }}
          />
        </>
      )}
    </div>
  );
};

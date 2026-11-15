import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useBudget } from '../../context/BudgetContext';
import { useConfirm } from '../common/ConfirmDialog';
import { api } from '../../services/api';
import { Account, AccountTransfer, AccountType, ACCOUNT_TYPE_LABELS, NetWorthSummary } from '../../types';
import { BankSyncCard } from './BankSyncCard';
import {
  ArrowRight,
  ArrowRightLeft,
  Check,
  Edit2,
  Landmark,
  PiggyBank,
  Plus,
  Star,
  Trash2,
  Wallet,
  X,
} from 'lucide-react';

const inputClass =
  'w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-xs text-white outline-none focus:border-gold-400';

const formatEur = (value: number) =>
  value.toLocaleString('fr-FR', { style: 'currency', currency: 'EUR' });

const BUDGET_TYPES: AccountType[] = ['checking', 'cash'];

export const AccountsTab: React.FC = () => {
  const { syncBudget, showNotification } = useBudget();
  const confirm = useConfirm();

  const [summary, setSummary] = useState<NetWorthSummary | null>(null);
  const [transfers, setTransfers] = useState<AccountTransfer[]>([]);
  const [busy, setBusy] = useState(false);

  // Nouveau compte
  const [newName, setNewName] = useState('');
  const [newType, setNewType] = useState<AccountType>('livret_a');
  const [newInstitution, setNewInstitution] = useState('');
  const [newBalance, setNewBalance] = useState('');

  // Édition en ligne
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editName, setEditName] = useState('');
  const [editBalance, setEditBalance] = useState('');
  const [editInBudget, setEditInBudget] = useState(true);

  // Virement interne
  const [fromId, setFromId] = useState<number | ''>('');
  const [toId, setToId] = useState<number | ''>('');
  const [transferAmount, setTransferAmount] = useState('');
  const [transferLabel, setTransferLabel] = useState('');

  const accounts = useMemo(() => summary?.accounts ?? [], [summary]);
  const accountName = useCallback(
    (id: number) => accounts.find((a) => a.id === id)?.name ?? `Compte #${id}`,
    [accounts],
  );

  const reload = useCallback(async () => {
    try {
      const [s, t] = await Promise.all([api.getNetWorth(), api.getTransfers()]);
      setSummary(s);
      setTransfers(t);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de chargement des comptes', 'error');
    }
  }, [showNotification]);

  useEffect(() => {
    reload();
  }, [reload]);

  // Toute modification de solde impacte le budget : on resynchronise l'ensemble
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
    run(
      () =>
        api.createAccount({
          name: newName.trim(),
          type: newType,
          institution: newInstitution.trim() || null,
          balance: parseFloat(newBalance.replace(',', '.')) || 0,
        }),
      `Compte « ${newName.trim()} » créé`,
    ).then((ok) => {
      if (!ok) return;
      setNewName('');
      setNewInstitution('');
      setNewBalance('');
    });
  };

  const startEdit = (a: Account) => {
    setEditingId(a.id);
    setEditName(a.name);
    setEditBalance(a.balance.toString());
    setEditInBudget(a.include_in_budget);
  };

  const saveEdit = (a: Account) => {
    const balance = parseFloat(editBalance.replace(',', '.'));
    if (isNaN(balance)) {
      showNotification('Solde invalide', 'error');
      return;
    }
    run(
      () => api.updateAccount(a.id, { name: editName.trim(), balance, include_in_budget: editInBudget }),
      'Compte mis à jour',
    ).then((ok) => ok && setEditingId(null));
  };

  const handleDelete = async (a: Account) => {
    const archived = a.transaction_count > 0;
    const ok = await confirm({
      title: archived ? `Archiver « ${a.name} » ?` : `Supprimer « ${a.name} » ?`,
      message: archived
        ? 'Ce compte a un historique : il sera archivé (masqué) et non supprimé.'
        : 'Ce compte n’a aucune opération, il sera supprimé.',
      confirmLabel: archived ? 'Archiver' : 'Supprimer',
      danger: true,
    });
    if (!ok) return;
    run(() => api.deleteAccount(a.id), a.transaction_count > 0 ? 'Compte archivé' : 'Compte supprimé');
  };

  // Comptes manuels (non reliés à une banque) dans lesquels fusionner un compte synchronisé
  const mergeTargets = (source: Account) => accounts.filter((t) => t.id !== source.id && !t.bank_connection_id);

  const handleMerge = async (source: Account, targetId: number) => {
    const target = accounts.find((t) => t.id === targetId);
    if (!target) return;
    const ok = await confirm({
      title: `Fusionner « ${source.name} » dans « ${target.name} » ?`,
      message:
        `Les opérations bancaires rejoignent « ${target.name} », qui sera désormais synchronisé avec la banque ` +
        `et prendra le solde bancaire réel (${formatEur(source.balance)}).`,
      confirmLabel: 'Fusionner',
    });
    if (!ok) return;
    run(() => api.mergeAccount(source.id, targetId), `« ${target.name} » est maintenant synchronisé avec la banque`);
  };

  const handleTransfer = (e: React.FormEvent) => {
    e.preventDefault();
    const amount = parseFloat(transferAmount.replace(',', '.'));
    if (fromId === '' || toId === '' || fromId === toId) {
      showNotification('Choisissez deux comptes différents.', 'error');
      return;
    }
    if (isNaN(amount) || amount <= 0) {
      showNotification('Montant invalide', 'error');
      return;
    }
    run(
      () =>
        api.createTransfer({
          from_account_id: fromId,
          to_account_id: toId,
          amount,
          label: transferLabel.trim() || undefined,
        }),
      `Virement de ${formatEur(amount)} effectué`,
    ).then((ok) => {
      if (!ok) return;
      setTransferAmount('');
      setTransferLabel('');
    });
  };

  if (!summary) return null;

  return (
    <div className="space-y-6 text-xs">
      {/* PATRIMOINE */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="bg-obsidian-900 rounded-2xl p-5 border border-gold-400/30 shadow-xl">
          <div className="flex items-center gap-2 text-slate-400 font-mono uppercase tracking-wider text-[10px]">
            <Landmark className="w-4 h-4 text-gold-400" /> Patrimoine net
          </div>
          <div className="text-2xl font-extrabold text-white mt-2">{formatEur(summary.net_worth)}</div>
          <div className="text-slate-500 mt-1">{accounts.length} compte(s) actif(s)</div>
        </div>
        <div className="bg-obsidian-900 rounded-2xl p-5 border border-obsidian-800 shadow-xl">
          <div className="flex items-center gap-2 text-slate-400 font-mono uppercase tracking-wider text-[10px]">
            <Wallet className="w-4 h-4 text-emerald-400" /> Disponible budget
          </div>
          <div className="text-2xl font-extrabold text-white mt-2">{formatEur(summary.budget_balance)}</div>
          <div className="text-slate-500 mt-1">Comptes utilisés pour le budget quotidien</div>
        </div>
        <div className="bg-obsidian-900 rounded-2xl p-5 border border-obsidian-800 shadow-xl">
          <div className="flex items-center gap-2 text-slate-400 font-mono uppercase tracking-wider text-[10px]">
            <PiggyBank className="w-4 h-4 text-sky-400" /> Épargne &amp; placements
          </div>
          <div className="text-2xl font-extrabold text-white mt-2">{formatEur(summary.savings_balance)}</div>
          <div className="text-slate-500 mt-1">
            {summary.by_type
              .filter((t) => !BUDGET_TYPES.includes(t.type))
              .map((t) => `${ACCOUNT_TYPE_LABELS[t.type]} ${formatEur(t.total)}`)
              .join(' • ') || 'Aucun compte épargne'}
          </div>
        </div>
      </div>

      {/* LISTE DES COMPTES */}
      <div className="bg-obsidian-900 rounded-2xl p-6 border border-obsidian-800 shadow-xl">
        <h3 className="font-bold text-base text-white mb-4">Mes comptes</h3>
        <div className="space-y-2">
          {accounts.map((a) => (
            <div
              key={a.id}
              className="flex flex-col sm:flex-row sm:items-center gap-3 p-4 rounded-xl bg-obsidian-950 border border-obsidian-800"
            >
              {editingId === a.id ? (
                <>
                  <input value={editName} onChange={(e) => setEditName(e.target.value)} className={inputClass} />
                  <input
                    value={editBalance}
                    onChange={(e) => setEditBalance(e.target.value)}
                    inputMode="decimal"
                    className={`${inputClass} sm:w-36 font-mono`}
                  />
                  <label className="flex items-center gap-2 text-slate-300 whitespace-nowrap">
                    <input
                      type="checkbox"
                      checked={editInBudget}
                      onChange={(e) => setEditInBudget(e.target.checked)}
                      className="w-4 h-4 rounded"
                    />
                    Inclus au budget
                  </label>
                  <div className="flex gap-1.5">
                    <button
                      onClick={() => saveEdit(a)}
                      disabled={busy}
                      title="Enregistrer"
                      className="p-2 rounded-lg bg-emerald-500/15 text-emerald-300 hover:bg-emerald-500/25"
                    >
                      <Check className="w-4 h-4" />
                    </button>
                    <button
                      onClick={() => setEditingId(null)}
                      title="Annuler"
                      className="p-2 rounded-lg bg-obsidian-800 text-slate-400 hover:text-white"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  </div>
                </>
              ) : (
                <>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-bold text-sm text-white">{a.name}</span>
                      {a.is_primary && (
                        <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-gold-400/10 text-gold-300 border border-gold-400/30">
                          PRINCIPAL
                        </span>
                      )}
                      {a.include_in_budget && (
                        <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-300 border border-emerald-500/30">
                          BUDGET
                        </span>
                      )}
                      {a.bank_connection_id && (
                        <span
                          title={a.last_synced_at ? `Dernière synchro : ${new Date(`${a.last_synced_at}Z`).toLocaleString('fr-FR')}` : 'Jamais synchronisé'}
                          className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-sky-500/10 text-sky-300 border border-sky-500/30"
                        >
                          SYNCHRO BANCAIRE
                        </span>
                      )}
                    </div>
                    <div className="text-slate-500 mt-0.5">
                      {ACCOUNT_TYPE_LABELS[a.type]}
                      {a.institution ? ` • ${a.institution}` : ''} • {a.transaction_count} opération(s)
                    </div>
                  </div>
                  <div className="font-mono font-bold text-base text-slate-100 sm:text-right">{formatEur(a.balance)}</div>
                  <div className="flex gap-1.5">
                    {a.bank_connection_id && !a.is_primary && mergeTargets(a).length > 0 && (
                      <select
                        value=""
                        disabled={busy}
                        title="Fusionner ce compte bancaire avec un compte saisi manuellement"
                        onChange={(e) => e.target.value && handleMerge(a, Number(e.target.value))}
                        className="bg-obsidian-850 border border-obsidian-750 rounded-lg px-2 text-slate-300 max-w-[9rem]"
                      >
                        <option value="">Fusionner avec…</option>
                        {mergeTargets(a).map((t) => (
                          <option key={t.id} value={t.id}>
                            {t.name}
                          </option>
                        ))}
                      </select>
                    )}
                    {!a.is_primary && (
                      <button
                        onClick={() => run(() => api.updateAccount(a.id, { is_primary: true }), `« ${a.name} » est le compte principal`)}
                        disabled={busy}
                        title="Définir comme compte principal (imports par défaut)"
                        className="p-2 rounded-lg bg-obsidian-850 text-slate-400 hover:text-gold-300"
                      >
                        <Star className="w-4 h-4" />
                      </button>
                    )}
                    <button
                      onClick={() => startEdit(a)}
                      title="Modifier"
                      className="p-2 rounded-lg bg-obsidian-850 text-slate-400 hover:text-white"
                    >
                      <Edit2 className="w-4 h-4" />
                    </button>
                    {!a.is_primary && (
                      <button
                        onClick={() => handleDelete(a)}
                        disabled={busy}
                        title="Supprimer / archiver"
                        className="p-2 rounded-lg bg-obsidian-850 text-slate-400 hover:text-rose-400"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                </>
              )}
            </div>
          ))}
        </div>

        {/* AJOUT */}
        <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-5 gap-2 mt-5 pt-5 border-t border-obsidian-800">
          <input
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="Nom (ex. Livret A)"
            className={inputClass}
            required
          />
          <select value={newType} onChange={(e) => setNewType(e.target.value as AccountType)} className={inputClass}>
            {(Object.keys(ACCOUNT_TYPE_LABELS) as AccountType[]).map((t) => (
              <option key={t} value={t}>
                {ACCOUNT_TYPE_LABELS[t]}
              </option>
            ))}
          </select>
          <input
            value={newInstitution}
            onChange={(e) => setNewInstitution(e.target.value)}
            placeholder="Banque (optionnel)"
            className={inputClass}
          />
          <input
            value={newBalance}
            onChange={(e) => setNewBalance(e.target.value)}
            placeholder="Solde actuel (€)"
            inputMode="decimal"
            className={`${inputClass} font-mono`}
          />
          <button
            type="submit"
            disabled={busy}
            className="px-4 py-2 rounded-xl bg-gradient-to-r from-gold-500 to-gold-400 text-obsidian-950 font-bold flex items-center justify-center gap-1.5 disabled:opacity-50"
          >
            <Plus className="w-4 h-4" /> Ajouter
          </button>
        </form>
        <p className="text-slate-500 mt-2">
          Les comptes courants et espèces sont inclus au budget quotidien ; l'épargne et les placements comptent
          uniquement dans le patrimoine (modifiable par compte).
        </p>
      </div>

      {/* SYNCHRONISATION BANCAIRE */}
      <BankSyncCard
        onChanged={async () => {
          await reload();
          await syncBudget();
        }}
      />

      {/* VIREMENTS */}
      {accounts.length >= 2 && (
        <div className="bg-obsidian-900 rounded-2xl p-6 border border-obsidian-800 shadow-xl">
          <h3 className="font-bold text-base text-white mb-1 flex items-center gap-2">
            <ArrowRightLeft className="w-4 h-4 text-gold-400" /> Virement entre comptes
          </h3>
          <p className="text-slate-500 mb-4">
            Un virement interne n'est pas une dépense : il ne fausse ni la médiane ni le budget du cycle.
          </p>
          <form onSubmit={handleTransfer} className="grid grid-cols-1 sm:grid-cols-[1fr_auto_1fr_8rem_1fr_auto] gap-2 items-center">
            <select value={fromId} onChange={(e) => setFromId(e.target.value ? Number(e.target.value) : '')} className={inputClass} required>
              <option value="">Depuis…</option>
              {accounts.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name} ({formatEur(a.balance)})
                </option>
              ))}
            </select>
            <ArrowRight className="w-4 h-4 text-slate-500 hidden sm:block" />
            <select value={toId} onChange={(e) => setToId(e.target.value ? Number(e.target.value) : '')} className={inputClass} required>
              <option value="">Vers…</option>
              {accounts
                .filter((a) => a.id !== fromId)
                .map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
            </select>
            <input
              value={transferAmount}
              onChange={(e) => setTransferAmount(e.target.value)}
              placeholder="Montant €"
              inputMode="decimal"
              className={`${inputClass} font-mono`}
              required
            />
            <input
              value={transferLabel}
              onChange={(e) => setTransferLabel(e.target.value)}
              placeholder="Libellé (optionnel)"
              className={inputClass}
            />
            <button
              type="submit"
              disabled={busy}
              className="px-4 py-2 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 text-gold-300 font-bold disabled:opacity-50"
            >
              Virer
            </button>
          </form>

          {transfers.length > 0 && (
            <div className="mt-5 pt-4 border-t border-obsidian-800 space-y-1.5">
              <h4 className="font-mono uppercase tracking-wider text-[10px] text-slate-400 mb-2">Historique</h4>
              {transfers.slice(0, 15).map((t) => (
                <div key={t.id} className="flex items-center gap-3 py-1.5">
                  <span className="font-mono text-slate-500 w-20">{t.date}</span>
                  <span className="flex-1 text-slate-300 truncate">
                    {accountName(t.from_account_id)} → {accountName(t.to_account_id)}
                    {t.label ? <span className="text-slate-500"> • {t.label}</span> : null}
                  </span>
                  <span className="font-mono font-bold text-slate-100">{formatEur(t.amount)}</span>
                  <button
                    onClick={async () => {
                      const ok = await confirm({
                        title: 'Annuler ce virement ?',
                        message: 'Les soldes des deux comptes seront rétablis.',
                        confirmLabel: 'Annuler le virement',
                        cancelLabel: 'Garder',
                        danger: true,
                      });
                      if (ok) run(() => api.deleteTransfer(t.id), 'Virement annulé');
                    }}
                    title="Annuler le virement"
                    className="p-1.5 rounded-lg text-slate-500 hover:text-rose-400"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

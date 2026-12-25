import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ArrowRight,
  ArrowRightLeft,
  ArrowUpDown,
  Check,
  Landmark,
  Trash2,
} from 'lucide-react';
import { useBudget } from '../../context/BudgetContext';
import { useConfirm } from '../common/ConfirmDialog';
import { api } from '../../services/api';
import { ACCOUNT_TYPE_LABELS, Account, AccountTransfer } from '../../types';
import { formatEur } from '../../utils/format';
import { TabId } from '../layout/NavigationTabs';

interface TransfersTabProps {
  onNavigateToTab: (tab: TabId) => void;
}

export const TransfersTab: React.FC<TransfersTabProps> = ({ onNavigateToTab }) => {
  const { syncBudget, showNotification, privacyMode } = useBudget();
  const confirm = useConfirm();

  const [accounts, setAccounts] = useState<Account[]>([]);
  const [transfers, setTransfers] = useState<AccountTransfer[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  const [fromId, setFromId] = useState<number | null>(null);
  const [toId, setToId] = useState<number | null>(null);
  const [amountInput, setAmountInput] = useState('150');
  const [label, setLabel] = useState('');
  const [successSummary, setSuccessSummary] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [summary, list] = await Promise.all([api.getNetWorth(), api.getTransfers()]);
      setAccounts(summary.accounts);
      setTransfers(list);
      if (summary.accounts.length >= 2) {
        setFromId((cur) =>
          cur && summary.accounts.some((a) => a.id === cur) ? cur : summary.accounts[0].id
        );
        setToId((cur) => {
          if (cur && summary.accounts.some((a) => a.id === cur)) return cur;
          return summary.accounts[1].id;
        });
      }
    } catch (err) {
      showNotification(
        err instanceof Error ? err.message : 'Erreur de chargement des virements',
        'error'
      );
    } finally {
      setLoading(false);
    }
  }, [showNotification]);

  useEffect(() => {
    void load();
  }, [load]);

  const accountName = useCallback(
    (id: number) => accounts.find((a) => a.id === id)?.name ?? `Compte #${id}`,
    [accounts]
  );

  const fromAccount = useMemo(
    () => accounts.find((a) => a.id === fromId) ?? accounts[0] ?? null,
    [accounts, fromId]
  );
  const toAccount = useMemo(
    () => accounts.find((a) => a.id === toId) ?? accounts[1] ?? accounts[0] ?? null,
    [accounts, toId]
  );

  const parsedAmount = Math.max(0, parseFloat(amountInput.replace(',', '.')) || 0);
  const sameAccount = Boolean(fromAccount && toAccount && fromAccount.id === toAccount.id);
  const insufficient = Boolean(fromAccount && parsedAmount > fromAccount.balance);
  const canSubmit = Boolean(
    fromAccount && toAccount && !sameAccount && !insufficient && parsedAmount > 0 && !busy
  );

  const handleSwap = () => {
    if (!fromAccount || !toAccount) return;
    setFromId(toAccount.id);
    setToId(fromAccount.id);
  };

  const handleTransfer = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!fromAccount || !toAccount || !canSubmit) return;
    try {
      setBusy(true);
      await api.createTransfer({
        from_account_id: fromAccount.id,
        to_account_id: toAccount.id,
        amount: parsedAmount,
        label: label.trim() || undefined,
      });
      const formatted = parsedAmount.toLocaleString('fr-FR', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      });
      setSuccessSummary(`${formatted} € déplacés de « ${fromAccount.name} » vers « ${toAccount.name} »`);
      setLabel('');
      showNotification('Virement interne effectué', 'success');
      await load();
      await syncBudget();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Virement impossible', 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (tr: AccountTransfer) => {
    const ok = await confirm({
      title: 'Annuler ce virement interne ?',
      message: 'Les soldes des deux comptes seront rétablis à leur valeur précédente.',
      confirmLabel: 'Annuler le virement',
      cancelLabel: 'Garder',
      danger: true,
    });
    if (!ok) return;
    try {
      setBusy(true);
      await api.deleteTransfer(tr.id);
      showNotification('Virement annulé et soldes rétablis', 'success');
      await load();
      await syncBudget();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Annulation impossible', 'error');
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5" aria-busy="true">
        <div className="lg:col-span-7 skeleton h-96" />
        <div className="lg:col-span-5 skeleton h-96" />
      </div>
    );
  }

  if (accounts.length < 2) {
    return (
      <div className="bg-obsidian-900 border border-obsidian-800 rounded-xl p-8 text-center space-y-4 max-w-xl mx-auto">
        <div className="w-14 h-14 rounded-xl bg-emerald-500/15 text-emerald-400 flex items-center justify-center mx-auto">
          <Landmark className="w-7 h-7" />
        </div>
        <h2 className="text-base font-extrabold text-white">Ajoutez un second compte pour effectuer un virement</h2>
        <p className="text-xs text-slate-400 leading-relaxed">
          Les virements internes déplacent des fonds entre vos comptes (par exemple de votre Compte Courant vers un Livret A ou porte-monnaie Espèces) sans fausser vos dépenses ni votre médiane.
        </p>
        <button
          type="button"
          onClick={() => onNavigateToTab('accounts')}
          className="btn-ink min-h-[44px] px-5 rounded-xl bg-emerald-500 hover:bg-emerald-600 text-white text-xs font-bold inline-flex items-center gap-2 transition"
        >
          Créer un second compte <ArrowRight className="w-4 h-4" />
        </button>
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
      {/* Flux de virement sans friction */}
      <section className="lg:col-span-7 bg-obsidian-900 border border-obsidian-800 rounded-xl p-5 sm:p-6 shadow-sm space-y-5">
        <div className="rounded-xl p-3 bg-emerald-500/15 text-emerald-400 text-xs font-medium flex items-center gap-2">
          <ArrowRightLeft className="w-4 h-4 shrink-0" />
          <span>Virement interne entre vos comptes : n&apos;altère ni vos dépenses ni la médiane du cycle.</span>
        </div>

        {successSummary ? (
          <div className="rounded-xl p-6 text-center space-y-3 bg-emerald-500/10 border border-emerald-500/25 animate-toast-in">
            <div className="w-12 h-12 rounded-full bg-emerald-500 text-white mx-auto flex items-center justify-center">
              <Check className="w-6 h-6" />
            </div>
            <h3 className="text-base font-extrabold text-emerald-400">Virement interne effectué</h3>
            <p className="text-xs text-slate-300 tabular-nums">{successSummary}</p>
            <button
              type="button"
              onClick={() => setSuccessSummary(null)}
              className="btn-ink min-h-[44px] px-5 rounded-xl bg-emerald-500 hover:bg-emerald-600 text-white text-xs font-bold transition"
            >
              Nouveau virement
            </button>
          </div>
        ) : (
          <form onSubmit={handleTransfer} className="space-y-4">
            <div className="space-y-2">
              <p className="text-xs font-semibold text-slate-400">Depuis le compte</p>
              <div className="flex gap-2 overflow-x-auto no-scrollbar pb-1">
                {accounts.map((acc) => {
                  const selected = fromAccount?.id === acc.id;
                  return (
                    <button
                      key={acc.id}
                      type="button"
                      onClick={() => setFromId(acc.id)}
                      className={`min-h-[44px] shrink-0 px-3.5 py-2.5 rounded-xl border text-left transition ${
                        selected
                          ? 'border-emerald-500 bg-emerald-500/10 text-white'
                          : 'border-obsidian-800 bg-obsidian-850 text-slate-300 hover:border-obsidian-700'
                      }`}
                    >
                      <p className="text-xs font-bold">{acc.name}</p>
                      <p className="text-[11px] text-slate-400 tabular-nums">
                        {formatEur(acc.balance, privacyMode)} · {ACCOUNT_TYPE_LABELS[acc.type]}
                      </p>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="flex justify-center">
              <button
                type="button"
                onClick={handleSwap}
                aria-label="Inverser compte source et compte cible"
                className="min-h-[44px] min-w-[44px] rounded-full bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-800 text-slate-300 hover:text-emerald-400 flex items-center justify-center transition"
              >
                <ArrowUpDown className="w-4 h-4" />
              </button>
            </div>

            <div className="space-y-2">
              <p className="text-xs font-semibold text-slate-400">Vers le compte</p>
              <div className="flex gap-2 overflow-x-auto no-scrollbar pb-1">
                {accounts.map((acc) => {
                  const selected = toAccount?.id === acc.id;
                  return (
                    <button
                      key={acc.id}
                      type="button"
                      onClick={() => setToId(acc.id)}
                      className={`min-h-[44px] shrink-0 px-3.5 py-2.5 rounded-xl border text-left transition ${
                        selected
                          ? 'border-emerald-500 bg-emerald-500/10 text-white'
                          : 'border-obsidian-800 bg-obsidian-850 text-slate-300 hover:border-obsidian-700'
                      }`}
                    >
                      <p className="text-xs font-bold">{acc.name}</p>
                      <p className="text-[11px] text-slate-400 tabular-nums">
                        {formatEur(acc.balance, privacyMode)} · {ACCOUNT_TYPE_LABELS[acc.type]}
                      </p>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="pt-2 text-center space-y-2">
              <label htmlFor="internal-transfer-amount" className="text-xs text-slate-400 block">
                Montant du virement
              </label>
              <div className="flex items-center justify-center gap-1.5">
                <input
                  id="internal-transfer-amount"
                  type="number"
                  step="0.01"
                  min="0"
                  value={amountInput}
                  onChange={(e) => setAmountInput(e.target.value)}
                  className="w-44 text-center text-4xl font-extrabold tabular-nums bg-transparent text-white outline-none border-b-2 border-obsidian-750 focus:border-emerald-500 pb-1"
                />
                <span className="text-2xl font-bold text-slate-400">€</span>
              </div>

              <div className="flex justify-center gap-2 pt-1">
                {[50, 100, 250].map((inc) => (
                  <button
                    key={inc}
                    type="button"
                    onClick={() => setAmountInput(String(parsedAmount + inc))}
                    className="min-h-[40px] px-3.5 rounded-full bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-800 text-xs font-semibold text-slate-200 tabular-nums transition"
                  >
                    +{inc} €
                  </button>
                ))}
              </div>

              {sameAccount && (
                <p className="text-xs font-semibold text-rose-400">Sélectionnez deux comptes différents.</p>
              )}
              {insufficient && fromAccount && (
                <p className="text-xs font-semibold text-rose-400 tabular-nums">
                  Solde insuffisant sur {fromAccount.name} ({formatEur(fromAccount.balance, privacyMode)}).
                </p>
              )}
            </div>

            <div>
              <label htmlFor="internal-transfer-label" className="text-xs text-slate-400 block mb-1">
                Libellé interne (optionnel)
              </label>
              <input
                id="internal-transfer-label"
                type="text"
                value={label}
                onChange={(e) => setLabel(e.target.value)}
                placeholder="Ex : Épargne mensuelle Livret A"
                className="w-full min-h-[44px] px-3.5 rounded-xl bg-obsidian-950 border border-obsidian-800 text-xs text-white outline-none focus:border-emerald-500"
              />
            </div>

            <button
              type="submit"
              disabled={!canSubmit}
              className="btn-ink w-full min-h-[48px] rounded-xl bg-emerald-500 hover:bg-emerald-600 disabled:opacity-40 text-white text-sm font-bold tabular-nums transition shadow-sm"
            >
              Virer {parsedAmount > 0 ? parsedAmount.toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '0,00'} €
            </button>
          </form>
        )}
      </section>

      {/* Historique des virements */}
      <section className="lg:col-span-5 bg-obsidian-900 border border-obsidian-800 rounded-xl p-5 sm:p-6 shadow-sm space-y-3">
        <h3 className="text-sm font-bold text-white">Historique des virements internes</h3>
        {transfers.length === 0 ? (
          <p className="text-xs text-slate-400 py-6 text-center">Aucun virement interne enregistré.</p>
        ) : (
          <div className="divide-y divide-obsidian-800">
            {transfers.slice(0, 20).map((tr) => (
              <div key={tr.id} className="py-3 flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-xs font-bold text-white truncate">
                    {accountName(tr.from_account_id)} → {accountName(tr.to_account_id)}
                  </p>
                  <p className="text-[11px] text-slate-400 truncate mt-0.5">
                    {tr.date}
                    {tr.label ? ` · ${tr.label}` : ''}
                  </p>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <span className="text-xs font-bold text-white tabular-nums">
                    {formatEur(tr.amount, privacyMode)}
                  </span>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDelete(tr)}
                    title="Annuler ce virement"
                    aria-label="Annuler ce virement"
                    className="min-h-[40px] min-w-[40px] rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-800 text-slate-400 hover:text-rose-400 flex items-center justify-center transition"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
};

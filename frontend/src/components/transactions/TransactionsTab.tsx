import React, { useRef, useState } from 'react';
import { useBudget } from '../../context/BudgetContext';
import { openQuickAdd } from '../common/quickAdd';
import { api } from '../../services/api';
import { CATEGORIES, CategoryType, IngestionPreviewResponse, Transaction } from '../../types';
import { IngestionPreviewModal } from './IngestionPreviewModal';
import { MerchantRulesModal } from './MerchantRulesModal';
import { BudgetScopeMenu } from './BudgetScopeMenu';
import { budgetScopeBadge } from './budgetScope';
import {
  UploadCloud,
  FileText,
  Search,
  Filter,
  Trash2,
  Edit2,
  Check,
  X,
  BookmarkCheck,
  ArrowUpDown,
} from 'lucide-react';

export const TransactionsTab: React.FC = () => {
  const { transactions, refreshAll, syncBudget, showNotification, accounts, deleteTransactionWithUndo, setBudgetScope } =
    useBudget();
  const multiAccount = accounts.length > 1;
  const primaryId = accounts.find((a) => a.is_primary)?.id ?? null;
  const accountLabel = (id: number | null) =>
    accounts.find((a) => a.id === (id ?? primaryId))?.name ?? '—';
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [previewData, setPreviewData] = useState<IngestionPreviewResponse | null>(null);
  const [showRulesModal, setShowRulesModal] = useState(false);
  const [isUploading, setIsUploading] = useState(false);

  // Filtres & Recherche
  const [searchTerm, setSearchTerm] = useState('');
  const [categoryFilter, setCategoryFilter] = useState<string>('all');
  const [accountFilter, setAccountFilter] = useState<string>('all');
  const [sortOrder, setSortOrder] = useState<'desc' | 'asc'>('desc');

  // Édition en ligne
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editMerchant, setEditMerchant] = useState('');
  const [editAmount, setEditAmount] = useState('');
  const [editCategory, setEditCategory] = useState<CategoryType>('Other');
  const [editAccountId, setEditAccountId] = useState<number | null>(null);

  const handleFileUpload = async (file: File) => {
    try {
      setIsUploading(true);
      const res = await api.previewIngestFile(file);
      setPreviewData(res);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : "Erreur d'analyse du fichier", 'error');
    } finally {
      setIsUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      handleFileUpload(e.dataTransfer.files[0]);
    }
  };

  const startEdit = (tx: Transaction) => {
    setEditingId(tx.id);
    setEditMerchant(tx.clean_merchant);
    setEditAmount(tx.amount.toString());
    setEditCategory(tx.category);
    setEditAccountId(tx.account_id ?? primaryId);
  };

  const cancelEdit = () => {
    setEditingId(null);
  };

  const saveEdit = async (id: number) => {
    const parsedAmount = parseFloat(editAmount);
    if (isNaN(parsedAmount) || parsedAmount <= 0) {
      showNotification('Montant invalide', 'error');
      return;
    }

    try {
      await api.updateTransaction(id, {
        clean_merchant: editMerchant.trim(),
        amount: parsedAmount,
        category: editCategory,
        ...(editAccountId !== null ? { account_id: editAccountId } : {}),
      });
      showNotification('Transaction mise à jour', 'success');
      setEditingId(null);
      await syncBudget();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de mise à jour', 'error');
    }
  };

  // Pas de confirmation : la suppression est annulable depuis la notification
  const handleDelete = (id: number) => {
    const tx = transactions.find((t) => t.id === id);
    if (tx) deleteTransactionWithUndo(tx);
  };

  // Filtrage
  const filteredTransactions = transactions
    .filter((tx) => {
      const matchSearch =
        tx.clean_merchant.toLowerCase().includes(searchTerm.toLowerCase()) ||
        tx.raw_text.toLowerCase().includes(searchTerm.toLowerCase());
      const matchCat = categoryFilter === 'all' || tx.category === categoryFilter;
      const matchAccount =
        accountFilter === 'all' || String(tx.account_id ?? primaryId) === accountFilter;
      return matchSearch && matchCat && matchAccount;
    })
    .sort((a, b) => {
      if (sortOrder === 'desc') {
        return new Date(b.date).getTime() - new Date(a.date).getTime();
      }
      return new Date(a.date).getTime() - new Date(b.date).getTime();
    });

  const totalFiltered = filteredTransactions.reduce((acc, t) => acc + t.amount, 0);

  return (
    <div className="space-y-6">
      {/* ZONE D'IMPORTATION / DROPZONE */}
      <div
        onDragOver={(e) => e.preventDefault()}
        onDrop={handleDrop}
        onClick={() => fileInputRef.current?.click()}
        className="border-2 border-dashed border-obsidian-750 hover:border-gold-400/50 bg-obsidian-900/40 hover:bg-obsidian-850/60 rounded-2xl p-6 text-center cursor-pointer transition flex flex-col items-center justify-center gap-2 group"
      >
        <input
          type="file"
          ref={fileInputRef}
          onChange={(e) => e.target.files?.[0] && handleFileUpload(e.target.files[0])}
          accept=".csv,.pdf,image/png,image/jpeg,image/webp"
          className="hidden"
        />
        <div className="w-12 h-12 rounded-xl bg-obsidian-800 flex items-center justify-center text-slate-400 group-hover:text-gold-400 group-hover:bg-gold-400/10 transition">
          <UploadCloud className="w-6 h-6" />
        </div>
        <div>
          <span className="text-sm font-bold text-slate-200 block">
            {isUploading
              ? 'Analyse IA et extraction en cours...'
              : 'Glissez-déposez votre relevé bancaire ou capture d’écran'}
          </span>
          <span className="text-xs text-slate-400">
            Supporte PDF bancaires (Poppler/Vision), CSV et captures d'écran mobiles (PNG, JPG, Swile, etc.)
          </span>
        </div>
      </div>

      {/* BARRE DE CONTRÔLE & FILTRES */}
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3 bg-obsidian-900 p-4 rounded-2xl border border-obsidian-800">
        <div className="flex flex-1 items-center gap-2">
          <div className="relative flex-1">
            <Search className="w-4 h-4 absolute left-3 top-3 text-slate-500" />
            <input
              type="text"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              placeholder="Rechercher une transaction ou un commerce..."
              className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl pl-9 pr-3 py-2 text-xs text-white outline-none focus:border-gold-400"
            />
          </div>

          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-xs text-slate-300 outline-none focus:border-gold-400"
          >
            <option value="all">Toutes catégories</option>
            {CATEGORIES.map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </select>

          {multiAccount && (
            <select
              value={accountFilter}
              onChange={(e) => setAccountFilter(e.target.value)}
              className="bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-xs text-slate-300 outline-none focus:border-gold-400"
            >
              <option value="all">Tous comptes</option>
              {accounts.map((a) => (
                <option key={a.id} value={String(a.id)}>
                  {a.name}
                </option>
              ))}
            </select>
          )}

          <button
            onClick={() => setSortOrder(sortOrder === 'desc' ? 'asc' : 'desc')}
            title="Inverser le tri"
            className="p-2 rounded-xl bg-obsidian-950 border border-obsidian-750 text-slate-400 hover:text-white"
          >
            <ArrowUpDown className="w-4 h-4" />
          </button>
        </div>

        <div className="flex items-center gap-3">
          <span className="text-xs font-mono text-slate-400">
            {filteredTransactions.length} op. &bull;{' '}
            <strong className="text-slate-100">-{totalFiltered.toFixed(2)} €</strong>
          </span>

          <button
            onClick={() => setShowRulesModal(true)}
            className="px-3.5 py-2 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 text-gold-300 font-semibold text-xs flex items-center gap-1.5 transition"
          >
            <BookmarkCheck className="w-3.5 h-3.5 text-gold-400" />
            <span>Règles commerçants</span>
          </button>
        </div>
      </div>

      {/* TABLEAU DES TRANSACTIONS */}
      <div className="bg-obsidian-900 rounded-2xl border border-obsidian-800 overflow-hidden shadow-xl">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="bg-obsidian-950/80 text-slate-400 border-b border-obsidian-800 uppercase text-[10px] tracking-wider font-mono">
                <th className="py-3 px-4">Date</th>
                <th className="py-3 px-4">Commerçant</th>
                <th className="py-3 px-4">Catégorie</th>
                <th className="py-3 px-4">Libellé Brut</th>
                <th className="py-3 px-4 text-right">Montant</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-obsidian-800/60">
              {filteredTransactions.map((tx) => {
                const isEditing = editingId === tx.id;
                return (
                  <tr
                    key={tx.id}
                    className="hover:bg-obsidian-850/40 transition group"
                  >
                    <td className="py-3 px-4 font-mono text-slate-400 whitespace-nowrap">
                      {tx.date}
                    </td>

                    <td className="py-3 px-4">
                      {isEditing ? (
                        <div className="flex flex-col gap-1">
                          <input
                            type="text"
                            value={editMerchant}
                            onChange={(e) => setEditMerchant(e.target.value)}
                            className="bg-obsidian-950 border border-gold-400 rounded px-2 py-1 text-xs text-white"
                          />
                          {multiAccount && (
                            <select
                              value={editAccountId ?? ''}
                              onChange={(e) => setEditAccountId(Number(e.target.value))}
                              className="bg-obsidian-950 border border-obsidian-750 rounded px-2 py-1 text-[11px] text-slate-300"
                            >
                              {accounts.map((a) => (
                                <option key={a.id} value={a.id}>
                                  {a.name}
                                </option>
                              ))}
                            </select>
                          )}
                        </div>
                      ) : (
                        <>
                          <span className={`font-semibold ${tx.exclude_from_budget ? 'text-slate-400' : 'text-slate-200'}`}>
                            {tx.clean_merchant}
                          </span>
                          {budgetScopeBadge(tx) && (
                            <span
                              className="ml-2 inline-block px-1.5 py-0.5 rounded-md bg-gold-400/10 border border-gold-400/25 text-gold-300 text-[10px] font-semibold align-middle"
                              title="Portée budgétaire modifiée : le solde et l'historique ne changent pas"
                            >
                              {budgetScopeBadge(tx)}
                            </span>
                          )}
                          {multiAccount && (
                            <span className="block text-[10px] text-slate-500 font-mono">
                              {accountLabel(tx.account_id)}
                            </span>
                          )}
                        </>
                      )}
                    </td>

                    <td className="py-3 px-4">
                      {isEditing ? (
                        <select
                          value={editCategory}
                          onChange={(e) => setEditCategory(e.target.value as CategoryType)}
                          className="bg-obsidian-950 border border-gold-400 rounded px-2 py-1 text-xs text-white"
                        >
                          {CATEGORIES.map((c) => (
                            <option key={c} value={c}>
                              {c}
                            </option>
                          ))}
                        </select>
                      ) : (
                        <span className="inline-block px-2 py-0.5 rounded-full bg-obsidian-800 text-slate-300 font-mono text-[10px]">
                          {tx.category}
                        </span>
                      )}
                    </td>

                    <td className="py-3 px-4 text-slate-500 max-w-xs truncate" title={tx.raw_text}>
                      {tx.raw_text}
                    </td>

                    <td className="py-3 px-4 text-right font-mono font-bold text-slate-100 whitespace-nowrap">
                      {isEditing ? (
                        <input
                          type="number"
                          step="0.01"
                          value={editAmount}
                          onChange={(e) => setEditAmount(e.target.value)}
                          className="w-20 bg-obsidian-950 border border-gold-400 rounded px-2 py-1 text-xs text-right text-white"
                        />
                      ) : (
                        `-${tx.amount.toFixed(2)} €`
                      )}
                    </td>

                    <td className="py-3 px-4 text-right whitespace-nowrap">
                      {isEditing ? (
                        <div className="flex items-center justify-end gap-1">
                          <button
                            onClick={() => saveEdit(tx.id)}
                            className="p-1 rounded bg-emerald-950 text-emerald-400 hover:bg-emerald-900 transition"
                          >
                            <Check className="w-3.5 h-3.5" />
                          </button>
                          <button
                            onClick={cancelEdit}
                            className="p-1 rounded bg-obsidian-800 text-slate-400 hover:text-white transition"
                          >
                            <X className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ) : (
                        <div className="flex items-center justify-end gap-1 opacity-0 group-hover:opacity-100 focus-within:opacity-100 has-[[aria-expanded=true]]:opacity-100 transition">
                          <BudgetScopeMenu tx={tx} onSelect={(mode) => setBudgetScope(tx, mode)} />
                          <button
                            onClick={() => startEdit(tx)}
                            title="Modifier l'opération"
                            aria-label="Modifier l'opération"
                            className="p-1.5 rounded hover:bg-obsidian-800 text-slate-400 hover:text-gold-400 transition"
                          >
                            <Edit2 className="w-3.5 h-3.5" />
                          </button>
                          <button
                            onClick={() => handleDelete(tx.id)}
                            title="Supprimer l'opération"
                            aria-label="Supprimer l'opération"
                            className="p-1.5 rounded hover:bg-rose-950/40 text-slate-400 hover:text-rose-400 transition"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}

              {filteredTransactions.length === 0 && (
                <tr>
                  <td colSpan={6} className="py-10 text-center">
                    {transactions.length === 0 ? (
                      <>
                        <p className="text-slate-400">Aucune opération pour l'instant.</p>
                        <p className="text-[11px] text-slate-500 mt-1">
                          Importe un relevé ci-dessus ou ajoute une dépense avec le bouton « + » (Ctrl+N).
                        </p>
                        <button
                          onClick={openQuickAdd}
                          className="mt-3 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-gold-500 hover:bg-gold-400 text-obsidian-950 text-xs font-bold"
                        >
                          + Ajouter une dépense
                        </button>
                      </>
                    ) : (
                      <>
                        <p className="text-slate-400">Aucune opération ne correspond à ces filtres.</p>
                        <button
                          onClick={() => {
                            setSearchTerm('');
                            setCategoryFilter('all');
                            setAccountFilter('all');
                          }}
                          className="mt-2 text-xs font-semibold text-gold-400 hover:text-gold-300"
                        >
                          Réinitialiser les filtres
                        </button>
                      </>
                    )}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* MODALES */}
      {previewData && (
        <IngestionPreviewModal
          previewData={previewData}
          onClose={() => setPreviewData(null)}
          onSuccess={() => setPreviewData(null)}
        />
      )}

      {showRulesModal && <MerchantRulesModal onClose={() => setShowRulesModal(false)} />}
    </div>
  );
};

import React, { useMemo, useRef, useState } from 'react';
import { useBudget } from '../../context/BudgetContext';
import { openQuickAdd } from '../common/quickAdd';
import { api } from '../../services/api';
import { BudgetScopeMode, CATEGORIES, CategoryType, IngestionPreviewResponse, Transaction } from '../../types';
import { IngestionPreviewModal } from './IngestionPreviewModal';
import { MerchantRulesModal } from './MerchantRulesModal';
import { SplitTransactionModal } from './SplitTransactionModal';
import { BudgetScopeMenu } from './BudgetScopeMenu';
import { budgetScopeBadge } from './budgetScope';
import {
  UploadCloud,
  Search,
  Trash2,
  Edit2,
  Check,
  X,
  BookmarkCheck,
  ArrowUpDown,
  Download,
  Tag,
  Split,
  ChevronLeft,
  ChevronRight,
  ClipboardPaste,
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
  const [splittingTx, setSplittingTx] = useState<Transaction | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [showTextPaste, setShowTextPaste] = useState(false);
  const [pastedText, setPastedText] = useState('');

  // Filtres, Recherche & Pagination
  const [scopeFilter, setScopeFilter] = useState<'budget' | 'excluded' | 'all'>('budget');
  const [searchTerm, setSearchTerm] = useState('');
  const [categoryFilter, setCategoryFilter] = useState<string>('all');
  const [accountFilter, setAccountFilter] = useState<string>('all');
  const [tagFilter, setTagFilter] = useState<string>('all');
  const [sortOrder, setSortOrder] = useState<'desc' | 'asc'>('desc');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);

  // Sélection multiple (actions par lot)
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [bulkBusy, setBulkBusy] = useState(false);
  const [bulkTagInput, setBulkTagInput] = useState('');

  // Édition en ligne
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editMerchant, setEditMerchant] = useState('');
  const [editAmount, setEditAmount] = useState('');
  const [editCategory, setEditCategory] = useState<CategoryType>('Other');
  const [editAccountId, setEditAccountId] = useState<number | null>(null);

  const availableTags = useMemo(() => {
    const set = new Set<string>();
    transactions.forEach((tx) => (tx.tags ?? []).forEach((t) => set.add(t)));
    return Array.from(set).sort();
  }, [transactions]);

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
      void handleFileUpload(e.dataTransfer.files[0]);
    }
  };

  const handleAnalyzePastedText = async () => {
    const content = pastedText.trim();
    if (!content) {
      showNotification('Collez d’abord les lignes d’opérations copiées depuis votre banque.', 'info');
      return;
    }
    try {
      setIsUploading(true);
      const res = await api.previewIngestText(content);
      setPreviewData(res);
      setPastedText('');
      setShowTextPaste(false);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Aucune dépense détectée dans ce texte', 'error');
    } finally {
      setIsUploading(false);
    }
  };

  const handleExportCsv = async () => {
    try {
      const blob = await api.exportTransactionsCsv();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `aura-money-transactions-${new Date().toISOString().slice(0, 10)}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      showNotification('Export CSV téléchargé.', 'success');
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur export CSV', 'error');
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
    if (isNaN(parsedAmount) || parsedAmount === 0) {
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

  const scopeCounts = useMemo(() => {
    const excluded = transactions.filter((t) => t.exclude_from_budget).length;
    return {
      budget: transactions.length - excluded,
      excluded,
      all: transactions.length,
    };
  }, [transactions]);

  // Filtrage
  const filteredTransactions = useMemo(() => {
    return transactions
      .filter((tx) => {
        const matchScope =
          scopeFilter === 'all'
            ? true
            : scopeFilter === 'excluded'
              ? tx.exclude_from_budget
              : !tx.exclude_from_budget;
        const matchSearch =
          tx.clean_merchant.toLowerCase().includes(searchTerm.toLowerCase()) ||
          tx.raw_text.toLowerCase().includes(searchTerm.toLowerCase());
        const matchCat = categoryFilter === 'all' || tx.category === categoryFilter;
        const matchAccount =
          accountFilter === 'all' || String(tx.account_id ?? primaryId) === accountFilter;
        const matchTag = tagFilter === 'all' || (tx.tags ?? []).includes(tagFilter);
        return matchScope && matchSearch && matchCat && matchAccount && matchTag;
      })
      .sort((a, b) => {
        if (sortOrder === 'desc') {
          return new Date(b.date).getTime() - new Date(a.date).getTime();
        }
        return new Date(a.date).getTime() - new Date(b.date).getTime();
      });
  }, [transactions, scopeFilter, searchTerm, categoryFilter, accountFilter, tagFilter, primaryId, sortOrder]);

  const totalPages = Math.max(1, Math.ceil(filteredTransactions.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const paginatedTransactions = filteredTransactions.slice(
    (safePage - 1) * pageSize,
    safePage * pageSize
  );

  const totalFiltered = filteredTransactions.reduce((acc, t) => acc + t.amount, 0);

  const allPageSelected =
    paginatedTransactions.length > 0 &&
    paginatedTransactions.every((tx) => selectedIds.includes(tx.id));

  const toggleSelectAllPage = () => {
    const pageIds = paginatedTransactions.map((tx) => tx.id);
    if (allPageSelected) {
      setSelectedIds((prev) => prev.filter((id) => !pageIds.includes(id)));
    } else {
      setSelectedIds((prev) => Array.from(new Set([...prev, ...pageIds])));
    }
  };

  const toggleSelectOne = (id: number) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const runBulkAction = async (
    action: 'delete' | 'set_category' | 'set_budget_scope' | 'add_tag',
    extra?: { category?: CategoryType; budget_scope?: BudgetScopeMode; tag?: string }
  ) => {
    if (selectedIds.length === 0 || bulkBusy) return;
    try {
      setBulkBusy(true);
      const res = await api.bulkUpdateTransactions({
        transaction_ids: selectedIds,
        action,
        ...extra,
      });
      setSelectedIds([]);
      if (action === 'add_tag') setBulkTagInput('');
      showNotification(`Action groupée appliquée sur ${res.affected_count} opération(s).`, 'success');
      await refreshAll();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Action groupée impossible', 'error');
    } finally {
      setBulkBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* ZONE D'IMPORTATION / DROPZONE */}
      <div className="space-y-3">
        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={handleDrop}
          onClick={() => fileInputRef.current?.click()}
          className="border-2 border-dashed border-obsidian-750 hover:border-gold-400/50 bg-obsidian-900/40 hover:bg-obsidian-850/60 rounded-2xl p-6 text-center cursor-pointer transition flex flex-col items-center justify-center gap-2 group"
        >
          <input
            type="file"
            ref={fileInputRef}
            onChange={(e) => e.target.files?.[0] && void handleFileUpload(e.target.files[0])}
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
              Supporte PDF bancaires (Nickel, banques FR), CSV et captures d'écran mobiles (PNG, JPG, Swile, etc.)
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 px-1">
          <button
            type="button"
            onClick={() => setShowTextPaste((v) => !v)}
            className="px-3.5 py-2 rounded-xl bg-obsidian-900 hover:bg-obsidian-850 border border-obsidian-800 text-xs font-semibold text-gold-300 flex items-center gap-2 transition"
          >
            <ClipboardPaste className="w-4 h-4 text-gold-400" />
            <span>{showTextPaste ? 'Fermer le collage rapide' : 'Coller depuis ma banque (Nickel, espace web…)'}</span>
          </button>
          <span className="text-[11px] text-slate-500">
            Sélectionnez vos lignes sur l'espace web de votre banque (Ctrl+A / Ctrl+C) puis collez ici sans capture d'écran.
          </span>
        </div>

        {showTextPaste && (
          <div className="bg-obsidian-900 border border-obsidian-800 rounded-2xl p-4 space-y-3">
            <textarea
              value={pastedText}
              onChange={(e) => setPastedText(e.target.value)}
              rows={5}
              placeholder={"Exemple :\nAujourd'hui\nCB CARREFOUR MARKET -23,40 €\nHier\nBOULANGERIE PAUL -4,20 €"}
              className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl p-3 text-xs text-white font-mono outline-none focus:border-gold-400"
            />
            <div className="flex items-center justify-between gap-3">
              <span className="text-[11px] text-slate-400">
                Les totaux mensuels, soldes et entrées positives (+…) sont automatiquement filtrés avant validation.
              </span>
              <button
                type="button"
                disabled={isUploading || !pastedText.trim()}
                onClick={() => void handleAnalyzePastedText()}
                className="px-4 py-2 rounded-xl bg-gradient-to-r from-gold-500 to-gold-400 text-obsidian-950 font-bold text-xs disabled:opacity-50 shrink-0"
              >
                {isUploading ? 'Analyse...' : 'Analyser le texte'}
              </button>
            </div>
          </div>
        )}
      </div>

      {/* BARRE DE CONTRÔLE & FILTRES */}
      <div className="space-y-3 bg-obsidian-900 p-4 rounded-2xl border border-obsidian-800">
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-xl bg-obsidian-950 border border-obsidian-800 p-1 text-xs">
            {(
              [
                { id: 'budget', label: `Dans le budget (${scopeCounts.budget})` },
                { id: 'excluded', label: `Hors budget (${scopeCounts.excluded})` },
                { id: 'all', label: `Toutes (${scopeCounts.all})` },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => {
                  setScopeFilter(opt.id);
                  setPage(1);
                }}
                className={`min-h-[34px] px-3 rounded-lg font-semibold transition ${
                  scopeFilter === opt.id
                    ? opt.id === 'excluded'
                      ? 'bg-amber-500/20 text-amber-400'
                      : 'bg-emerald-500/15 text-emerald-400'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>
        <div className="flex flex-col lg:flex-row items-stretch lg:items-center justify-between gap-3">
        <div className="flex flex-1 flex-wrap items-center gap-2">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="w-4 h-4 absolute left-3 top-3 text-slate-500" />
            <input
              type="text"
              value={searchTerm}
              onChange={(e) => {
                setSearchTerm(e.target.value);
                setPage(1);
              }}
              placeholder="Rechercher un commerce, un libellé ou un #tag..."
              className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl pl-9 pr-3 py-2 text-xs text-white outline-none focus:border-gold-400"
            />
          </div>

          <select
            value={categoryFilter}
            onChange={(e) => {
              setCategoryFilter(e.target.value);
              setPage(1);
            }}
            className="bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-xs text-slate-300 outline-none focus:border-gold-400"
          >
            <option value="all">Toutes catégories</option>
            {CATEGORIES.map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </select>

          {availableTags.length > 0 && (
            <select
              value={tagFilter}
              onChange={(e) => {
                setTagFilter(e.target.value);
                setPage(1);
              }}
              className="bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-xs text-gold-300 outline-none focus:border-gold-400"
            >
              <option value="all">Tous les #tags</option>
              {availableTags.map((tag) => (
                <option key={tag} value={tag}>
                  #{tag}
                </option>
              ))}
            </select>
          )}

          {multiAccount && (
            <select
              value={accountFilter}
              onChange={(e) => {
                setAccountFilter(e.target.value);
                setPage(1);
              }}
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

        <div className="flex flex-wrap items-center gap-2.5">
          <span className="text-xs font-mono text-slate-400">
            {filteredTransactions.length} op. &bull;{' '}
            <strong className={totalFiltered < 0 ? 'text-emerald-400' : 'text-slate-100'}>
              {totalFiltered < 0 ? `+${Math.abs(totalFiltered).toFixed(2)}` : `-${totalFiltered.toFixed(2)}`} €
            </strong>
          </span>

          <button
            onClick={() => void handleExportCsv()}
            className="px-3 py-2 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 text-slate-200 font-semibold text-xs flex items-center gap-1.5 transition"
            title="Exporter en CSV"
          >
            <Download className="w-3.5 h-3.5 text-emerald-400" />
            <span>CSV</span>
          </button>

          <button
            onClick={() => setShowRulesModal(true)}
            className="px-3.5 py-2 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 text-gold-300 font-semibold text-xs flex items-center gap-1.5 transition"
          >
            <BookmarkCheck className="w-3.5 h-3.5 text-gold-400" />
            <span>Règles</span>
          </button>
        </div>
        </div>
      </div>

      {/* BARRE D'ACTIONS PAR LOT */}
      {selectedIds.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3 bg-gold-500/10 border border-gold-400/30 rounded-2xl px-4 py-3 text-xs">
          <div className="flex items-center gap-2 font-semibold text-gold-200">
            <span>{selectedIds.length} opération(s) sélectionnée(s)</span>
            <button
              type="button"
              onClick={() => setSelectedIds([])}
              className="text-[11px] text-slate-400 hover:text-white underline"
            >
              Annuler
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              disabled={bulkBusy}
              defaultValue=""
              onChange={(e) => {
                if (e.target.value) {
                  void runBulkAction('set_category', { category: e.target.value as CategoryType });
                  e.target.value = '';
                }
              }}
              className="bg-obsidian-950 border border-obsidian-750 rounded-lg px-2.5 py-1.5 text-xs text-slate-200"
            >
              <option value="">Catégoriser…</option>
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>

            <select
              disabled={bulkBusy}
              defaultValue=""
              onChange={(e) => {
                if (e.target.value) {
                  void runBulkAction('set_budget_scope', { budget_scope: e.target.value as BudgetScopeMode });
                  e.target.value = '';
                }
              }}
              className="bg-obsidian-950 border border-obsidian-750 rounded-lg px-2.5 py-1.5 text-xs text-slate-200"
            >
              <option value="">Portée budget…</option>
              <option value="normal">Cycle normal</option>
              <option value="excluded">Hors budget</option>
              <option value="previous_cycle">Cycle précédent</option>
              <option value="next_cycle">Cycle suivant</option>
            </select>

            <div className="flex items-center gap-1">
              <input
                type="text"
                value={bulkTagInput}
                onChange={(e) => setBulkTagInput(e.target.value)}
                placeholder="#tag"
                className="w-24 bg-obsidian-950 border border-obsidian-750 rounded-lg px-2 py-1.5 text-xs text-slate-100 outline-none focus:border-gold-400"
              />
              <button
                type="button"
                disabled={bulkBusy || bulkTagInput.trim().replace(/^#/, '').length < 2}
                onClick={() => void runBulkAction('add_tag', { tag: bulkTagInput })}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 text-gold-300 font-semibold disabled:opacity-40"
              >
                <Tag className="w-3 h-3" />
                Taguer
              </button>
            </div>

            <button
              type="button"
              disabled={bulkBusy}
              onClick={() => void runBulkAction('delete')}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 border border-rose-500/40 text-rose-300 font-semibold disabled:opacity-40"
            >
              <Trash2 className="w-3.5 h-3.5" />
              Supprimer
            </button>
          </div>
        </div>
      )}

      {/* TABLEAU DES TRANSACTIONS */}
      <div className="bg-obsidian-900 rounded-2xl border border-obsidian-800 overflow-hidden shadow-xl">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="bg-obsidian-950/80 text-slate-400 border-b border-obsidian-800 uppercase text-[10px] tracking-wider font-mono">
                <th className="py-3 px-3 w-8">
                  <input
                    type="checkbox"
                    checked={allPageSelected}
                    onChange={toggleSelectAllPage}
                    aria-label="Tout sélectionner sur cette page"
                    className="rounded border-obsidian-700 bg-obsidian-950 accent-gold-500"
                  />
                </th>
                <th className="py-3 px-4">Date</th>
                <th className="py-3 px-4">Commerçant</th>
                <th className="py-3 px-4">Catégorie</th>
                <th className="py-3 px-4">Libellé Brut</th>
                <th className="py-3 px-4 text-right">Montant</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-obsidian-800/60">
              {paginatedTransactions.map((tx) => {
                const isEditing = editingId === tx.id;
                const isRefund = tx.amount < 0;
                const tags = tx.tags ?? [];
                return (
                  <tr
                    key={tx.id}
                    className={`hover:bg-obsidian-850/40 transition group ${
                      selectedIds.includes(tx.id) ? 'bg-gold-500/5' : ''
                    }`}
                  >
                    <td className="py-3 px-3">
                      <input
                        type="checkbox"
                        checked={selectedIds.includes(tx.id)}
                        onChange={() => toggleSelectOne(tx.id)}
                        aria-label={`Sélectionner ${tx.clean_merchant}`}
                        className="rounded border-obsidian-700 bg-obsidian-950 accent-gold-500"
                      />
                    </td>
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
                          {isRefund && (
                            <span className="ml-2 inline-block px-1.5 py-0.5 rounded-md bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-[10px] font-semibold align-middle">
                              Remboursement
                            </span>
                          )}
                          {budgetScopeBadge(tx) && (
                            <span
                              className="ml-2 inline-block px-1.5 py-0.5 rounded-md bg-gold-400/10 border border-gold-400/25 text-gold-300 text-[10px] font-semibold align-middle"
                              title="Portée budgétaire modifiée : le solde et l'historique ne changent pas"
                            >
                              {budgetScopeBadge(tx)}
                            </span>
                          )}
                          {tags.length > 0 && (
                            <div className="mt-1 flex flex-wrap gap-1">
                              {tags.map((t) => (
                                <button
                                  key={t}
                                  type="button"
                                  onClick={() => {
                                    setTagFilter(t);
                                    setPage(1);
                                  }}
                                  className="text-[10px] px-1.5 py-0.5 rounded bg-obsidian-800 text-gold-300 hover:bg-obsidian-750"
                                >
                                  #{t}
                                </button>
                              ))}
                            </div>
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

                    <td
                      className={`py-3 px-4 text-right font-mono font-bold whitespace-nowrap ${
                        isRefund ? 'text-emerald-400' : 'text-slate-100'
                      }`}
                    >
                      {isEditing ? (
                        <input
                          type="number"
                          step="0.01"
                          value={editAmount}
                          onChange={(e) => setEditAmount(e.target.value)}
                          className="w-20 bg-obsidian-950 border border-gold-400 rounded px-2 py-1 text-xs text-right text-white"
                        />
                      ) : isRefund ? (
                        `+${Math.abs(tx.amount).toFixed(2)} €`
                      ) : (
                        `-${tx.amount.toFixed(2)} €`
                      )}
                    </td>

                    <td className="py-3 px-4 text-right whitespace-nowrap">
                      {isEditing ? (
                        <div className="flex items-center justify-end gap-1">
                          <button
                            onClick={() => void saveEdit(tx.id)}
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
                          {tx.amount > 0 && !(tx.tags ?? []).includes('avance') && (
                            <button
                              onClick={() => setSplittingTx(tx)}
                              title="Partager la dépense / Avance de frais"
                              aria-label="Partager la dépense"
                              className="p-1.5 rounded hover:bg-obsidian-800 text-slate-400 hover:text-gold-400 transition"
                            >
                              <Split className="w-3.5 h-3.5" />
                            </button>
                          )}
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
                  <td colSpan={7} className="py-10 text-center">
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
                            setTagFilter('all');
                            setPage(1);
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

        {/* PAGINATION */}
        {filteredTransactions.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 border-t border-obsidian-800 bg-obsidian-950/50 text-xs text-slate-400">
            <div className="flex items-center gap-2">
              <span>Afficher</span>
              <select
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value));
                  setPage(1);
                }}
                className="bg-obsidian-900 border border-obsidian-750 rounded-lg px-2 py-1 text-xs text-slate-200"
              >
                <option value={25}>25</option>
                <option value={50}>50</option>
                <option value={100}>100</option>
              </select>
              <span>par page</span>
            </div>
            <div className="flex items-center gap-2">
              <span>
                Page <strong className="text-slate-200">{safePage}</strong> / {totalPages}
              </span>
              <button
                type="button"
                disabled={safePage <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="p-1.5 rounded-lg bg-obsidian-900 border border-obsidian-750 text-slate-300 hover:text-white disabled:opacity-40"
                aria-label="Page précédente"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <button
                type="button"
                disabled={safePage >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="p-1.5 rounded-lg bg-obsidian-900 border border-obsidian-750 text-slate-300 hover:text-white disabled:opacity-40"
                aria-label="Page suivante"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>
          </div>
        )}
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
      {splittingTx && <SplitTransactionModal tx={splittingTx} onClose={() => setSplittingTx(null)} />}
    </div>
  );
};

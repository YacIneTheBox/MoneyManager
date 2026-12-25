import React, { useMemo, useState } from 'react';
import {
  ArrowRightLeft,
  ArrowUpDown,
  BarChart3,
  Calculator,
  Calendar,
  Check,
  Edit3,
  Eye,
  EyeOff,
  FileText,
  Heart,
  Home,
  Landmark,
  Lock,
  Monitor,
  Moon,
  PiggyBank,
  Plus,
  RefreshCw,
  Search,
  ShoppingBag,
  Smartphone,
  Sparkles,
  Sun,
  Tag,
  Train,
  Tv,
  Utensils,
  X,
} from 'lucide-react';

type TabKey = 'accueil' | 'comptes' | 'virements' | 'analyses';
type ViewportMode = 'mobile' | 'desktop';
type DrawerKind = 'add' | 'sim' | 'aura' | null;
type AccountKind = 'checking' | 'livret_a' | 'investment' | 'cash';
type CategoryKey =
  | 'Groceries'
  | 'Dining'
  | 'Transport'
  | 'Subscriptions'
  | 'Entertainment'
  | 'Health'
  | 'Utilities'
  | 'Shopping'
  | 'Other';

interface ProtoAccount {
  id: number;
  name: string;
  type: AccountKind;
  institution: string;
  balance: number;
  includeInBudget: boolean;
  isPrimary: boolean;
  synced: boolean;
}

interface ProtoTx {
  id: number;
  date: string;
  dateLabel: string;
  merchant: string;
  category: CategoryKey;
  amount: number; // > 0 dépense, < 0 remboursement
  accountId: number;
  recurring: boolean;
  exclude: boolean;
  tags: string[];
}

interface ProtoBill {
  id: number;
  name: string;
  amount: number;
  active: boolean;
}

interface ProtoGoal {
  id: number;
  name: string;
  target: number;
  current: number;
}

interface ProtoEnvelope {
  category: CategoryKey;
  label: string;
  limit: number;
  color: string;
}

interface ProtoTransfer {
  id: number;
  date: string;
  fromId: number;
  toId: number;
  amount: number;
  label: string;
}

interface ProtoAdvance {
  id: number;
  merchant: string;
  person: string;
  amount: number;
  settled: boolean;
}

interface ProtoEvent {
  id: number;
  title: string;
  date: string;
  estimatedCost: number;
}

const ACCOUNT_TYPE_FR: Record<AccountKind, string> = {
  checking: 'Compte courant',
  livret_a: 'Livret A',
  investment: 'Investissement',
  cash: 'Espèces',
};

const CATEGORY_META: Record<
  CategoryKey,
  { label: string; Icon: React.ComponentType<{ className?: string }> }
> = {
  Groceries: { label: 'Courses', Icon: ShoppingBag },
  Dining: { label: 'Restos & Cafés', Icon: Utensils },
  Transport: { label: 'Transports', Icon: Train },
  Subscriptions: { label: 'Abonnements', Icon: Tv },
  Entertainment: { label: 'Loisirs', Icon: ShoppingBag },
  Health: { label: 'Santé', Icon: Heart },
  Utilities: { label: 'Factures', Icon: FileText },
  Shopping: { label: 'Shopping', Icon: ShoppingBag },
  Other: { label: 'Autres', Icon: Tag },
};

const INITIAL_ACCOUNTS: ProtoAccount[] = [
  { id: 1, name: 'Compte Courant', type: 'checking', institution: 'Banque en ligne', balance: 2845.6, includeInBudget: true, isPrimary: true, synced: true },
  { id: 2, name: 'Livret A', type: 'livret_a', institution: 'Caisse locale', balance: 8420.0, includeInBudget: false, isPrimary: false, synced: true },
  { id: 3, name: 'Plan Épargne Actions', type: 'investment', institution: 'Courtier', balance: 4350.0, includeInBudget: false, isPrimary: false, synced: false },
  { id: 4, name: 'Porte-monnaie Espèces', type: 'cash', institution: 'Local', balance: 115.0, includeInBudget: true, isPrimary: false, synced: false },
];

const INITIAL_TXS: ProtoTx[] = [
  { id: 101, date: '2026-12-04', dateLabel: "Aujourd'hui", merchant: 'Boulangerie du Marché', category: 'Dining', amount: 8.4, accountId: 1, recurring: false, exclude: false, tags: [] },
  { id: 102, date: '2026-12-04', dateLabel: "Aujourd'hui", merchant: 'Transports Urbains', category: 'Transport', amount: 4.1, accountId: 1, recurring: false, exclude: false, tags: [] },
  { id: 103, date: '2026-12-03', dateLabel: 'Hier', merchant: 'Supérette Bio', category: 'Groceries', amount: 46.8, accountId: 1, recurring: false, exclude: false, tags: [] },
  { id: 104, date: '2026-12-03', dateLabel: 'Hier', merchant: 'Remboursement Mutuelle', category: 'Health', amount: -28.5, accountId: 1, recurring: false, exclude: false, tags: [] },
  { id: 105, date: '2026-12-03', dateLabel: 'Hier', merchant: 'Brasserie du Centre', category: 'Dining', amount: 34.0, accountId: 1, recurring: false, exclude: true, tags: ['#avance'] },
  { id: 106, date: '2026-12-02', dateLabel: '2 déc.', merchant: 'Streaming Musical', category: 'Subscriptions', amount: 11.99, accountId: 1, recurring: true, exclude: false, tags: [] },
  { id: 107, date: '2026-12-02', dateLabel: '2 déc.', merchant: 'Librairie du Coin', category: 'Entertainment', amount: 22.5, accountId: 4, recurring: false, exclude: false, tags: ['#loisir'] },
  { id: 108, date: '2026-11-30', dateLabel: '30 nov.', merchant: 'Marché Central', category: 'Groceries', amount: 64.2, accountId: 1, recurring: false, exclude: false, tags: [] },
];

const INITIAL_BILLS: ProtoBill[] = [
  { id: 1, name: 'Loyer appartement', amount: 860, active: true },
  { id: 2, name: 'Électricité & Gaz', amount: 82, active: true },
  { id: 3, name: 'Fibre & Mobile', amount: 42, active: true },
];

const INITIAL_GOALS: ProtoGoal[] = [
  { id: 1, name: 'Fonds de sécurité', target: 6000, current: 4450 },
  { id: 2, name: 'Voyage printemps', target: 2200, current: 1380 },
];

const INITIAL_ENVELOPES: ProtoEnvelope[] = [
  { category: 'Groceries', label: 'Courses', limit: 340, color: '#10B981' },
  { category: 'Dining', label: 'Restos & Cafés', limit: 150, color: '#059669' },
  { category: 'Transport', label: 'Transports', limit: 95, color: '#3B82F6' },
  { category: 'Subscriptions', label: 'Abonnements', limit: 65, color: '#8B5CF6' },
  { category: 'Entertainment', label: 'Loisirs', limit: 110, color: '#F59E0B' },
];

const INITIAL_TRANSFERS: ProtoTransfer[] = [
  { id: 1, date: '2 déc.', fromId: 1, toId: 2, amount: 250, label: 'Épargne début de cycle' },
  { id: 2, date: '28 nov.', fromId: 1, toId: 4, amount: 60, label: 'Retrait marché' },
];

const CALENDAR_EVENTS: ProtoEvent[] = [
  { id: 1, title: 'Dîner anniversaire', date: '14 déc.', estimatedCost: 60 },
  { id: 2, title: 'Cadeaux fêtes', date: '21 déc.', estimatedCost: 110 },
];

export default function AuraMoneyFintechPrototype() {
  const [viewport, setViewport] = useState<ViewportMode>('mobile');
  const [dark, setDark] = useState(false);
  const [activeTab, setActiveTab] = useState<TabKey>('accueil');
  const [privacy, setPrivacy] = useState(false);
  const [locked, setLocked] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const [drawer, setDrawer] = useState<DrawerKind>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [accounts, setAccounts] = useState<ProtoAccount[]>(INITIAL_ACCOUNTS);
  const [selectedAccountId, setSelectedAccountId] = useState(1);
  const [transactions, setTransactions] = useState<ProtoTx[]>(INITIAL_TXS);
  const [fixedBills, setFixedBills] = useState<ProtoBill[]>(INITIAL_BILLS);
  const [savingsGoals, setSavingsGoals] = useState<ProtoGoal[]>(INITIAL_GOALS);
  const [envelopes, setEnvelopes] = useState<ProtoEnvelope[]>(INITIAL_ENVELOPES);
  const [transfers, setTransfers] = useState<ProtoTransfer[]>(INITIAL_TRANSFERS);
  const [advances, setAdvances] = useState<ProtoAdvance[]>([
    { id: 501, merchant: 'Brasserie du Centre', person: 'Léa (dîner)', amount: 34.0, settled: false },
  ]);

  const [savingsTargetPct, setSavingsTargetPct] = useState(18);
  const [roundUpEnabled, setRoundUpEnabled] = useState(true);
  const [selectedCycle, setSelectedCycle] = useState<'current' | 'previous'>('current');
  const [chartMode, setChartMode] = useState<'donut' | 'line'>('donut');
  const [editingCat, setEditingCat] = useState<CategoryKey | null>(null);
  const [editLimitDraft, setEditLimitDraft] = useState('340');

  // Formulaire ajout rapide
  const [qaKind, setQaKind] = useState<'expense' | 'refund'>('expense');
  const [qaCat, setQaCat] = useState<CategoryKey>('Groceries');
  const [qaMerchant, setQaMerchant] = useState('');
  const [qaAmount, setQaAmount] = useState('18.50');

  // Simulateur & Aura IA
  const [simLabel, setSimLabel] = useState('Baskets sport');
  const [simAmount, setSimAmount] = useState('85');
  const [auraPrompt, setAuraPrompt] = useState('Puis-je acheter des écouteurs à 90 € ?');

  // Virement interne
  const [transferFromId, setTransferFromId] = useState(1);
  const [transferToId, setTransferToId] = useState(2);
  const [transferAmount, setTransferAmount] = useState('150');
  const [transferLabel, setTransferLabel] = useState('Épargne mensuelle Livret A');
  const [transferSuccess, setTransferSuccess] = useState<string | null>(null);

  const notify = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast((cur) => (cur === msg ? null : cur)), 2500);
  };

  const monthlyIncome = 2850;
  const remainingDays = 20;

  const metrics = useMemo(() => {
    const budgetBalance = accounts.filter((a) => a.includeInBudget).reduce((s, a) => s + a.balance, 0);
    const savingsBalance = accounts.filter((a) => !a.includeInBudget).reduce((s, a) => s + a.balance, 0);
    const fixedTotal = fixedBills.filter((b) => b.active).reduce((s, b) => s + b.amount, 0);
    const monthlySavings = Math.round(monthlyIncome * (savingsTargetPct / 100) * 100) / 100;
    const eventReserves = CALENDAR_EVENTS.reduce((s, e) => s + e.estimatedCost, 0);
    const spentCycle = transactions.filter((t) => !t.exclude).reduce((s, t) => s + t.amount, 0);
    const remainingPool = Math.max(0, monthlyIncome - fixedTotal - monthlySavings - eventReserves - spentCycle);
    const dailyLimit = Math.round((remainingPool / remainingDays) * 100) / 100;
    const spentToday = transactions
      .filter((t) => t.date === '2026-12-04' && !t.exclude)
      .reduce((s, t) => s + t.amount, 0);
    const leftToday = Math.max(0, dailyLimit - spentToday);
    const roundUpTotal = roundUpEnabled ? 18.4 : 0;

    return {
      budgetBalance,
      savingsBalance,
      netWorth: budgetBalance + savingsBalance,
      fixedTotal,
      monthlySavings,
      remainingPool,
      dailyLimit,
      spentToday,
      leftToday,
      roundUpTotal,
    };
  }, [accounts, fixedBills, savingsTargetPct, transactions, roundUpEnabled]);

  const fmtPlain = (n: number) =>
    privacy ? '•••• €' : `${n.toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €`;

  const fmtSignedTx = (n: number) => {
    if (privacy) return '•••• €';
    const abs = Math.abs(n).toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    return n < 0 ? `+${abs} €` : `-${abs} €`;
  };

  // Design System exact (#F8FAFC / #FFFFFF en clair, #09090B / #18181B en sombre)
  const t = dark
    ? {
        app: 'bg-[#09090B] text-[#FAFAFA] border-[#27272A]',
        card: 'bg-[#18181B] border-[#27272A]',
        soft: 'bg-[#27272A] border-[#3F3F46]',
        muted: 'text-[#A1A1AA]',
        border: 'border-[#27272A]',
        navActive: 'bg-emerald-500/15 text-emerald-400',
      }
    : {
        app: 'bg-[#F8FAFC] text-[#0F172A] border-[#E2E8F0]',
        card: 'bg-[#FFFFFF] border-[#E2E8F0]',
        soft: 'bg-[#F1F5F9] border-[#E2E8F0]',
        muted: 'text-[#64748B]',
        border: 'border-[#E2E8F0]',
        navActive: 'bg-emerald-50 text-emerald-700',
      };

  const filteredTransactions = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return transactions.filter((tx) => {
      if (!q) return true;
      const catLabel = (CATEGORY_META[tx.category]?.label ?? tx.category).toLowerCase();
      return tx.merchant.toLowerCase().includes(q) || catLabel.includes(q) || tx.tags.some((tg) => tg.includes(q));
    });
  }, [transactions, searchQuery]);

  const groupedTransactions = useMemo(() => {
    const groups: { label: string; items: ProtoTx[] }[] = [];
    for (const tx of filteredTransactions) {
      let g = groups.find((x) => x.label === tx.dateLabel);
      if (!g) {
        g = { label: tx.dateLabel, items: [] };
        groups.push(g);
      }
      g.items.push(tx);
    }
    return groups;
  }, [filteredTransactions]);

  const handleQuickAdd = (e: React.FormEvent) => {
    e.preventDefault();
    const amt = parseFloat(qaAmount.replace(',', '.')) || 0;
    if (!qaMerchant.trim() || amt <= 0) return;
    const signed = qaKind === 'refund' ? -amt : amt;
    setTransactions((prev) => [
      {
        id: Date.now(),
        date: '2026-12-04',
        dateLabel: "Aujourd'hui",
        merchant: qaMerchant.trim(),
        category: qaCat,
        amount: signed,
        accountId: 1,
        recurring: false,
        exclude: false,
        tags: [],
      },
      ...prev,
    ]);
    setAccounts((prev) =>
      prev.map((a) => (a.id === 1 ? { ...a, balance: Math.round((a.balance - signed) * 100) / 100 } : a)),
    );
    setQaMerchant('');
    setDrawer(null);
    notify('Opération enregistrée');
  };

  const handleExecuteTransfer = () => {
    const fromAcc = accounts.find((a) => a.id === transferFromId);
    const toAcc = accounts.find((a) => a.id === transferToId);
    const amt = parseFloat(transferAmount.replace(',', '.')) || 0;
    if (!fromAcc || !toAcc || fromAcc.id === toAcc.id || amt <= 0 || amt > fromAcc.balance) return;
    setAccounts((prev) =>
      prev.map((a) => {
        if (a.id === fromAcc.id) return { ...a, balance: Math.round((a.balance - amt) * 100) / 100 };
        if (a.id === toAcc.id) return { ...a, balance: Math.round((a.balance + amt) * 100) / 100 };
        return a;
      }),
    );
    setTransfers((prev) => [
      { id: Date.now(), date: "Aujourd'hui", fromId: fromAcc.id, toId: toAcc.id, amount: amt, label: transferLabel.trim() },
      ...prev,
    ]);
    setTransferSuccess(`${amt.toLocaleString('fr-FR', { minimumFractionDigits: 2 })} € déplacés de ${fromAcc.name} vers ${toAcc.name}`);
  };

  const handleUndoTransfer = (tr: ProtoTransfer) => {
    setAccounts((prev) =>
      prev.map((a) => {
        if (a.id === tr.fromId) return { ...a, balance: Math.round((a.balance + tr.amount) * 100) / 100 };
        if (a.id === tr.toId) return { ...a, balance: Math.round((a.balance - tr.amount) * 100) / 100 };
        return a;
      }),
    );
    setTransfers((prev) => prev.filter((x) => x.id !== tr.id));
    notify('Virement annulé et soldes rétablis');
  };

  const handleSettleAdvance = (adv: ProtoAdvance) => {
    setAdvances((prev) => prev.map((x) => (x.id === adv.id ? { ...x, settled: true } : x)));
    setAccounts((prev) =>
      prev.map((a) => (a.id === 1 ? { ...a, balance: Math.round((a.balance + adv.amount) * 100) / 100 } : a)),
    );
    setTransactions((prev) => [
      {
        id: Date.now(),
        date: '2026-12-04',
        dateLabel: "Aujourd'hui",
        merchant: `Remboursement ${adv.person}`,
        category: 'Dining',
        amount: -adv.amount,
        accountId: 1,
        recurring: false,
        exclude: false,
        tags: ['#avance'],
      },
      ...prev,
    ]);
    notify(`+${adv.amount.toFixed(2)} € recrédités sur Compte Courant`);
  };

  const selectedAccount = accounts.find((a) => a.id === selectedAccountId) ?? accounts[0];
  const pctToday = metrics.dailyLimit > 0 ? Math.min(100, Math.round((metrics.spentToday / metrics.dailyLimit) * 100)) : 0;

  const simAmtVal = Math.max(0, parseFloat(simAmount.replace(',', '.')) || 0);
  const simPool = metrics.remainingPool - simAmtVal;
  const simNewDaily = Math.max(0, simPool / remainingDays);
  const simDrop = Math.max(0, metrics.dailyLimit - simNewDaily);

  const envelopeRows = useMemo(() => {
    const mult = selectedCycle === 'previous' ? 1.08 : 1;
    return envelopes.map((env) => {
      const spent =
        Math.round(
          (transactions
            .filter((tx) => !tx.exclude && tx.amount > 0 && tx.category === env.category)
            .reduce((s, tx) => s + tx.amount, 0) * mult || 18) * 100,
        ) / 100;
      return { ...env, spent };
    });
  }, [envelopes, transactions, selectedCycle]);

  const totalDonut = envelopeRows.reduce((s, r) => s + r.spent, 0) || 1;
  const circumference = 2 * Math.PI * 46;

  const navItems: { id: TabKey; label: string; Icon: React.ComponentType<{ className?: string }> }[] = [
    { id: 'accueil', label: 'Accueil', Icon: Home },
    { id: 'comptes', label: 'Comptes', Icon: Landmark },
    { id: 'virements', label: 'Virements', Icon: ArrowRightLeft },
    { id: 'analyses', label: 'Analyses', Icon: BarChart3 },
  ];

  const appHeader = (
    <header className={`border-b px-4 py-3 flex items-center justify-between gap-2 sticky top-0 z-20 ${t.card}`}>
      <div className="flex items-center gap-2.5 min-w-0">
        <div className="w-9 h-9 rounded-full bg-emerald-500 text-white font-extrabold text-sm flex items-center justify-center shrink-0">
          A
        </div>
        <div className="min-w-0">
          <p className="text-sm font-extrabold tracking-tight truncate">Aura Money</p>
          <p className={`text-xs truncate ${t.muted}`}>Coffre local chiffré</p>
        </div>
      </div>

      <div className="flex items-center gap-1.5">
        <button
          type="button"
          onClick={() => setPrivacy((p) => !p)}
          aria-label="Masquer ou afficher les montants"
          className={`min-h-[44px] min-w-[44px] rounded-xl border flex items-center justify-center transition ${t.soft}`}
        >
          {privacy ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
        </button>
        <button
          type="button"
          onClick={() => setDark((d) => !d)}
          aria-label="Basculer thème Clair et Sombre"
          className={`min-h-[44px] min-w-[44px] rounded-xl border flex items-center justify-center transition ${t.soft}`}
        >
          {dark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
        </button>
        <button
          type="button"
          onClick={() => setLocked(true)}
          aria-label="Verrouiller Aura Vault"
          className={`min-h-[44px] min-w-[44px] rounded-xl border flex items-center justify-center transition ${t.soft}`}
        >
          <Lock className="w-4 h-4" />
        </button>
      </div>
    </header>
  );

  const renderContent = () => {
    if (locked) {
      return (
        <div className="p-8 min-h-[540px] flex flex-col items-center justify-center text-center space-y-4">
          <div className="w-14 h-14 rounded-2xl bg-emerald-500 text-white flex items-center justify-center">
            <Lock className="w-7 h-7" />
          </div>
          <h2 className="text-lg font-extrabold">Coffre Aura Vault verrouillé</h2>
          <p className={`text-xs max-w-xs ${t.muted}`}>
            Vos comptes et opérations sont protégés localement sur votre appareil.
          </p>
          <button
            type="button"
            onClick={() => setLocked(false)}
            className="min-h-[44px] px-5 rounded-xl bg-emerald-500 hover:bg-emerald-600 text-white text-xs font-bold transition"
          >
            Déverrouiller
          </button>
        </div>
      );
    }

    if (activeTab === 'accueil') {
      const hero = (
        <section className={`border rounded-2xl p-5 shadow-sm ${t.card}`}>
          <div className="flex items-start justify-between gap-3">
            <div>
              <span className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-semibold bg-emerald-500/15 text-emerald-500">
                Cycle 25 nov. – 24 déc. · J-{remainingDays}
              </span>
              <p className={`text-xs mt-3 ${t.muted}`}>Dotation disponible aujourd&apos;hui</p>
              <div className="flex items-baseline gap-2 mt-0.5">
                <span className="text-3xl sm:text-4xl font-extrabold tracking-tight tabular-nums">
                  {fmtPlain(metrics.leftToday)}
                </span>
                <span className={`text-xs font-semibold tabular-nums ${t.muted}`}>
                  / {fmtPlain(metrics.dailyLimit)} / j
                </span>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setPrivacy((p) => !p)}
              aria-label="Basculer confidentialité"
              className={`min-h-[44px] min-w-[44px] rounded-xl border flex items-center justify-center ${t.soft}`}
            >
              {privacy ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>
          </div>

          <div className="mt-4">
            <div className={`h-2 rounded-full overflow-hidden ${dark ? 'bg-[#27272A]' : 'bg-slate-100'}`}>
              <div
                className={`h-full rounded-full transition-all duration-300 ${pctToday > 95 ? 'bg-red-500' : 'bg-emerald-500'}`}
                style={{ width: `${pctToday}%` }}
              />
            </div>
            <div className={`flex justify-between text-xs mt-1.5 tabular-nums ${t.muted}`}>
              <span>Dépensé aujourd&apos;hui : {fmtPlain(metrics.spentToday)}</span>
              <span>{pctToday} % du jour</span>
            </div>
          </div>

          <div className={`grid grid-cols-3 gap-2 mt-4 pt-4 border-t ${t.border}`}>
            <div>
              <p className={`text-xs ${t.muted}`}>Solde courant</p>
              <p className="text-sm font-bold tabular-nums mt-0.5">{fmtPlain(metrics.budgetBalance)}</p>
            </div>
            <div>
              <p className={`text-xs ${t.muted}`}>Reste à vivre</p>
              <p className="text-sm font-bold text-emerald-500 tabular-nums mt-0.5">{fmtPlain(metrics.remainingPool)}</p>
            </div>
            <div>
              <p className={`text-xs ${t.muted}`}>Épargne mois</p>
              <p className="text-sm font-bold tabular-nums mt-0.5">
                {fmtPlain(metrics.monthlySavings + metrics.roundUpTotal)}
              </p>
            </div>
          </div>
        </section>
      );

      const quickGrid = (
        <section className="grid grid-cols-4 gap-2 sm:gap-3">
          {[
            { id: 'add' as const, label: 'Ajouter', Icon: Plus, accent: true },
            { id: 'virements' as const, label: 'Virer', Icon: ArrowRightLeft, accent: false },
            { id: 'sim' as const, label: 'Simuler', Icon: Calculator, accent: false },
            { id: 'aura' as const, label: 'Aura IA', Icon: Sparkles, accent: false },
          ].map((act) => (
            <button
              key={act.id}
              type="button"
              onClick={() => {
                if (act.id === 'virements') {
                  setDrawer(null);
                  setActiveTab('virements');
                } else {
                  setDrawer((cur) => (cur === act.id ? null : act.id));
                }
              }}
              className={`border rounded-2xl py-3 px-2 min-h-[44px] flex flex-col items-center justify-center gap-1.5 shadow-sm transition active:scale-[0.98] ${t.card}`}
            >
              <span
                className={`w-11 h-11 rounded-full flex items-center justify-center ${
                  act.accent ? 'bg-emerald-500 text-white' : `${t.soft}`
                }`}
              >
                <act.Icon className="w-5 h-5" />
              </span>
              <span className="text-xs font-semibold">{act.label}</span>
            </button>
          ))}
        </section>
      );

      const drawerNode = drawer && (
        <section className={`border rounded-2xl p-4 shadow-sm space-y-3 ${t.card}`}>
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold">
              {drawer === 'add'
                ? 'Nouvelle opération'
                : drawer === 'sim'
                  ? "Simulateur d'achat express"
                  : 'Demander à Aura'}
            </h3>
            <button
              type="button"
              onClick={() => setDrawer(null)}
              className={`min-h-[44px] min-w-[44px] flex items-center justify-center rounded-xl ${t.muted}`}
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          {drawer === 'add' && (
            <form onSubmit={handleQuickAdd} className="space-y-2.5">
              <div className="grid grid-cols-2 gap-2">
                <select
                  value={qaKind}
                  onChange={(e) => setQaKind(e.target.value as 'expense' | 'refund')}
                  className={`min-h-[44px] px-3 rounded-xl border text-xs font-semibold ${t.soft}`}
                >
                  <option value="expense">Dépense (-)</option>
                  <option value="refund">Remboursement (+)</option>
                </select>
                <select
                  value={qaCat}
                  onChange={(e) => setQaCat(e.target.value as CategoryKey)}
                  className={`min-h-[44px] px-3 rounded-xl border text-xs font-semibold ${t.soft}`}
                >
                  {Object.entries(CATEGORY_META).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v.label}
                    </option>
                  ))}
                </select>
              </div>
              <div className="grid grid-cols-3 gap-2">
                <input
                  value={qaMerchant}
                  onChange={(e) => setQaMerchant(e.target.value)}
                  placeholder="Marchand (ex. Marché)"
                  required
                  className={`col-span-2 min-h-[44px] px-3 rounded-xl border text-xs ${t.soft}`}
                />
                <input
                  type="number"
                  step="0.01"
                  value={qaAmount}
                  onChange={(e) => setQaAmount(e.target.value)}
                  required
                  className={`min-h-[44px] px-3 rounded-xl border text-xs font-bold tabular-nums ${t.soft}`}
                />
              </div>
              <button
                type="submit"
                className="w-full min-h-[44px] rounded-xl bg-emerald-500 hover:bg-emerald-600 text-white text-xs font-bold"
              >
                Enregistrer sur Compte Courant
              </button>
            </form>
          )}

          {drawer === 'sim' && (
            <div className="space-y-2.5">
              <div className="grid grid-cols-3 gap-2">
                <input
                  value={simLabel}
                  onChange={(e) => setSimLabel(e.target.value)}
                  className={`col-span-2 min-h-[44px] px-3 rounded-xl border text-xs ${t.soft}`}
                />
                <input
                  type="number"
                  min="1"
                  step="5"
                  value={simAmount}
                  onChange={(e) => setSimAmount(e.target.value)}
                  className={`min-h-[44px] px-3 rounded-xl border text-xs font-bold tabular-nums ${t.soft}`}
                />
              </div>
              <div className="rounded-xl p-3 bg-emerald-500/10 space-y-1 text-xs">
                <p className="font-bold text-emerald-500">
                  {simPool < 0
                    ? 'Risqué sur ce cycle'
                    : simNewDaily < metrics.dailyLimit * 0.72
                      ? 'Serré sur fin de cycle'
                      : 'Confortable dans votre dotation'}
                </p>
                <p className={`tabular-nums ${t.muted}`}>
                  Nouvelle dotation : <strong>{fmtPlain(simNewDaily)} / j</strong> (-{fmtPlain(simDrop)} / j)
                </p>
              </div>
            </div>
          )}

          {drawer === 'aura' && (
            <div className="space-y-2.5">
              <div className="flex flex-wrap gap-1.5">
                {[
                  'Combien en restos ce mois ?',
                  'Puis-je acheter des écouteurs à 90 € ?',
                  'Crée une tirelire Vélo 450 €',
                ].map((q) => (
                  <button
                    key={q}
                    type="button"
                    onClick={() => setAuraPrompt(q)}
                    className={`min-h-[36px] px-2.5 rounded-full border text-xs ${t.soft}`}
                  >
                    {q}
                  </button>
                ))}
              </div>
              <div className={`rounded-xl p-3 border text-xs space-y-2 ${t.soft}`}>
                <p className={t.muted}>
                  Question : <strong className={dark ? 'text-white' : 'text-slate-900'}>{auraPrompt}</strong>
                </p>
                <p>
                  {auraPrompt.includes('Vélo')
                    ? 'Proposition prête : créer la tirelire « Vélo électrique » (450,00 €).'
                    : auraPrompt.includes('restos')
                      ? `Vous avez dépensé ${fmtPlain(42.4)} en Restos & Cafés (hors avance de 34,00 €).`
                      : `Cet achat ramène votre dotation à ${fmtPlain(Math.max(0, (metrics.remainingPool - 90) / remainingDays))} / j (Confortable).`}
                </p>
                {auraPrompt.includes('Vélo') && (
                  <button
                    type="button"
                    onClick={() => {
                      setSavingsGoals((prev) => [...prev, { id: Date.now(), name: 'Vélo électrique', target: 450, current: 50 }]);
                      setDrawer(null);
                      notify('Tirelire Vélo créée !');
                    }}
                    className="min-h-[44px] px-3 rounded-xl bg-emerald-500 text-white text-xs font-bold"
                  >
                    Confirmer : Créer la tirelire
                  </button>
                )}
              </div>
            </div>
          )}
        </section>
      );

      const txList = (
        <section className={`border rounded-2xl p-4 sm:p-5 shadow-sm space-y-4 ${t.card}`}>
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
            <h2 className="text-sm font-bold tracking-tight">Dernières opérations</h2>
            <label className="relative flex items-center">
              <Search className={`w-4 h-4 absolute left-3 ${t.muted}`} />
              <input
                type="search"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Marchand, catégorie, #tag…"
                className={`w-full sm:w-56 min-h-[40px] pl-9 pr-3 rounded-xl border text-xs outline-none focus:ring-2 focus:ring-emerald-500 ${t.soft}`}
              />
            </label>
          </div>

          <div className="space-y-4">
            {groupedTransactions.map((g) => (
              <div key={g.label}>
                <p className={`text-xs font-semibold mb-2 ${t.muted}`}>{g.label}</p>
                <div className={`divide-y ${t.border}`}>
                  {g.items.map((tx) => {
                    const meta = CATEGORY_META[tx.category] ?? CATEGORY_META.Other;
                    const CatIcon = meta.Icon;
                    const acc = accounts.find((a) => a.id === tx.accountId);
                    const isCredit = tx.amount < 0;
                    return (
                      <div key={tx.id} className="py-3 flex items-center justify-between gap-3">
                        <div className="flex items-center gap-3 min-w-0">
                          <span
                            className={`w-10 h-10 rounded-xl shrink-0 flex items-center justify-center ${
                              isCredit ? 'bg-emerald-500/15 text-emerald-500' : t.soft
                            }`}
                          >
                            <CatIcon className="w-4 h-4" />
                          </span>
                          <div className="min-w-0">
                            <p className="text-sm font-semibold truncate">{tx.merchant}</p>
                            <div className={`flex items-center gap-1.5 flex-wrap text-xs mt-0.5 ${t.muted}`}>
                              <span>{meta.label}</span>
                              <span>· {acc?.name ?? 'Compte'}</span>
                              {tx.recurring && <span className={`px-1.5 py-0.5 rounded text-[11px] ${t.soft}`}>Récurrent</span>}
                              {tx.exclude && (
                                <span className="px-1.5 py-0.5 rounded text-[11px] bg-amber-500/15 text-amber-500">
                                  Hors budget
                                </span>
                              )}
                              {tx.tags.map((tag) => (
                                <span key={tag} className="px-1.5 py-0.5 rounded text-[11px] bg-emerald-500/15 text-emerald-500">
                                  {tag}
                                </span>
                              ))}
                            </div>
                          </div>
                        </div>
                        <span
                          className={`text-sm font-bold tabular-nums shrink-0 ${
                            isCredit ? 'text-emerald-500' : ''
                          }`}
                        >
                          {fmtSignedTx(tx.amount)}
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        </section>
      );

      if (viewport === 'desktop') {
        return (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
            <div className="lg:col-span-5 space-y-4">
              {hero}
              {quickGrid}
              {drawerNode}
            </div>
            <div className="lg:col-span-7">{txList}</div>
          </div>
        );
      }
      return (
        <div className="space-y-4">
          {hero}
          {quickGrid}
          {drawerNode}
          {txList}
        </div>
      );
    }

    if (activeTab === 'comptes') {
      return (
        <div className="space-y-4">
          <section className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className={`border rounded-2xl p-4 shadow-sm ${t.card}`}>
              <p className={`text-xs ${t.muted}`}>Patrimoine net total</p>
              <p className="text-2xl font-extrabold tabular-nums mt-1">{fmtPlain(metrics.netWorth)}</p>
            </div>
            <div className={`border rounded-2xl p-4 shadow-sm ${t.card}`}>
              <p className={`text-xs ${t.muted}`}>Disponible budget</p>
              <p className="text-2xl font-extrabold text-emerald-500 tabular-nums mt-1">
                {fmtPlain(metrics.budgetBalance)}
              </p>
            </div>
            <div className={`border rounded-2xl p-4 shadow-sm ${t.card}`}>
              <p className={`text-xs ${t.muted}`}>Épargne &amp; placements</p>
              <p className="text-2xl font-extrabold tabular-nums mt-1">{fmtPlain(metrics.savingsBalance)}</p>
            </div>
          </section>

          <section className="space-y-2.5">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold">Mes comptes réels</h2>
              <button
                type="button"
                onClick={() => {
                  setSyncing(true);
                  window.setTimeout(() => {
                    setSyncing(false);
                    notify('Comptes synchronisés');
                  }, 600);
                }}
                className={`min-h-[44px] px-3 rounded-xl border text-xs font-semibold flex items-center gap-1.5 ${t.card}`}
              >
                <RefreshCw className={`w-3.5 h-3.5 ${syncing ? 'animate-spin' : ''}`} />
                {syncing ? 'Actualisation…' : 'Synchroniser'}
              </button>
            </div>

            <div
              className={
                viewport === 'mobile'
                  ? 'flex gap-3 overflow-x-auto no-scrollbar pb-1 snap-x'
                  : 'grid grid-cols-2 lg:grid-cols-4 gap-3'
              }
            >
              {accounts.map((acc) => {
                const active = acc.id === selectedAccount.id;
                return (
                  <button
                    key={acc.id}
                    type="button"
                    onClick={() => setSelectedAccountId(acc.id)}
                    className={`${viewport === 'mobile' ? 'min-w-[235px] snap-start' : ''} text-left rounded-2xl p-4 border shadow-sm transition ${
                      active ? 'bg-emerald-500 text-white border-emerald-600' : t.card
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className={`text-xs font-semibold ${active ? 'text-emerald-50' : t.muted}`}>
                        {ACCOUNT_TYPE_FR[acc.type]}
                      </span>
                      {acc.isPrimary && (
                        <span
                          className={`px-2 py-0.5 rounded-full text-[11px] font-bold ${
                            active ? 'bg-white/20 text-white' : 'bg-emerald-500/15 text-emerald-500'
                          }`}
                        >
                          PRINCIPAL
                        </span>
                      )}
                    </div>
                    <p className="text-base font-bold mt-2 truncate">{acc.name}</p>
                    <p className="text-2xl font-extrabold tabular-nums mt-1">{fmtPlain(acc.balance)}</p>
                    <p className={`text-[11px] mt-3 ${active ? 'text-emerald-50' : t.muted}`}>
                      {acc.includeInBudget ? 'Inclus au budget' : 'Hors budget'} · {acc.synced ? 'Synchro bancaire' : 'Manuel'}
                    </p>
                  </button>
                );
              })}
            </div>
          </section>

          <section className={`border rounded-2xl p-4 sm:p-5 shadow-sm space-y-4 ${t.card}`}>
            <div className="flex items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-bold">Paramètres de « {selectedAccount.name} »</h3>
                <p className={`text-xs ${t.muted}`}>{selectedAccount.institution}</p>
              </div>
              {!selectedAccount.isPrimary && (
                <button
                  type="button"
                  onClick={() => {
                    setAccounts((prev) => prev.map((a) => ({ ...a, isPrimary: a.id === selectedAccount.id })));
                    notify('Compte principal mis à jour');
                  }}
                  className="min-h-[44px] px-3 rounded-xl bg-emerald-500/15 text-emerald-500 text-xs font-semibold"
                >
                  Définir principal
                </button>
              )}
            </div>

            <div className={`flex items-center justify-between gap-3 py-2 border-t ${t.border}`}>
              <div>
                <p className="text-xs font-semibold">Inclure dans le budget quotidien</p>
                <p className={`text-xs ${t.muted}`}>Ce compte alimente votre dotation du cycle</p>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={selectedAccount.includeInBudget}
                onClick={() =>
                  setAccounts((prev) =>
                    prev.map((a) =>
                      a.id === selectedAccount.id ? { ...a, includeInBudget: !a.includeInBudget } : a,
                    ),
                  )
                }
                className="min-h-[44px] px-2 flex items-center"
              >
                <span
                  className={`w-12 h-7 rounded-full p-1 transition flex items-center ${
                    selectedAccount.includeInBudget ? 'bg-emerald-500' : dark ? 'bg-[#27272A]' : 'bg-slate-200'
                  }`}
                >
                  <span
                    className={`w-5 h-5 rounded-full bg-white shadow transition-transform ${
                      selectedAccount.includeInBudget ? 'translate-x-5' : 'translate-x-0'
                    }`}
                  />
                </span>
              </button>
            </div>

            <div className={`pt-3 border-t space-y-2 ${t.border}`}>
              <div className="flex justify-between text-xs">
                <span className="font-semibold">Objectif d&apos;épargne mensuel</span>
                <span className="font-bold text-emerald-500 tabular-nums">
                  {savingsTargetPct} % ({fmtPlain(metrics.monthlySavings)})
                </span>
              </div>
              <input
                type="range"
                min={0}
                max={40}
                value={savingsTargetPct}
                onChange={(e) => setSavingsTargetPct(Number(e.target.value))}
                className="w-full h-2 accent-emerald-500 cursor-pointer"
              />
              <p className={`text-xs tabular-nums ${t.muted}`}>
                Impact direct sur la dotation : <strong>{fmtPlain(metrics.dailyLimit)} / j</strong>
              </p>
            </div>

            <div className={`flex items-center justify-between gap-3 pt-3 border-t ${t.border}`}>
              <div>
                <p className="text-xs font-semibold">Micro-épargne par arrondi</p>
                <p className={`text-xs ${t.muted}`}>{fmtPlain(metrics.roundUpTotal)} cumulés sur ce cycle</p>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={roundUpEnabled}
                onClick={() => setRoundUpEnabled((r) => !r)}
                className="min-h-[44px] px-2 flex items-center"
              >
                <span
                  className={`w-12 h-7 rounded-full p-1 transition flex items-center ${
                    roundUpEnabled ? 'bg-emerald-500' : dark ? 'bg-[#27272A]' : 'bg-slate-200'
                  }`}
                >
                  <span
                    className={`w-5 h-5 rounded-full bg-white shadow transition-transform ${
                      roundUpEnabled ? 'translate-x-5' : 'translate-x-0'
                    }`}
                  />
                </span>
              </button>
            </div>
          </section>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <section className={`border rounded-2xl p-4 sm:p-5 shadow-sm space-y-3 ${t.card}`}>
              <h3 className="text-sm font-bold flex items-center gap-1.5">
                <PiggyBank className="w-4 h-4 text-emerald-500" /> Tirelires d&apos;épargne
              </h3>
              <div className="space-y-3">
                {savingsGoals.map((g) => {
                  const pct = Math.min(100, Math.round((g.current / g.target) * 100));
                  return (
                    <div key={g.id} className="space-y-1.5">
                      <div className="flex justify-between text-xs">
                        <span className="font-semibold">{g.name}</span>
                        <span className={`tabular-nums ${t.muted}`}>
                          {fmtPlain(g.current)} / {fmtPlain(g.target)} ({pct} %)
                        </span>
                      </div>
                      <div className={`h-2 rounded-full overflow-hidden ${dark ? 'bg-[#27272A]' : 'bg-slate-100'}`}>
                        <div className="h-full bg-emerald-500 rounded-full" style={{ width: `${pct}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>

            <section className={`border rounded-2xl p-4 sm:p-5 shadow-sm space-y-3 ${t.card}`}>
              <div className="flex justify-between items-center">
                <h3 className="text-sm font-bold">Charges fixes mensuelles</h3>
                <span className="text-xs font-bold tabular-nums">{fmtPlain(metrics.fixedTotal)}</span>
              </div>
              <div className={`divide-y ${t.border}`}>
                {fixedBills.map((b) => (
                  <div key={b.id} className="py-2.5 flex items-center justify-between gap-2">
                    <div>
                      <p className={`text-xs font-semibold ${b.active ? '' : `line-through ${t.muted}`}`}>{b.name}</p>
                      <p className={`text-xs tabular-nums ${t.muted}`}>{fmtPlain(b.amount)} / mois</p>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        setFixedBills((prev) => prev.map((x) => (x.id === b.id ? { ...x, active: !x.active } : x)))
                      }
                      className={`min-h-[44px] px-3 rounded-xl text-xs font-semibold ${
                        b.active ? 'bg-emerald-500/15 text-emerald-500' : t.soft
                      }`}
                    >
                      {b.active ? 'Active' : 'En pause'}
                    </button>
                  </div>
                ))}
              </div>
            </section>
          </div>
        </div>
      );
    }

    if (activeTab === 'virements') {
      const fromAcc = accounts.find((a) => a.id === transferFromId) ?? accounts[0];
      const toAcc = accounts.find((a) => a.id === transferToId) ?? accounts[1];
      const parsedAmt = parseFloat(transferAmount.replace(',', '.')) || 0;
      const sameAcc = fromAcc.id === toAcc.id;
      const insufficient = parsedAmt > fromAcc.balance;
      const valid = parsedAmt > 0 && !sameAcc && !insufficient;

      return (
        <div className={viewport === 'desktop' ? 'grid grid-cols-1 lg:grid-cols-12 gap-5 items-start' : 'space-y-4'}>
          <section className={`${viewport === 'desktop' ? 'lg:col-span-7' : ''} border rounded-2xl p-5 shadow-sm space-y-4 ${t.card}`}>
            <div className="rounded-xl p-3 bg-emerald-500/15 text-emerald-500 text-xs font-medium">
              Virement interne entre vos comptes : n&apos;altère ni vos dépenses ni la médiane du cycle.
            </div>

            {transferSuccess ? (
              <div className="rounded-2xl p-6 text-center space-y-3 bg-emerald-500/10 border border-emerald-500/20">
                <div className="w-12 h-12 rounded-full bg-emerald-500 text-white mx-auto flex items-center justify-center">
                  <Check className="w-6 h-6" />
                </div>
                <p className="text-base font-extrabold text-emerald-500">Virement interne effectué</p>
                <p className="text-xs tabular-nums">{transferSuccess}</p>
                <button
                  type="button"
                  onClick={() => setTransferSuccess(null)}
                  className="min-h-[44px] px-4 rounded-xl bg-emerald-500 text-white text-xs font-bold"
                >
                  Nouveau virement
                </button>
              </div>
            ) : (
              <>
                <div className="space-y-2">
                  <p className={`text-xs font-semibold ${t.muted}`}>Depuis le compte</p>
                  <div className="flex gap-2 overflow-x-auto no-scrollbar pb-1">
                    {accounts.map((a) => (
                      <button
                        key={a.id}
                        type="button"
                        onClick={() => setTransferFromId(a.id)}
                        className={`min-h-[44px] shrink-0 px-3.5 py-2 rounded-xl border text-left transition ${
                          a.id === fromAcc.id ? 'border-emerald-500 bg-emerald-500/10' : t.soft
                        }`}
                      >
                        <p className="text-xs font-bold">{a.name}</p>
                        <p className={`text-xs tabular-nums ${t.muted}`}>{fmtPlain(a.balance)}</p>
                      </button>
                    ))}
                  </div>
                </div>

                <div className="flex justify-center">
                  <button
                    type="button"
                    aria-label="Inverser les comptes"
                    onClick={() => {
                      setTransferFromId(transferToId);
                      setTransferToId(transferFromId);
                    }}
                    className={`min-h-[44px] min-w-[44px] rounded-full border flex items-center justify-center ${t.soft}`}
                  >
                    <ArrowUpDown className="w-4 h-4" />
                  </button>
                </div>

                <div className="space-y-2">
                  <p className={`text-xs font-semibold ${t.muted}`}>Vers le compte</p>
                  <div className="flex gap-2 overflow-x-auto no-scrollbar pb-1">
                    {accounts.map((a) => (
                      <button
                        key={a.id}
                        type="button"
                        onClick={() => setTransferToId(a.id)}
                        className={`min-h-[44px] shrink-0 px-3.5 py-2 rounded-xl border text-left transition ${
                          a.id === toAcc.id ? 'border-emerald-500 bg-emerald-500/10' : t.soft
                        }`}
                      >
                        <p className="text-xs font-bold">{a.name}</p>
                        <p className={`text-xs tabular-nums ${t.muted}`}>{fmtPlain(a.balance)}</p>
                      </button>
                    ))}
                  </div>
                </div>

                <div className="pt-2 text-center space-y-2">
                  <p className={`text-xs ${t.muted}`}>Montant du virement</p>
                  <div className="flex items-center justify-center gap-1">
                    <input
                      type="number"
                      step="0.01"
                      value={transferAmount}
                      onChange={(e) => setTransferAmount(e.target.value)}
                      className={`w-44 text-center text-4xl font-extrabold tabular-nums bg-transparent outline-none border-b-2 pb-1 focus:border-emerald-500 ${t.border}`}
                    />
                    <span className={`text-2xl font-bold ${t.muted}`}>€</span>
                  </div>
                  <div className="flex justify-center gap-2 pt-1">
                    {[50, 100, 250].map((v) => (
                      <button
                        key={v}
                        type="button"
                        onClick={() => setTransferAmount(String(parsedAmt + v))}
                        className={`min-h-[40px] px-3 rounded-full border text-xs font-semibold tabular-nums ${t.soft}`}
                      >
                        +{v} €
                      </button>
                    ))}
                  </div>
                  {sameAcc && <p className="text-xs font-semibold text-red-500">Choisissez deux comptes différents.</p>}
                  {insufficient && (
                    <p className="text-xs font-semibold text-red-500">
                      Solde insuffisant sur {fromAcc.name} ({fmtPlain(fromAcc.balance)}).
                    </p>
                  )}
                </div>

                <div>
                  <label className={`text-xs block mb-1 ${t.muted}`}>Libellé interne (optionnel)</label>
                  <input
                    type="text"
                    value={transferLabel}
                    onChange={(e) => setTransferLabel(e.target.value)}
                    className={`w-full min-h-[44px] px-3 rounded-xl border text-xs ${t.soft}`}
                  />
                </div>

                <button
                  type="button"
                  disabled={!valid}
                  onClick={handleExecuteTransfer}
                  className="w-full min-h-[48px] rounded-2xl bg-emerald-500 hover:bg-emerald-600 disabled:opacity-40 text-white text-sm font-bold tabular-nums transition"
                >
                  Virer {parsedAmt > 0 ? parsedAmt.toLocaleString('fr-FR', { minimumFractionDigits: 2 }) : '0,00'} €
                </button>
              </>
            )}
          </section>

          <section className={`${viewport === 'desktop' ? 'lg:col-span-5' : ''} border rounded-2xl p-5 shadow-sm space-y-3 ${t.card}`}>
            <h3 className="text-sm font-bold">Historique des virements internes</h3>
            <div className={`divide-y ${t.border}`}>
              {transfers.map((tr) => {
                const fromName = accounts.find((a) => a.id === tr.fromId)?.name ?? 'Compte';
                const toName = accounts.find((a) => a.id === tr.toId)?.name ?? 'Compte';
                return (
                  <div key={tr.id} className="py-3 flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <p className="text-xs font-bold truncate">
                        {fromName} → {toName}
                      </p>
                      <p className={`text-xs truncate ${t.muted}`}>
                        {tr.date}
                        {tr.label ? ` · ${tr.label}` : ''}
                      </p>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span className="text-xs font-bold tabular-nums">{fmtPlain(tr.amount)}</span>
                      <button
                        type="button"
                        onClick={() => handleUndoTransfer(tr)}
                        title="Annuler ce virement"
                        className={`min-h-[40px] min-w-[40px] rounded-xl border flex items-center justify-center hover:text-red-500 ${t.soft} ${t.muted}`}
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        </div>
      );
    }

    let donutOffset = 0;
    const pendingAdvances = advances.filter((a) => !a.settled);

    return (
      <div className="space-y-4">
        <section className={`border rounded-2xl p-4 sm:p-5 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${t.card}`}>
          <div>
            <p className={`text-xs ${t.muted}`}>Score Aura Replay du cycle</p>
            <div className="flex items-baseline gap-2 mt-0.5">
              <span className="text-2xl font-extrabold text-emerald-500 tabular-nums">
                {selectedCycle === 'previous' ? '84' : '89'} / 100
              </span>
              <span className={`text-xs tabular-nums ${t.muted}`}>
                Médiane : {selectedCycle === 'previous' ? '24,10' : '21,50'} € / jour
              </span>
            </div>
          </div>
          <div className={`inline-flex rounded-xl border p-1 ${t.soft}`}>
            <button
              type="button"
              onClick={() => setSelectedCycle('current')}
              className={`min-h-[40px] px-3 rounded-lg text-xs font-semibold ${
                selectedCycle === 'current' ? t.card : t.muted
              }`}
            >
              Cycle actuel
            </button>
            <button
              type="button"
              onClick={() => setSelectedCycle('previous')}
              className={`min-h-[40px] px-3 rounded-lg text-xs font-semibold ${
                selectedCycle === 'previous' ? t.card : t.muted
              }`}
            >
              Cycle précédent
            </button>
          </div>
        </section>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          <section className={`lg:col-span-5 border rounded-2xl p-5 shadow-sm space-y-4 ${t.card}`}>
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-bold">
                {chartMode === 'donut' ? 'Répartition des dépenses' : 'Trajectoire du solde'}
              </h2>
              <div className={`inline-flex rounded-xl border p-1 ${t.soft}`}>
                <button
                  type="button"
                  onClick={() => setChartMode('donut')}
                  className={`min-h-[36px] px-2.5 rounded-lg text-xs font-semibold ${
                    chartMode === 'donut' ? t.card : t.muted
                  }`}
                >
                  Anneau
                </button>
                <button
                  type="button"
                  onClick={() => setChartMode('line')}
                  className={`min-h-[36px] px-2.5 rounded-lg text-xs font-semibold ${
                    chartMode === 'line' ? t.card : t.muted
                  }`}
                >
                  Courbe
                </button>
              </div>
            </div>

            {chartMode === 'donut' ? (
              <div className="flex items-center gap-4">
                <svg viewBox="0 0 128 128" className="w-32 h-32 -rotate-90 shrink-0">
                  {envelopeRows.map((row) => {
                    const dash = (row.spent / totalDonut) * circumference;
                    const currentOffset = donutOffset;
                    donutOffset += dash;
                    return (
                      <circle
                        key={row.category}
                        cx="64"
                        cy="64"
                        r="46"
                        fill="none"
                        stroke={row.color}
                        strokeWidth="14"
                        strokeDasharray={`${dash.toFixed(1)} ${circumference.toFixed(1)}`}
                        strokeDashoffset={(-currentOffset).toFixed(1)}
                      />
                    );
                  })}
                </svg>
                <div className="space-y-1.5 flex-1 min-w-0">
                  {envelopeRows.map((row) => (
                    <div key={row.category} className="flex items-center justify-between text-xs gap-2">
                      <span className="flex items-center gap-1.5 truncate">
                        <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ background: row.color }} />
                        <span className="truncate">{row.label}</span>
                      </span>
                      <span className="font-bold tabular-nums shrink-0">{fmtPlain(row.spent)}</span>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <svg viewBox="0 0 320 130" className="w-full h-36">
                <polyline
                  fill="none"
                  stroke="#10B981"
                  strokeWidth="3"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  points="10,28 55,36 105,42 155,54 205,60"
                />
                <polyline
                  fill="none"
                  stroke="#94A3B8"
                  strokeWidth="2"
                  strokeDasharray="5 5"
                  points="205,60 255,74 308,86"
                />
                <circle cx="205" cy="60" r="5" fill="#10B981" />
                <text x="195" y="48" fontSize="10" fill="currentColor">
                  Aujourd&apos;hui
                </text>
                <text x="236" y="106" fontSize="10" fill="currentColor" opacity="0.7">
                  Projection fin de cycle
                </text>
              </svg>
            )}
          </section>

          <section className={`lg:col-span-7 border rounded-2xl p-5 shadow-sm space-y-3 ${t.card}`}>
            <h2 className="text-sm font-bold">Enveloppes mensuelles par catégorie</h2>
            <div className="space-y-3">
              {envelopeRows.map((row) => {
                const pct = Math.round((row.spent / row.limit) * 100);
                const barCls = pct >= 100 ? 'bg-red-500' : pct >= 80 ? 'bg-amber-500' : 'bg-emerald-500';
                const isEditing = editingCat === row.category;
                return (
                  <div key={row.category} className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <span className="font-semibold">{row.label}</span>
                      <div className="flex items-center gap-2">
                        <span className="font-semibold tabular-nums">
                          {fmtPlain(row.spent)} / {fmtPlain(row.limit)}
                        </span>
                        {isEditing ? (
                          <>
                            <input
                              type="number"
                              value={editLimitDraft}
                              onChange={(e) => setEditLimitDraft(e.target.value)}
                              className={`w-20 min-h-[34px] px-2 rounded-lg border text-xs tabular-nums ${t.soft}`}
                            />
                            <button
                              type="button"
                              onClick={() => {
                                const val = parseFloat(editLimitDraft) || 0;
                                if (val > 0) {
                                  setEnvelopes((prev) =>
                                    prev.map((x) => (x.category === row.category ? { ...x, limit: val } : x)),
                                  );
                                  notify('Plafond mis à jour');
                                }
                                setEditingCat(null);
                              }}
                              className="min-h-[34px] px-2 rounded-lg bg-emerald-500 text-white text-xs font-bold"
                            >
                              OK
                            </button>
                          </>
                        ) : (
                          <button
                            type="button"
                            onClick={() => {
                              setEditingCat(row.category);
                              setEditLimitDraft(String(row.limit));
                            }}
                            aria-label={`Modifier le plafond ${row.label}`}
                            className={`min-h-[36px] min-w-[36px] rounded-lg border flex items-center justify-center ${t.soft} ${t.muted}`}
                          >
                            <Edit3 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                    </div>
                    <div className={`h-2 rounded-full overflow-hidden ${dark ? 'bg-[#27272A]' : 'bg-slate-100'}`}>
                      <div className={`h-full rounded-full ${barCls}`} style={{ width: `${Math.min(100, pct)}%` }} />
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        </div>

        <section className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className={`border rounded-2xl p-4 sm:p-5 shadow-sm space-y-3 ${t.card}`}>
            <h3 className="text-sm font-bold">Avances à récupérer (#avance)</h3>
            {pendingAdvances.length === 0 ? (
              <p className={`text-xs ${t.muted}`}>Toutes vos avances ont été remboursées.</p>
            ) : (
              pendingAdvances.map((adv) => (
                <div key={adv.id} className={`rounded-xl p-3 border flex items-center justify-between gap-2 ${t.soft}`}>
                  <div>
                    <p className="text-xs font-bold">{adv.merchant}</p>
                    <p className={`text-xs tabular-nums ${t.muted}`}>
                      {adv.person} · {fmtPlain(adv.amount)}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleSettleAdvance(adv)}
                    className="min-h-[44px] px-3 rounded-xl bg-emerald-500 text-white text-xs font-bold"
                  >
                    Remboursé
                  </button>
                </div>
              ))
            )}
          </div>

          <div className={`border rounded-2xl p-4 sm:p-5 shadow-sm space-y-2.5 ${t.card}`}>
            <h3 className="text-sm font-bold">Radar &amp; Calendrier du cycle</h3>
            <div className="rounded-xl p-3 bg-amber-500/15 text-amber-500 text-xs font-semibold">
              Hausse détectée : Streaming Musical (+1,00 € / mois)
            </div>
            {CALENDAR_EVENTS.map((ev) => (
              <div key={ev.id} className="flex items-center justify-between text-xs py-1">
                <span className="flex items-center gap-1.5">
                  <Calendar className="w-3.5 h-3.5 text-emerald-500" /> {ev.title} ({ev.date})
                </span>
                <span className="font-bold tabular-nums">{fmtPlain(ev.estimatedCost)}</span>
              </div>
            ))}
          </div>
        </section>
      </div>
    );
  };

  return (
    <div className={`p-4 space-y-4 font-sans antialiased ${dark ? 'bg-zinc-950 text-zinc-100' : 'bg-slate-100 text-slate-900'}`}>
      <div className={`max-w-6xl mx-auto rounded-2xl border p-3 flex flex-wrap items-center justify-between gap-3 ${t.card}`}>
        <div>
          <span className="text-xs font-semibold text-emerald-500">Prototype UI/UX Aura Money</span>
          <h1 className="text-base font-bold">Aperçu Responsive Mobile &amp; Desktop</h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setViewport('mobile')}
            className={`min-h-[44px] px-3 rounded-xl text-xs font-semibold flex items-center gap-1.5 ${
              viewport === 'mobile' ? 'bg-emerald-500 text-white' : `border ${t.soft}`
            }`}
          >
            <Smartphone className="w-4 h-4" /> Mobile
          </button>
          <button
            type="button"
            onClick={() => setViewport('desktop')}
            className={`min-h-[44px] px-3 rounded-xl text-xs font-semibold flex items-center gap-1.5 ${
              viewport === 'desktop' ? 'bg-emerald-500 text-white' : `border ${t.soft}`
            }`}
          >
            <Monitor className="w-4 h-4" /> Desktop Tauri
          </button>
          <button
            type="button"
            onClick={() => setDark((d) => !d)}
            className={`min-h-[44px] px-3 rounded-xl border text-xs font-semibold flex items-center gap-1.5 ${t.soft}`}
          >
            {dark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            {dark ? 'Mode Clair' : 'Mode Sombre'}
          </button>
        </div>
      </div>

      <div className="max-w-6xl mx-auto flex justify-center">
        {viewport === 'mobile' ? (
          <div className={`w-full max-w-[400px] rounded-[2.2rem] border-4 shadow-2xl overflow-hidden flex flex-col min-h-[760px] max-h-[820px] ${t.app}`}>
            {appHeader}
            <div className="flex-1 overflow-y-auto p-4">{renderContent()}</div>
            {!locked && (
              <nav aria-label="Navigation mobile" className={`border-t grid grid-cols-4 px-2 py-1.5 shrink-0 ${t.card}`}>
                {navItems.map((item) => {
                  const Icon = item.Icon;
                  const act = activeTab === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => setActiveTab(item.id)}
                      className={`min-h-[48px] flex flex-col items-center justify-center gap-0.5 rounded-xl transition ${
                        act ? 'text-emerald-500' : t.muted
                      }`}
                    >
                      <Icon className="w-5 h-5" />
                      <span className="text-[11px] font-bold">{item.label}</span>
                    </button>
                  );
                })}
              </nav>
            )}
          </div>
        ) : (
          <div className={`w-full rounded-3xl border shadow-2xl overflow-hidden flex min-h-[680px] ${t.app}`}>
            <aside className={`w-56 border-r p-4 flex flex-col justify-between shrink-0 ${t.card}`}>
              <div className="space-y-6">
                <div className="flex items-center gap-2.5 px-1">
                  <div className="w-9 h-9 rounded-full bg-emerald-500 text-white font-extrabold text-sm flex items-center justify-center">
                    A
                  </div>
                  <div>
                    <p className="text-sm font-extrabold">Aura Money</p>
                    <p className={`text-xs ${t.muted}`}>Desktop Tauri</p>
                  </div>
                </div>
                <nav className="space-y-1">
                  {navItems.map((item) => {
                    const Icon = item.Icon;
                    const act = activeTab === item.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => setActiveTab(item.id)}
                        className={`w-full min-h-[44px] px-3 rounded-xl flex items-center gap-2.5 text-xs font-bold transition ${
                          act ? t.navActive : t.muted
                        }`}
                      >
                        <Icon className="w-4 h-4" />
                        <span>{item.label}</span>
                      </button>
                    );
                  })}
                </nav>
              </div>
              <div className={`p-3 rounded-xl border text-xs space-y-1 ${t.soft}`}>
                <p className="font-bold">Coffre local AES-256</p>
                <p className={t.muted}>Aucune donnée hors ligne partagée</p>
              </div>
            </aside>
            <div className="flex-1 flex flex-col min-w-0">
              {appHeader}
              <div className="flex-1 p-6 overflow-y-auto">{renderContent()}</div>
            </div>
          </div>
        )}
      </div>

      {toast && (
        <div className="fixed bottom-5 right-5 z-50 px-4 py-2.5 rounded-xl bg-emerald-600 text-white text-xs font-bold shadow-lg">
          {toast}
        </div>
      )}
    </div>
  );
}

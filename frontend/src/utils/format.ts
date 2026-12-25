export const CATEGORY_FR: Record<string, string> = {
  Groceries: 'Courses',
  Dining: 'Restos & Cafés',
  Transport: 'Transports',
  Utilities: 'Factures',
  Entertainment: 'Loisirs',
  Shopping: 'Shopping',
  Health: 'Santé',
  Subscriptions: 'Abonnements',
  Other: 'Autres',
};

export function formatEur(value: number, privacy = false): string {
  if (privacy) return '•••• €';
  return `${Number(value || 0).toLocaleString('fr-FR', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })} €`;
}

export function formatSignedTx(amount: number, privacy = false): string {
  if (privacy) return '•••• €';
  const n = Number(amount || 0);
  const abs = Math.abs(n).toLocaleString('fr-FR', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return n < 0 ? `+${abs} €` : `-${abs} €`;
}

export function formatDayGroupLabel(isoDate: string, todayIso: string): string {
  if (isoDate === todayIso) return "Aujourd'hui";
  const today = new Date(`${todayIso}T00:00:00`);
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  const yIso = `${yesterday.getFullYear()}-${String(yesterday.getMonth() + 1).padStart(2, '0')}-${String(yesterday.getDate()).padStart(2, '0')}`;
  if (isoDate === yIso) return 'Hier';
  return new Date(`${isoDate}T00:00:00`).toLocaleDateString('fr-FR', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
  });
}

const INCOME_CREDIT_RE =
  /\b(salaire|paie|paye|revenu|bourse|caf|apl|france\s*travail|pole\s*emploi|allocation|indemnite)\b/;
const REFUND_HINT_RE = /\b(remboursement|avoir|retour|retrocession)\b/;

export function isIncomeCreditTx(tx: {
  amount: number;
  clean_merchant?: string;
  raw_text?: string;
}): boolean {
  if (Number(tx.amount) >= 0) return false;
  const combined = `${tx.clean_merchant ?? ''} ${tx.raw_text ?? ''}`.trim().toLowerCase();
  if (!combined) return false;
  const ascii = combined.normalize('NFKD').replace(/[\u0300-\u036f]/g, '');
  if (REFUND_HINT_RE.test(ascii)) return false;
  return INCOME_CREDIT_RE.test(ascii);
}

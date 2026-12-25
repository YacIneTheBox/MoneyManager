import React, { useState } from 'react';
import { Lock, ShieldCheck, KeyRound, AlertCircle } from 'lucide-react';
import { useBudget } from '../../context/BudgetContext';
import { ProfileSwitcher } from '../layout/ProfileSwitcher';

export const VaultLockModal: React.FC = () => {
  const { vaultLocked, unlockVault, activeProfile } = useBudget();
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!vaultLocked) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!password.trim()) return;
    try {
      setSubmitting(true);
      setError(null);
      await unlockVault(password);
      setPassword('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Mot de passe incorrect');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-obsidian-950/95 backdrop-blur-xl p-4">
      <div className="w-full max-w-md bg-obsidian-900 border border-obsidian-750 rounded-2xl p-6 sm:p-8 shadow-2xl space-y-5">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold text-slate-400">
            Profil : <strong className="text-white">{activeProfile?.name ?? 'Profil 1'}</strong>
          </span>
          <ProfileSwitcher compact />
        </div>
        <div className="flex flex-col items-center text-center mb-2">
          <div className="w-16 h-16 rounded-2xl bg-gradient-to-tr from-gold-600 via-gold-400 to-amber-200 flex items-center justify-center shadow-lg shadow-gold-500/20 text-obsidian-950 mb-4">
            <Lock className="w-8 h-8 stroke-[2.5]" />
          </div>
          <h2 className="text-xl font-extrabold text-white tracking-tight">
            Aura<span className="text-gold-400">Vault</span> Verrouillé
          </h2>
          <p className="text-xs text-slate-400 mt-1.5 leading-relaxed">
            Vos données financières locales sont protégées par chiffrement PBKDF2-SHA256.
            Saisissez votre mot de passe maître ou code PIN pour déverrouiller la session.
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-slate-300 mb-1.5">
              Mot de passe maître / Code PIN
            </label>
            <div className="relative">
              <KeyRound className="w-4 h-4 text-slate-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="password"
                autoFocus
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••••••"
                className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl pl-10 pr-4 py-3 text-sm text-white font-mono outline-none focus:border-gold-400 transition"
              />
            </div>
          </div>

          {error && (
            <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
              <span>{error}</span>
            </div>
          )}

          <button
            type="submit"
            disabled={submitting || !password.trim()}
            className="w-full py-3 rounded-xl bg-gradient-to-r from-gold-500 to-gold-400 hover:from-gold-400 hover:to-amber-300 text-obsidian-950 font-bold text-xs flex items-center justify-center gap-2 shadow-lg shadow-gold-500/20 transition disabled:opacity-50"
          >
            <ShieldCheck className="w-4 h-4" />
            <span>{submitting ? 'Vérification...' : 'Déverrouiller le Coffre'}</span>
          </button>
        </form>
      </div>
    </div>
  );
};

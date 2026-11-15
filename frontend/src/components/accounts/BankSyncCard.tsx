import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useBudget } from '../../context/BudgetContext';
import { useConfirm } from '../common/ConfirmDialog';
import { api } from '../../services/api';
import { BankConfig, BankConnection, BankInstitution, BankSyncProgress } from '../../types';
import { Building2, ExternalLink, KeyRound, Link2, RefreshCw, Search, Settings2, Unlink } from 'lucide-react';

const inputClass =
  'w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-xs text-white outline-none focus:border-gold-400';

const COUNTRIES = [
  ['FR', 'France'],
  ['BE', 'Belgique'],
  ['DE', 'Allemagne'],
  ['ES', 'Espagne'],
  ['IT', 'Italie'],
  ['NL', 'Pays-Bas'],
  ['PT', 'Portugal'],
  ['LU', 'Luxembourg'],
  ['FI', 'Finlande'],
];

const STATUS_STYLE: Record<string, { label: string; cls: string }> = {
  active: { label: 'ACTIVE', cls: 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30' },
  pending: { label: 'EN ATTENTE', cls: 'bg-amber-500/10 text-amber-300 border-amber-500/30' },
  expired: { label: 'CONSENTEMENT EXPIRÉ', cls: 'bg-rose-500/10 text-rose-300 border-rose-500/30' },
  error: { label: 'ERREUR', cls: 'bg-rose-500/10 text-rose-300 border-rose-500/30' },
};

const formatDateTime = (iso: string | null) =>
  iso ? new Date(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' }) : '—';

interface Props {
  onChanged: () => Promise<void>;
}

const PHASE_LABEL: Record<BankSyncProgress['phase'], string> = {
  fetching: 'Récupération des opérations auprès de la banque…',
  classifying: 'Classement des opérations',
  saving: 'Enregistrement…',
  finished: 'Terminé',
};

const SyncProgressBar: React.FC<{ p: BankSyncProgress }> = ({ p }) => {
  const pct = p.phase === 'classifying' && p.total > 0 ? Math.round((p.done / p.total) * 100) : null;
  return (
    <div className="mt-2" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct ?? undefined}>
      <div className="flex justify-between text-[11px] text-slate-400 mb-1">
        <span>{PHASE_LABEL[p.phase]}</span>
        {pct !== null && (
          <span className="font-mono">
            {p.done}/{p.total}
          </span>
        )}
      </div>
      <div className="w-full h-1.5 rounded-full bg-obsidian-800 overflow-hidden">
        {pct !== null ? (
          <div className="h-full bg-gold-400 rounded-full transition-all duration-500" style={{ width: `${pct}%` }} />
        ) : (
          <div className="h-full w-1/3 bg-gold-400/70 rounded-full animate-pulse" />
        )}
      </div>
    </div>
  );
};

export const BankSyncCard: React.FC<Props> = ({ onChanged }) => {
  const { showNotification } = useBudget();
  const confirm = useConfirm();

  const [config, setConfig] = useState<BankConfig | null>(null);
  const [connections, setConnections] = useState<BankConnection[]>([]);
  const [showSetup, setShowSetup] = useState(false);
  const [busy, setBusy] = useState(false);

  // Configuration
  const [appId, setAppId] = useState('');
  const [privateKey, setPrivateKey] = useState('');
  const [redirectUrl, setRedirectUrl] = useState('');

  // Choix de la banque
  const [country, setCountry] = useState('FR');
  const [institutions, setInstitutions] = useState<BankInstitution[]>([]);
  const [search, setSearch] = useState('');
  const [pendingAuthUrl, setPendingAuthUrl] = useState<string | null>(null);
  const pollRef = useRef<number | null>(null);

  // Avancement des synchronisations d'arrière-plan
  const [progress, setProgress] = useState<Record<number, BankSyncProgress>>({});
  const watched = useRef<Set<number>>(new Set());
  const progressTimer = useRef<number | null>(null);

  const stopProgressPolling = () => {
    if (progressTimer.current) window.clearInterval(progressTimer.current);
    progressTimer.current = null;
  };

  const pollProgress = useCallback(async () => {
    let list: BankSyncProgress[];
    try {
      list = await api.getBankSyncProgress();
    } catch {
      return; // réessai au prochain intervalle
    }
    setProgress(Object.fromEntries(list.map((p) => [p.connection_id, p])));
    let finishedAny = false;
    for (const p of list) {
      if (!watched.current.has(p.connection_id) || p.status === 'running') continue;
      watched.current.delete(p.connection_id);
      finishedAny = true;
      const name = connectionsRef.current.find((c) => c.id === p.connection_id)?.aspsp_name ?? 'Banque';
      if (p.status === 'done' && p.result) {
        const r = p.result;
        showNotification(
          `${name} : ${r.imported_count} nouvelle(s) opération(s)` +
            (r.matched_count ? `, ${r.matched_count} rapprochée(s) avec vos saisies` : ''),
          'success',
        );
      } else if (p.status === 'error') {
        showNotification(`${name} : ${p.error ?? 'synchronisation impossible'}`, 'error');
      }
    }
    if (finishedAny) {
      await loadConnections().catch(() => undefined);
      await onChanged();
    }
    if (watched.current.size === 0) stopProgressPolling();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [showNotification, onChanged]);

  const watchSync = useCallback(
    (connectionId: number) => {
      watched.current.add(connectionId);
      if (!progressTimer.current) progressTimer.current = window.setInterval(pollProgress, 1000);
      void pollProgress();
    },
    [pollProgress],
  );

  const connectionsRef = useRef<BankConnection[]>([]);
  const loadConnections = useCallback(async () => {
    const list = await api.getBankConnections();
    connectionsRef.current = list;
    setConnections(list);
    return list;
  }, []);

  useEffect(() => {
    api
      .getBankConfig()
      .then((cfg) => {
        setConfig(cfg);
        setAppId(cfg.app_id || '');
        setRedirectUrl(cfg.redirect_url);
        setShowSetup(!cfg.configured);
      })
      .catch(() => undefined);
    loadConnections().catch(() => undefined);
    // Reprend le suivi d'une synchronisation déjà en cours (ex. juste après la connexion d'une banque)
    api
      .getBankSyncProgress()
      .then((list) => list.filter((p) => p.status === 'running').forEach((p) => watchSync(p.connection_id)))
      .catch(() => undefined);
    return () => {
      if (pollRef.current) window.clearInterval(pollRef.current);
      stopProgressPolling();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loadConnections]);

  const filtered = useMemo(
    () => institutions.filter((i) => i.name.toLowerCase().includes(search.trim().toLowerCase())).slice(0, 40),
    [institutions, search],
  );

  const handleKeyFile = async (file: File) => {
    setPrivateKey((await file.text()).trim());
  };

  const saveConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setBusy(true);
      const cfg = await api.updateBankConfig({
        app_id: appId.trim(),
        redirect_url: redirectUrl.trim(),
        ...(privateKey.trim() ? { private_key: privateKey.trim() } : {}),
      });
      setConfig(cfg);
      setPrivateKey('');
      setShowSetup(!cfg.configured);
      showNotification(cfg.configured ? 'Synchronisation bancaire configurée' : 'Configuration incomplète', cfg.configured ? 'success' : 'info');
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Configuration invalide', 'error');
    } finally {
      setBusy(false);
    }
  };

  const loadInstitutions = async () => {
    try {
      setBusy(true);
      setInstitutions(await api.getBankInstitutions(country));
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Impossible de charger les banques', 'error');
    } finally {
      setBusy(false);
    }
  };

  // Après l'ouverture de la page de la banque, on surveille le retour (max. 10 min)
  const watchConnection = (connectionId: number) => {
    if (pollRef.current) window.clearInterval(pollRef.current);
    const startedAt = Date.now();
    pollRef.current = window.setInterval(async () => {
      try {
        const list = await loadConnections();
        const conn = list.find((c) => c.id === connectionId);
        const done = !conn || conn.status !== 'pending';
        if (done || Date.now() - startedAt > 10 * 60 * 1000) {
          if (pollRef.current) window.clearInterval(pollRef.current);
          pollRef.current = null;
          setPendingAuthUrl(null);
          if (conn?.status === 'active') {
            showNotification(`${conn.aspsp_name} connectée : import des opérations en cours…`, 'success');
            watchSync(conn.id);
            await onChanged();
          } else if (conn?.status === 'error') {
            showNotification(conn.last_error || 'Connexion bancaire refusée', 'error');
          }
        }
      } catch {
        // réessai au prochain intervalle
      }
    }, 3000);
  };

  const connect = async (bankName: string, bankCountry: string) => {
    try {
      setBusy(true);
      const res = await api.connectBank(bankName, bankCountry);
      setPendingAuthUrl(res.auth_url);
      showNotification(
        res.opened_in_browser
          ? 'Authentifiez-vous auprès de votre banque dans le navigateur qui vient de s’ouvrir.'
          : 'Ouvrez le lien d’autorisation pour vous authentifier auprès de votre banque.',
        'info',
      );
      await loadConnections();
      watchConnection(res.connection_id);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Connexion impossible', 'error');
    } finally {
      setBusy(false);
    }
  };

  // La synchronisation tourne en arrière-plan : l'interface reste utilisable pendant l'import
  const sync = async (conn: BankConnection) => {
    try {
      const started = await api.startBankSync(conn.id);
      setProgress((prev) => ({ ...prev, [conn.id]: started }));
      watchSync(conn.id);
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Synchronisation impossible', 'error');
      await loadConnections().catch(() => undefined);
    }
  };

  const disconnect = async (conn: BankConnection) => {
    const ok = await confirm({
      title: `Déconnecter ${conn.aspsp_name} ?`,
      message: 'Les comptes et l’historique des opérations sont conservés.',
      confirmLabel: 'Déconnecter',
      danger: true,
    });
    if (!ok) return;
    try {
      setBusy(true);
      await api.disconnectBank(conn.id);
      showNotification(`${conn.aspsp_name} déconnectée`, 'info');
      await loadConnections();
      await onChanged();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Déconnexion impossible', 'error');
    } finally {
      setBusy(false);
    }
  };

  if (!config) return null;

  return (
    <div className="bg-obsidian-900 rounded-2xl p-6 border border-obsidian-800 shadow-xl">
      <div className="flex items-start justify-between gap-3 mb-4">
        <div>
          <h3 className="font-bold text-base text-white flex items-center gap-2">
            <Building2 className="w-4 h-4 text-gold-400" /> Synchronisation bancaire automatique
          </h3>
          <p className="text-slate-500 mt-1">
            Open Banking DSP2 via Enable Banking : vous vous authentifiez directement chez votre banque, Aura Money ne
            voit jamais vos identifiants. Accès en lecture seule, consentement renouvelable tous les 90 jours.
          </p>
        </div>
        {config.configured && (
          <button
            onClick={() => setShowSetup(!showSetup)}
            title="Configuration Enable Banking"
            className="p-2 rounded-lg bg-obsidian-850 text-slate-400 hover:text-white shrink-0"
          >
            <Settings2 className="w-4 h-4" />
          </button>
        )}
      </div>

      {showSetup && (
        <form onSubmit={saveConfig} className="space-y-3 p-4 rounded-xl bg-obsidian-950 border border-obsidian-800 mb-5">
          <ol className="list-decimal list-inside text-slate-400 space-y-1">
            <li>
              Créez un compte gratuit sur{' '}
              <a href="https://enablebanking.com/" target="_blank" rel="noopener noreferrer" className="text-gold-300 underline">
                enablebanking.com
              </a>{' '}
              puis une application en mode <strong>Restricted production</strong> (usage personnel, vos propres comptes).
            </li>
            <li>
              Déclarez l'URL de redirection : <code className="text-gold-300 font-mono">{redirectUrl || config.default_redirect_url}</code>
            </li>
            <li>Téléchargez la clé privée (.pem) générée et collez ci-dessous l'identifiant de l'application.</li>
          </ol>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="text-slate-300 block mb-1 font-semibold">Identifiant d'application (Application ID)</label>
              <input value={appId} onChange={(e) => setAppId(e.target.value)} placeholder="xxxxxxxx-xxxx-…" className={`${inputClass} font-mono`} />
            </div>
            <div>
              <label className="text-slate-300 block mb-1 font-semibold">URL de redirection</label>
              <input value={redirectUrl} onChange={(e) => setRedirectUrl(e.target.value)} className={`${inputClass} font-mono`} />
            </div>
          </div>
          <div>
            <label className="text-slate-300 block mb-1 font-semibold flex items-center gap-1.5">
              <KeyRound className="w-3.5 h-3.5" /> Clé privée
              {config.has_private_key && <span className="text-emerald-400 font-normal">(enregistrée — laisser vide pour la conserver)</span>}
            </label>
            <input
              type="file"
              accept=".pem,.key,.txt"
              onChange={(e) => e.target.files?.[0] && handleKeyFile(e.target.files[0])}
              className="text-slate-400 mb-2"
            />
            <textarea
              value={privateKey}
              onChange={(e) => setPrivateKey(e.target.value)}
              rows={3}
              placeholder="-----BEGIN PRIVATE KEY-----"
              className={`${inputClass} font-mono`}
            />
            <p className="text-slate-500 mt-1">Stockée dans la base chiffrée (SQLCipher), jamais renvoyée à l'interface.</p>
          </div>
          <div className="flex justify-end">
            <button
              type="submit"
              disabled={busy}
              className="px-4 py-2 rounded-xl bg-gradient-to-r from-gold-500 to-gold-400 text-obsidian-950 font-bold disabled:opacity-50"
            >
              Enregistrer la configuration
            </button>
          </div>
        </form>
      )}

      {/* CONNEXIONS EXISTANTES */}
      {connections.length > 0 && (
        <div className="space-y-2 mb-5">
          {connections.map((c) => {
            const st = STATUS_STYLE[c.status] ?? STATUS_STYLE.error;
            return (
              <div key={c.id} className="flex flex-col sm:flex-row sm:items-center gap-3 p-3.5 rounded-xl bg-obsidian-950 border border-obsidian-800">
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-bold text-sm text-white">{c.aspsp_name}</span>
                    <span className={`text-[10px] font-mono px-2 py-0.5 rounded-full border ${st.cls}`}>{st.label}</span>
                  </div>
                  <div className="text-slate-500 mt-0.5">
                    {c.account_ids.length} compte(s) • Dernière synchro : {formatDateTime(c.last_sync_at)} • Consentement
                    jusqu'au {c.valid_until ? new Date(c.valid_until).toLocaleDateString('fr-FR') : '—'}
                  </div>
                  {progress[c.id]?.status === 'running' ? (
                    <SyncProgressBar p={progress[c.id]} />
                  ) : (
                    c.last_error && <div className="text-rose-300 mt-1">{c.last_error}</div>
                  )}
                </div>
                <div className="flex gap-1.5">
                  {c.status === 'active' && (
                    <button
                      onClick={() => sync(c)}
                      disabled={busy || progress[c.id]?.status === 'running'}
                      className="px-3 py-2 rounded-lg bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 text-slate-200 font-bold flex items-center gap-1.5 disabled:opacity-50"
                    >
                      <RefreshCw className={`w-3.5 h-3.5 ${progress[c.id]?.status === 'running' ? 'animate-spin' : ''}`} />
                      {progress[c.id]?.status === 'running' ? 'En cours…' : 'Synchroniser'}
                    </button>
                  )}
                  {(c.status === 'expired' || c.status === 'error') && (
                    <button
                      onClick={() => connect(c.aspsp_name, c.aspsp_country)}
                      disabled={busy}
                      className="px-3 py-2 rounded-lg bg-gold-400/10 border border-gold-400/30 text-gold-300 font-bold flex items-center gap-1.5 disabled:opacity-50"
                    >
                      <Link2 className="w-3.5 h-3.5" /> Reconnecter
                    </button>
                  )}
                  <button
                    onClick={() => disconnect(c)}
                    disabled={busy}
                    title="Déconnecter la banque"
                    className="p-2 rounded-lg bg-obsidian-850 text-slate-400 hover:text-rose-400"
                  >
                    <Unlink className="w-4 h-4" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {pendingAuthUrl && (
        <div className="mb-5 p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-200 flex flex-col sm:flex-row sm:items-center gap-2">
          <span className="flex-1">En attente de votre autorisation auprès de la banque…</span>
          <a
            href={pendingAuthUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="font-bold underline flex items-center gap-1"
          >
            Ouvrir la page de la banque <ExternalLink className="w-3.5 h-3.5" />
          </a>
        </div>
      )}

      {/* NOUVELLE CONNEXION */}
      {config.configured && (
        <div className="space-y-3">
          <div className="flex flex-col sm:flex-row gap-2">
            <select value={country} onChange={(e) => { setCountry(e.target.value); setInstitutions([]); }} className={`${inputClass} sm:w-44`}>
              {COUNTRIES.map(([code, label]) => (
                <option key={code} value={code}>
                  {label}
                </option>
              ))}
            </select>
            <div className="relative flex-1">
              <Search className="w-4 h-4 absolute left-3 top-2.5 text-slate-500" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                onFocus={() => institutions.length === 0 && !busy && loadInstitutions()}
                placeholder="Rechercher votre banque (Crédit Agricole, BNP, Boursorama…)"
                className={`${inputClass} pl-9`}
              />
            </div>
          </div>
          {filtered.length > 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-72 overflow-y-auto pr-1">
              {filtered.map((inst) => (
                <button
                  key={`${inst.country}-${inst.name}`}
                  onClick={() => connect(inst.name, inst.country)}
                  disabled={busy}
                  className="flex items-center gap-3 p-3 rounded-xl bg-obsidian-950 border border-obsidian-800 hover:border-gold-400/50 text-left disabled:opacity-50"
                >
                  {inst.logo ? (
                    <img
                      src={inst.logo}
                      alt=""
                      referrerPolicy="no-referrer"
                      onError={(e) => (e.currentTarget.style.display = 'none')}
                      className="w-7 h-7 rounded bg-white object-contain p-0.5"
                    />
                  ) : (
                    <Building2 className="w-7 h-7 text-slate-500" />
                  )}
                  <span className="font-semibold text-slate-200">{inst.name}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

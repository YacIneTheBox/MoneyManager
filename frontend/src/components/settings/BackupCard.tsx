import React, { useEffect, useRef, useState } from 'react';
import { Download, FileJson, FileSpreadsheet, KeyRound, Lock, ShieldCheck, Upload, Wand2 } from 'lucide-react';
import { api } from '../../services/api';
import { EncryptionKeyInfo } from '../../types';
import { useBudget } from '../../context/BudgetContext';

function triggerBlobDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export const BackupCard: React.FC = () => {
  const { showNotification, refreshAll } = useBudget();
  const [keyInfo, setKeyInfo] = useState<EncryptionKeyInfo | null>(null);
  const [backupPassword, setBackupPassword] = useState('');
  const [restorePassword, setRestorePassword] = useState('');
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api.getEncryptionKeyInfo().then(setKeyInfo).catch(() => {});
  }, []);

  const handleCsvExport = async () => {
    try {
      setBusy(true);
      const blob = await api.exportTransactionsCsv();
      triggerBlobDownload(blob, `aura-money-transactions-${new Date().toISOString().slice(0, 10)}.csv`);
      showNotification('Export CSV téléchargé.', 'success');
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur export CSV', 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleJsonExport = async () => {
    try {
      setBusy(true);
      const data = await api.exportJsonBackup();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      triggerBlobDownload(blob, `aura-money-export-${new Date().toISOString().slice(0, 10)}.json`);
      showNotification('Export JSON téléchargé.', 'success');
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur export JSON', 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleEncryptedExport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (backupPassword.length < 6) {
      showNotification('Choisis un mot de passe d’au moins 6 caractères pour la sauvegarde.', 'error');
      return;
    }
    try {
      setBusy(true);
      const bundle = await api.exportEncryptedBackup(backupPassword);
      const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: 'application/json' });
      triggerBlobDownload(blob, `aura-money-backup-${new Date().toISOString().slice(0, 10)}.aura-backup.json`);
      setBackupPassword('');
      showNotification('Sauvegarde chiffrée AES-256-GCM téléchargée.', 'success');
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de sauvegarde chiffrée', 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleRestoreFile = async (file: File) => {
    if (!restorePassword) {
      showNotification('Saisis d’abord le mot de passe de ta sauvegarde.', 'error');
      return;
    }
    try {
      setBusy(true);
      const text = await file.text();
      const bundle = JSON.parse(text);
      const res = await api.restoreEncryptedBackup(restorePassword, bundle);
      setRestorePassword('');
      await refreshAll();
      showNotification(
        `Restauration terminée : ${res.restored_transactions} opération(s), ${res.restored_accounts} compte(s), ${res.restored_fixed_bills} charge(s).`,
        'success'
      );
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Restauration impossible (mot de passe ou fichier invalide).', 'error');
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = '';
    }
  };

  return (
    <div className="bg-obsidian-900 border border-obsidian-800 rounded-2xl p-6 space-y-5">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h3 className="text-base font-bold text-white flex items-center gap-2">
            <ShieldCheck className="w-5 h-5 text-gold-400" />
            Sauvegarde, Export & Clé de chiffrement
          </h3>
          <p className="text-xs text-slate-400 mt-1">
            Exporte tes opérations ou crée une sauvegarde portable chiffrée (AES-256-GCM) pour ne jamais perdre tes données.
          </p>
        </div>
      </div>

      {keyInfo && (
        <div className="p-3.5 rounded-xl bg-obsidian-950 border border-obsidian-800 space-y-1.5 text-xs">
          <div className="flex items-center justify-between gap-2">
            <span className="font-semibold text-slate-200 flex items-center gap-1.5">
              <KeyRound className="w-3.5 h-3.5 text-gold-400" />
              Chiffrement SQLCipher au repos
            </span>
            <span
              className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                keyInfo.encryption_enabled
                  ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                  : 'bg-amber-500/15 text-amber-300 border border-amber-500/30'
              }`}
            >
              {keyInfo.encryption_enabled ? 'Actif (AES-256)' : 'Désactivé'}
            </span>
          </div>
          {keyInfo.key_file_path && (
            <p className="text-[11px] text-slate-400 break-all">
              Fichier clé : <code className="text-slate-300">{keyInfo.key_file_path}</code>
            </p>
          )}
          {keyInfo.key_fingerprint && (
            <p className="text-[11px] text-slate-500">
              Empreinte SHA-256 : <code className="text-gold-300 font-mono">{keyInfo.key_fingerprint}</code>
            </p>
          )}
        </div>
      )}

      <div className="flex flex-wrap gap-2.5">
        <button
          type="button"
          disabled={busy}
          onClick={() => void handleCsvExport()}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 text-xs font-semibold text-slate-200 transition disabled:opacity-50"
        >
          <FileSpreadsheet className="w-4 h-4 text-emerald-400" />
          Exporter les transactions (CSV)
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => void handleJsonExport()}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 text-xs font-semibold text-slate-200 transition disabled:opacity-50"
        >
          <FileJson className="w-4 h-4 text-sky-400" />
          Exporter en JSON
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={async () => {
            try {
              setBusy(true);
              const res = await api.seedDemoData();
              await refreshAll();
              showNotification(`Jeu de démo chargé (${res.transactions_created} opérations, enveloppes et objectifs).`, 'success');
            } catch (err) {
              showNotification(err instanceof Error ? err.message : 'Erreur chargement démo', 'error');
            } finally {
              setBusy(false);
            }
          }}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 text-xs font-semibold text-gold-400 transition disabled:opacity-50"
        >
          <Wand2 className="w-4 h-4 text-gold-400" />
          Charger un jeu de démo
        </button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2 border-t border-obsidian-800">
        <form onSubmit={handleEncryptedExport} className="space-y-2.5">
          <label className="block text-xs font-semibold text-slate-200 flex items-center gap-1.5">
            <Lock className="w-3.5 h-3.5 text-gold-400" />
            Créer une sauvegarde chiffrée (.aura-backup)
          </label>
          <div className="flex gap-2">
            <input
              type="password"
              value={backupPassword}
              onChange={(e) => setBackupPassword(e.target.value)}
              placeholder="Mot de passe (min. 6 car.)"
              className="flex-1 bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-xs text-slate-100 outline-none focus:border-gold-400"
            />
            <button
              type="submit"
              disabled={busy || backupPassword.length < 6}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-gold-500 hover:bg-gold-400 text-obsidian-950 font-bold text-xs transition disabled:opacity-50"
            >
              <Download className="w-3.5 h-3.5" />
              Sauvegarder
            </button>
          </div>
        </form>

        <div className="space-y-2.5">
          <label className="block text-xs font-semibold text-slate-200 flex items-center gap-1.5">
            <Upload className="w-3.5 h-3.5 text-emerald-400" />
            Restaurer une sauvegarde chiffrée
          </label>
          <div className="flex gap-2">
            <input
              type="password"
              value={restorePassword}
              onChange={(e) => setRestorePassword(e.target.value)}
              placeholder="Mot de passe du fichier"
              className="flex-1 bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-xs text-slate-100 outline-none focus:border-gold-400"
            />
            <input
              ref={fileRef}
              type="file"
              accept=".json,.aura-backup"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) void handleRestoreFile(file);
              }}
            />
            <button
              type="button"
              disabled={busy || !restorePassword}
              onClick={() => fileRef.current?.click()}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 text-slate-200 font-semibold text-xs transition disabled:opacity-50"
            >
              <Upload className="w-3.5 h-3.5" />
              Importer
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};

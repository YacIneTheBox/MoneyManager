import React, { useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, Edit2, Plus, Trash2, Users, X } from 'lucide-react';
import { useBudget } from '../../context/BudgetContext';
import { useConfirm } from '../common/ConfirmDialog';

interface ProfileSwitcherProps {
  compact?: boolean;
}

export const ProfileSwitcher: React.FC<ProfileSwitcherProps> = ({ compact = false }) => {
  const {
    profiles,
    activeProfile,
    switchProfile,
    createNewProfile,
    renameExistingProfile,
    deleteExistingProfile,
  } = useBudget();
  const confirm = useConfirm();

  const [open, setOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const [newName, setNewName] = useState('');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingName, setEditingName] = useState('');
  const [busy, setBusy] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
        setCreating(false);
        setEditingId(null);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false);
        setCreating(false);
        setEditingId(null);
      }
    };
    document.addEventListener('mousedown', onOutside);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onOutside);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const currentName = activeProfile?.name ?? 'Profil 1';
  const initial = currentName.trim().slice(0, 1).toUpperCase() || 'P';

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim() || busy) return;
    setBusy(true);
    const ok = await createNewProfile(newName);
    setBusy(false);
    if (ok) {
      setNewName('');
      setCreating(false);
      setOpen(false);
    }
  };

  const handleRename = async (e: React.FormEvent, profileId: string) => {
    e.preventDefault();
    if (!editingName.trim() || busy) return;
    setBusy(true);
    const ok = await renameExistingProfile(profileId, editingName);
    setBusy(false);
    if (ok) {
      setEditingId(null);
      setEditingName('');
    }
  };

  const handleDelete = async (profileId: string, name: string) => {
    const accepted = await confirm({
      title: `Supprimer « ${name} » ?`,
      message:
        'Toutes les données de ce profil (comptes, opérations, charges, bilans) seront définitivement supprimées. Les autres profils ne sont pas affectés.',
      confirmLabel: 'Supprimer',
      cancelLabel: 'Annuler',
      danger: true,
    });
    if (!accepted) return;
    setBusy(true);
    await deleteExistingProfile(profileId);
    setBusy(false);
  };

  const handleSwitch = async (profileId: string) => {
    if (busy) return;
    setOpen(false);
    setCreating(false);
    setEditingId(null);
    await switchProfile(profileId);
  };

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-haspopup="listbox"
        title="Changer de profil ou en créer un nouveau"
        className={
          compact
            ? 'min-h-[38px] max-w-[160px] px-2.5 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-800 flex items-center gap-2 text-xs font-semibold text-white'
            : 'w-full min-h-[44px] px-3 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-800 flex items-center justify-between gap-2 text-left'
        }
      >
        <span className="flex items-center gap-2 min-w-0">
          <span className="w-6 h-6 rounded-lg bg-emerald-500/20 text-emerald-400 text-[11px] font-extrabold flex items-center justify-center shrink-0">
            {initial}
          </span>
          <span className="min-w-0">
            <span className="block text-xs font-bold text-white truncate">{currentName}</span>
            {!compact && (
              <span className="block text-[10px] text-slate-400 truncate">
                {profiles.length > 1 ? `${profiles.length} profils isolés` : 'Profil indépendant'}
              </span>
            )}
          </span>
        </span>
        <ChevronDown
          className={`w-3.5 h-3.5 text-slate-400 shrink-0 transition-transform ${open ? 'rotate-180' : ''}`}
        />
      </button>

      {open && (
        <div
          role="listbox"
          aria-label="Profils Aura Money"
          className={`absolute z-50 mt-2 rounded-xl bg-obsidian-900 border border-obsidian-800 shadow-2xl p-2 space-y-1.5 animate-toast-in ${
            compact ? 'right-0 w-72' : 'left-0 right-0 min-w-[240px]'
          }`}
        >
          <div className="px-2 py-1 flex items-center justify-between text-[11px] font-semibold text-slate-400">
            <span className="inline-flex items-center gap-1.5">
              <Users className="w-3.5 h-3.5 text-emerald-400" />
              Mes profils
            </span>
            <span>Bases séparées</span>
          </div>

          <div className="max-h-56 overflow-y-auto space-y-1">
            {profiles.map((prof) => {
              const isActive = prof.id === activeProfile?.id;
              const isEditing = editingId === prof.id;

              if (isEditing) {
                return (
                  <form
                    key={prof.id}
                    onSubmit={(e) => void handleRename(e, prof.id)}
                    className="flex items-center gap-1 p-1 rounded-lg bg-obsidian-950 border border-emerald-500/40"
                  >
                    <input
                      type="text"
                      autoFocus
                      maxLength={60}
                      value={editingName}
                      onChange={(e) => setEditingName(e.target.value)}
                      className="flex-1 min-w-0 bg-transparent px-2 py-1 text-xs text-white outline-none"
                    />
                    <button
                      type="submit"
                      disabled={busy}
                      aria-label="Enregistrer le nom"
                      className="p-1.5 rounded-lg bg-emerald-500 text-white hover:bg-emerald-600"
                    >
                      <Check className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => setEditingId(null)}
                      aria-label="Annuler"
                      className="p-1.5 rounded-lg text-slate-400 hover:text-white"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  </form>
                );
              }

              return (
                <div
                  key={prof.id}
                  className={`flex items-center gap-1 rounded-lg px-2 py-1.5 ${
                    isActive ? 'bg-emerald-500/15' : 'hover:bg-obsidian-850'
                  }`}
                >
                  <button
                    type="button"
                    role="option"
                    aria-selected={isActive}
                    onClick={() => void handleSwitch(prof.id)}
                    className="flex-1 min-w-0 flex items-center gap-2 text-left py-0.5"
                  >
                    <span
                      className={`w-6 h-6 rounded-md text-[11px] font-bold flex items-center justify-center shrink-0 ${
                        isActive ? 'bg-emerald-500 text-white' : 'bg-obsidian-800 text-slate-300'
                      }`}
                    >
                      {prof.name.trim().slice(0, 1).toUpperCase() || 'P'}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span
                        className={`block text-xs font-semibold truncate ${
                          isActive ? 'text-emerald-400' : 'text-white'
                        }`}
                      >
                        {prof.name}
                      </span>
                      {prof.is_default && (
                        <span className="block text-[10px] text-slate-400">Principal</span>
                      )}
                    </span>
                    {isActive && <Check className="w-3.5 h-3.5 text-emerald-400 shrink-0" />}
                  </button>

                  <button
                    type="button"
                    onClick={() => {
                      setEditingId(prof.id);
                      setEditingName(prof.name);
                    }}
                    title="Renommer ce profil"
                    aria-label={`Renommer ${prof.name}`}
                    className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-obsidian-800"
                  >
                    <Edit2 className="w-3 h-3" />
                  </button>
                  {!prof.is_default && (
                    <button
                      type="button"
                      onClick={() => void handleDelete(prof.id, prof.name)}
                      title="Supprimer ce profil"
                      aria-label={`Supprimer ${prof.name}`}
                      className="p-1.5 rounded-lg text-slate-400 hover:text-rose-400 hover:bg-rose-500/10"
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  )}
                </div>
              );
            })}
          </div>

          <div className="pt-1.5 border-t border-obsidian-800">
            {creating ? (
              <form onSubmit={(e) => void handleCreate(e)} className="space-y-1.5">
                <input
                  type="text"
                  autoFocus
                  maxLength={60}
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  placeholder="Ex. Profil Pro, Colocation…"
                  className="w-full min-h-[36px] px-2.5 rounded-lg bg-obsidian-950 border border-obsidian-800 focus:border-emerald-500 text-xs text-white outline-none"
                />
                <div className="flex items-center gap-1.5">
                  <button
                    type="submit"
                    disabled={busy || !newName.trim()}
                    className="btn-ink flex-1 min-h-[34px] rounded-lg bg-emerald-500 hover:bg-emerald-600 disabled:opacity-50 text-white text-xs font-bold"
                  >
                    {busy ? 'Création…' : 'Créer le profil'}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setCreating(false);
                      setNewName('');
                    }}
                    className="min-h-[34px] px-2.5 rounded-lg bg-obsidian-850 text-slate-300 text-xs font-semibold hover:text-white"
                  >
                    Annuler
                  </button>
                </div>
              </form>
            ) : (
              <button
                type="button"
                onClick={() => setCreating(true)}
                className="w-full min-h-[36px] px-2.5 rounded-lg text-xs font-bold text-emerald-400 hover:bg-emerald-500/10 flex items-center justify-center gap-1.5"
              >
                <Plus className="w-3.5 h-3.5" />
                Nouveau profil indépendant
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
};

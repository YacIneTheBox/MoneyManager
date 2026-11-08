import React, { useState } from 'react';
import { useBudget } from '../../context/BudgetContext';
import { api } from '../../services/api';
import { CalendarEvent } from '../../types';
import {
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Plus,
  Trash2,
  Sparkles,
  Edit2,
  Check,
  X,
  FileCode,
} from 'lucide-react';

const MONTH_NAMES = [
  'Janvier',
  'Février',
  'Mars',
  'Avril',
  'Mai',
  'Juin',
  'Juillet',
  'Août',
  'Septembre',
  'Octobre',
  'Novembre',
  'Décembre',
];

const DAY_NAMES = ['Lun', 'Mar', 'Mer', 'Jeu', 'Ven', 'Sam', 'Dim'];

export const CalendarTab: React.FC = () => {
  const { calendarEvents, syncBudget, showNotification } = useBudget();

  const [currentYear, setCurrentYear] = useState(() => new Date().getFullYear());
  const [currentMonth, setCurrentMonth] = useState(() => new Date().getMonth() + 1); // 1-12

  // Nouvel événement
  const [newTitle, setNewTitle] = useState('');
  const [newDate, setNewDate] = useState(() => new Date().toISOString().split('T')[0]);
  const [newCost, setNewCost] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Édition de coût
  const [editingCostId, setEditingCostId] = useState<number | null>(null);
  const [editCostVal, setEditCostVal] = useState('');

  const prevMonth = () => {
    if (currentMonth === 1) {
      setCurrentMonth(12);
      setCurrentYear((y) => y - 1);
    } else {
      setCurrentMonth((m) => m - 1);
    }
  };

  const nextMonth = () => {
    if (currentMonth === 12) {
      setCurrentMonth(1);
      setCurrentYear((y) => y + 1);
    } else {
      setCurrentMonth((m) => m + 1);
    }
  };

  const handleCreateEvent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTitle.trim()) return;

    try {
      setIsSubmitting(true);
      const costVal = newCost ? parseFloat(newCost) : undefined;
      const res = await api.createCalendarEvent(newTitle.trim(), newDate, costVal);
      showNotification(
        `Événement ajouté : ${res.title} (Coût estimé : ${res.estimated_cost.toFixed(2)} €)`,
        'success'
      );
      setNewTitle('');
      setNewCost('');
      await syncBudget();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : "Erreur d'ajout d'événement", 'error');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleDeleteEvent = async (id: number) => {
    try {
      await api.deleteCalendarEvent(id);
      showNotification('Événement retiré du calendrier', 'info');
      await syncBudget();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur de suppression', 'error');
    }
  };

  const handleSaveCost = async (ev: CalendarEvent) => {
    const val = parseFloat(editCostVal);
    if (isNaN(val) || val < 0) {
      showNotification('Montant invalide', 'error');
      return;
    }
    try {
      await api.updateEventCost(ev.title, val);
      showNotification('Coût mis à jour et synchronisé avec le calendrier .ics', 'success');
      setEditingCostId(null);
      await syncBudget();
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Erreur', 'error');
    }
  };

  // Calcul des jours du mois pour la grille
  const daysInMonth = new Date(currentYear, currentMonth, 0).getDate();
  const firstDayWeekday = (new Date(currentYear, currentMonth - 1, 1).getDay() + 6) % 7; // Lundi = 0

  const eventsByDate = calendarEvents.reduce<Record<string, CalendarEvent[]>>((acc, ev) => {
    if (!acc[ev.date]) acc[ev.date] = [];
    acc[ev.date].push(ev);
    return acc;
  }, {});

  return (
    <div className="space-y-6">
      {/* HEADER CALENDRIER & CONTRÔLES MOIS */}
      <div className="bg-obsidian-900 rounded-2xl p-4 sm:p-5 border border-obsidian-800 flex flex-col sm:flex-row items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-gold-400/10 border border-gold-400/20 text-gold-400 flex items-center justify-center">
            <CalendarDays className="w-5 h-5" />
          </div>
          <div>
            <h3 className="font-bold text-base text-white">
              {MONTH_NAMES[currentMonth - 1]} {currentYear}
            </h3>
            <p className="text-xs text-slate-400 flex items-center gap-1.5 mt-0.5">
              <FileCode className="w-3.5 h-3.5 text-gold-400" />
              Synchronisation bidirectionnelle active avec <span className="font-mono text-slate-300">my_calendar.ics</span>
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={prevMonth}
            className="p-2 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 text-slate-300 hover:text-white transition"
          >
            <ChevronLeft className="w-4 h-4" />
          </button>
          <button
            onClick={() => {
              setCurrentYear(new Date().getFullYear());
              setCurrentMonth(new Date().getMonth() + 1);
            }}
            className="px-3.5 py-1.5 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 text-xs text-slate-300 hover:text-gold-400 transition"
          >
            Aujourd'hui
          </button>
          <button
            onClick={nextMonth}
            className="p-2 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 text-slate-300 hover:text-white transition"
          >
            <ChevronRight className="w-4 h-4" />
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* GRILLE DU MOIS */}
        <div className="lg:col-span-8 bg-obsidian-900 rounded-2xl p-5 border border-obsidian-800 shadow-xl">
          <div className="grid grid-cols-7 gap-1 text-center font-mono text-[11px] font-bold text-slate-400 mb-2">
            {DAY_NAMES.map((d) => (
              <div key={d} className="py-1">
                {d}
              </div>
            ))}
          </div>

          <div className="grid grid-cols-7 gap-1.5">
            {/* Cellules vides avant le 1er du mois */}
            {Array.from({ length: firstDayWeekday }).map((_, idx) => (
              <div
                key={`empty-${idx}`}
                className="h-20 sm:h-24 rounded-xl bg-obsidian-950/20 border border-transparent"
              />
            ))}

            {/* Jours du mois */}
            {Array.from({ length: daysInMonth }).map((_, idx) => {
              const day = idx + 1;
              const dateStr = `${currentYear}-${String(currentMonth).padStart(2, '0')}-${String(
                day
              ).padStart(2, '0')}`;
              const dayEvents = eventsByDate[dateStr] || [];
              const isToday =
                new Date().toISOString().split('T')[0] === dateStr;

              return (
                <div
                  key={dateStr}
                  className={`h-20 sm:h-24 p-1.5 rounded-xl border flex flex-col justify-between transition overflow-hidden ${
                    isToday
                      ? 'bg-obsidian-850 border-gold-400/40 shadow-gold-subtle'
                      : 'bg-obsidian-950/60 border-obsidian-800/80 hover:border-obsidian-700'
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span
                      className={`text-[11px] font-mono font-bold ${
                        isToday ? 'text-gold-400' : 'text-slate-400'
                      }`}
                    >
                      {day}
                    </span>
                    {dayEvents.length > 0 && (
                      <span className="w-1.5 h-1.5 rounded-full bg-gold-400" />
                    )}
                  </div>

                  <div className="space-y-1 overflow-y-auto no-scrollbar">
                    {dayEvents.map((ev) => (
                      <div
                        key={ev.id}
                        title={`${ev.title} (~${ev.estimated_cost}€)`}
                        className="text-[9px] px-1 py-0.5 rounded bg-obsidian-800 text-slate-200 truncate border border-obsidian-750 flex items-center justify-between"
                      >
                        <span className="truncate">{ev.title}</span>
                        {ev.estimated_cost > 0 && (
                          <span className="font-mono text-gold-400 ml-1 shrink-0">
                            {Math.round(ev.estimated_cost)}€
                          </span>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* COLONNE DE DROITE : AJOUT & LISTE DES ÉVÉNEMENTS */}
        <div className="lg:col-span-4 space-y-6">
          {/* Formulaire Nouvel Événement */}
          <div className="bg-obsidian-900 rounded-2xl p-5 border border-obsidian-800 space-y-3">
            <h4 className="font-bold text-xs uppercase tracking-wider text-slate-400 font-mono flex items-center gap-2">
              <Plus className="w-3.5 h-3.5 text-gold-400" />
              Ajouter une sortie / événement
            </h4>

            <form onSubmit={handleCreateEvent} className="space-y-3 text-xs">
              <div>
                <label className="text-slate-300 block mb-1">Titre de la sortie</label>
                <input
                  type="text"
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  placeholder="Ex: Soirée Bowling, Dîner Maxime..."
                  className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3 py-2 text-white outline-none focus:border-gold-400"
                />
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="text-slate-300 block mb-1">Date</label>
                  <input
                    type="date"
                    value={newDate}
                    onChange={(e) => setNewDate(e.target.value)}
                    className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-2 py-2 text-white font-mono outline-none focus:border-gold-400"
                  />
                </div>
                <div>
                  <label className="text-slate-300 block mb-1">Coût estimé (€)</label>
                  <input
                    type="number"
                    step="0.01"
                    value={newCost}
                    onChange={(e) => setNewCost(e.target.value)}
                    placeholder="Auto (IA)"
                    className="w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-2 py-2 text-white font-mono outline-none focus:border-gold-400 placeholder:text-slate-600"
                  />
                </div>
              </div>

              <button
                type="submit"
                disabled={isSubmitting || !newTitle.trim()}
                className="w-full py-2.5 rounded-xl bg-gold-400 hover:bg-gold-300 text-obsidian-950 font-bold text-xs flex items-center justify-center gap-2 transition disabled:opacity-50"
              >
                <Sparkles className="w-3.5 h-3.5" />
                <span>{isSubmitting ? 'Estimation IA...' : 'Planifier & Estimer'}</span>
              </button>
            </form>
          </div>

          {/* Liste détaillée des événements du mois */}
          <div className="bg-obsidian-900 rounded-2xl p-5 border border-obsidian-800 space-y-3">
            <h4 className="font-bold text-xs uppercase tracking-wider text-slate-400 font-mono">
              Événements de {MONTH_NAMES[currentMonth - 1]} ({calendarEvents.length})
            </h4>

            <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
              {calendarEvents.map((ev) => {
                const isEditing = editingCostId === ev.id;
                return (
                  <div
                    key={ev.id}
                    className="p-3 rounded-xl bg-obsidian-850/60 border border-obsidian-800 text-xs flex items-center justify-between gap-2"
                  >
                    <div>
                      <span className="font-semibold text-slate-200 block">{ev.title}</span>
                      <span className="text-[10px] text-slate-400 font-mono">{ev.date}</span>
                    </div>

                    <div className="flex items-center gap-2">
                      {isEditing ? (
                        <div className="flex items-center gap-1">
                          <input
                            type="number"
                            step="0.01"
                            value={editCostVal}
                            onChange={(e) => setEditCostVal(e.target.value)}
                            className="w-16 bg-obsidian-950 border border-gold-400 rounded px-1.5 py-0.5 text-xs text-right font-mono"
                          />
                          <button
                            onClick={() => handleSaveCost(ev)}
                            className="p-1 rounded bg-emerald-950 text-emerald-400"
                          >
                            <Check className="w-3 h-3" />
                          </button>
                          <button
                            onClick={() => setEditingCostId(null)}
                            className="p-1 rounded bg-obsidian-800 text-slate-400"
                          >
                            <X className="w-3 h-3" />
                          </button>
                        </div>
                      ) : (
                        <div className="text-right">
                          <span
                            onClick={() => {
                              setEditingCostId(ev.id);
                              setEditCostVal(ev.estimated_cost.toString());
                            }}
                            className="font-mono font-bold text-gold-400 cursor-pointer hover:underline block"
                            title="Cliquer pour modifier"
                          >
                            {ev.estimated_cost.toFixed(2)} €
                          </span>
                        </div>
                      )}

                      <button
                        onClick={() => handleDeleteEvent(ev.id)}
                        className="p-1.5 rounded text-slate-500 hover:text-rose-400 hover:bg-rose-950/30 transition"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                );
              })}

              {calendarEvents.length === 0 && (
                <p className="text-xs text-slate-500 text-center py-4">
                  Aucun événement planifié ce mois-ci.
                </p>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

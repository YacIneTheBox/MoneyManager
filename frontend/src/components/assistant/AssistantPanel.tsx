import React, { useEffect, useRef, useState } from 'react';
import { ArrowUp, Bot, Loader2, MessageCircleQuestion, Sparkles, X } from 'lucide-react';
import { api } from '../../services/api';
import { AssistantAnswer } from '../../types';
import { useBudget } from '../../context/BudgetContext';
import { OPEN_ASSISTANT_EVENT } from './assistantEvents';

const STARTERS = [
  'Combien il me reste ?',
  "Combien je peux dépenser aujourd'hui ?",
  "Combien j'ai dépensé ce mois-ci ?",
  'Combien en restos cette semaine ?',
  "Combien j'aurai à la fin du mois à ce rythme ?",
  "Est-ce que je peux m'acheter une veste à 90 € ?",
];

const VERDICT_STYLE: Record<string, string> = {
  comfortable: 'text-emerald-300',
  tight: 'text-amber-300',
  danger: 'text-rose-300',
};

interface Exchange {
  id: number;
  question: string;
  answer?: AssistantAnswer;
  error?: string;
}

const fmtValue = (a: AssistantAnswer) =>
  a.value === null
    ? null
    : `${a.value.toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €`;

const AnswerCard: React.FC<{ a: AssistantAnswer; onAsk: (q: string) => void }> = ({ a, onAsk }) => {
  const value = fmtValue(a);
  const negative = a.value !== null && a.value < 0;
  return (
    <div className="bg-obsidian-850 border border-obsidian-750 rounded-2xl rounded-tl-md p-4">
      {a.source !== 'none' && (
        <div className="flex items-center gap-1.5 text-[10px] text-slate-500 mb-1.5">
          <span className="truncate">{a.understood}</span>
          {a.source === 'ai' && (
            <span
              className="shrink-0 px-1.5 py-0.5 rounded bg-gold-400/10 border border-gold-400/20 text-gold-300 font-semibold"
              title="Question comprise par l'IA : vérifie l'interprétation ci-contre"
            >
              IA
            </span>
          )}
        </div>
      )}
      {value && (
        <div className="mb-1 flex items-baseline gap-1.5 flex-wrap">
          <span className={`text-3xl font-black tracking-tight ${negative ? 'text-rose-400' : 'text-white'}`}>{value}</span>
          {a.value_suffix && <span className="text-xs text-slate-400">{a.value_suffix.trim()}</span>}
        </div>
      )}
      <p className={`text-sm leading-relaxed ${a.verdict ? VERDICT_STYLE[a.verdict] : 'text-slate-200'}`}>{a.answer}</p>
      {a.details.length > 0 && (
        <ul className="mt-2.5 space-y-1 text-xs text-slate-400 list-disc pl-4">
          {a.details.map((d) => (
            <li key={d}>{d}</li>
          ))}
        </ul>
      )}
      {a.suggestions.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {a.suggestions.map((s) => (
            <button
              key={s}
              onClick={() => onAsk(s)}
              className="text-xs px-2.5 py-1.5 rounded-lg bg-obsidian-900 border border-obsidian-700 text-slate-300 hover:border-gold-400/40 hover:text-gold-200 text-left"
            >
              {s}
            </button>
          ))}
        </div>
      )}
    </div>
  );
};

/** Volet « Demander à Aura » : questions en langage naturel, réponses calculées par le moteur. */
export const AssistantPanel: React.FC = () => {
  const { transactions } = useBudget();
  const [open, setOpen] = useState(false);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState<Exchange[]>([]);
  const seq = useRef(0);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setOpen((o) => !o);
      } else if (e.key === 'Escape') {
        setOpen(false);
      }
    };
    const onOpen = () => setOpen(true);
    window.addEventListener('keydown', onKey);
    window.addEventListener(OPEN_ASSISTANT_EVENT, onOpen);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener(OPEN_ASSISTANT_EVENT, onOpen);
    };
  }, []);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [history, busy]);

  const ask = async (question: string) => {
    const q = question.trim();
    if (!q || busy) return;
    const id = ++seq.current;
    setInput('');
    setHistory((h) => [...h, { id, question: q }]);
    setBusy(true);
    try {
      const answer = await api.askAssistant(q);
      setHistory((h) => h.map((x) => (x.id === id ? { ...x, answer } : x)));
    } catch (err) {
      const error = err instanceof Error ? err.message : 'Impossible de répondre pour le moment.';
      setHistory((h) => h.map((x) => (x.id === id ? { ...x, error } : x)));
    } finally {
      setBusy(false);
    }
  };

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-[62] flex justify-end bg-obsidian-950/50 backdrop-blur-[2px] animate-fade-in" onMouseDown={(e) => e.target === e.currentTarget && setOpen(false)}>
      <aside
        role="dialog"
        aria-modal="true"
        aria-label="Demander à Aura"
        className="w-full max-w-md h-full bg-obsidian-900 border-l border-obsidian-750 shadow-2xl flex flex-col"
      >
        <header className="flex items-center justify-between px-5 py-4 border-b border-obsidian-800">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-xl bg-gradient-to-tr from-gold-600 via-gold-400 to-amber-200 flex items-center justify-center text-obsidian-950">
              <Sparkles className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-white">Demander à Aura</h2>
              <p className="text-[10px] text-slate-500">Les chiffres sont calculés sur tes données, en local.</p>
            </div>
          </div>
          <button onClick={() => setOpen(false)} className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-obsidian-800" aria-label="Fermer">
            <X className="w-4 h-4" />
          </button>
        </header>

        <div ref={scrollRef} className="flex-1 overflow-y-auto px-5 py-4 space-y-4" aria-live="polite">
          {history.length === 0 && (
            <div>
              <p className="text-sm text-slate-300 mb-1">Pose une question sur ton argent.</p>
              <p className="text-xs text-slate-500 mb-4">
                {transactions.length === 0
                  ? 'Ajoute quelques dépenses pour obtenir des réponses utiles.'
                  : 'Dépenses sur une période, solde futur, budget par jour…'}
              </p>
              <div className="flex flex-col gap-2">
                {STARTERS.map((s) => (
                  <button
                    key={s}
                    onClick={() => ask(s)}
                    className="flex items-center gap-2 text-left text-xs px-3 py-2.5 rounded-xl bg-obsidian-850 border border-obsidian-750 text-slate-300 hover:border-gold-400/40 hover:text-gold-200 transition"
                  >
                    <MessageCircleQuestion className="w-3.5 h-3.5 text-gold-400 shrink-0" />
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}

          {history.map((x) => (
            <div key={x.id} className="space-y-2">
              <div className="flex justify-end">
                <p className="max-w-[85%] text-sm px-3.5 py-2 rounded-2xl rounded-tr-md bg-gold-500 text-obsidian-950 font-medium">
                  {x.question}
                </p>
              </div>
              {x.answer && <AnswerCard a={x.answer} onAsk={ask} />}
              {x.error && (
                <p className="text-xs text-rose-300 bg-rose-950/40 border border-rose-500/30 rounded-xl px-3 py-2">{x.error}</p>
              )}
              {!x.answer && !x.error && (
                <div className="flex items-center gap-2 text-xs text-slate-400">
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-gold-400" /> Je calcule…
                </div>
              )}
            </div>
          ))}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void ask(input);
          }}
          className="p-4 border-t border-obsidian-800"
        >
          <div className="flex items-end gap-2 bg-obsidian-950 border border-obsidian-750 focus-within:border-gold-400 rounded-2xl pl-3.5 pr-1.5 py-1.5">
            <Bot className="w-4 h-4 text-slate-500 mb-2" />
            <input
              autoFocus
              value={input}
              onChange={(e) => setInput(e.target.value)}
              maxLength={300}
              placeholder="Ex : combien j'ai dépensé en courses ce mois ?"
              aria-label="Ta question"
              className="flex-1 bg-transparent text-sm text-slate-100 placeholder:text-slate-500 outline-none py-2"
            />
            <button
              type="submit"
              disabled={busy || !input.trim()}
              aria-label="Envoyer"
              className="w-9 h-9 rounded-xl bg-gold-500 hover:bg-gold-400 text-obsidian-950 flex items-center justify-center disabled:opacity-40"
            >
              {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : <ArrowUp className="w-4 h-4" />}
            </button>
          </div>
          <p className="text-[10px] text-slate-500 mt-2 text-center">
            <kbd className="font-mono">Ctrl+K</kbd> pour ouvrir ou fermer · Seule ta question est analysée par l'IA, jamais tes opérations.
          </p>
        </form>
      </aside>
    </div>
  );
};

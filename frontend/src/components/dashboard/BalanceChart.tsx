import React, { useEffect, useMemo, useRef, useState } from 'react';
import { LineChart, Table2 } from 'lucide-react';
import { useBudget } from '../../context/BudgetContext';
import { api } from '../../services/api';
import { BalanceHistory } from '../../types';
import { AURA_THEME_EVENT } from '../../utils/theme';

const HEIGHT = 210;
const M = { top: 16, right: 16, bottom: 28, left: 52 };

const parse = (iso: string) => new Date(`${iso}T00:00:00`);
const dayDiff = (a: string, b: string) => Math.round((parse(b).getTime() - parse(a).getTime()) / 86_400_000);
const fmtEur = (v: number) =>
  `${v.toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €`;
const fmtTick = (v: number) => `${Math.round(v).toLocaleString('fr-FR')} €`;
const fmtDay = (iso: string) => parse(iso).toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' });
const fmtLongDay = (iso: string) =>
  parse(iso).toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' });

const niceTicks = (min: number, max: number, count = 4): number[] => {
  if (min === max) {
    min -= 50;
    max += 50;
  }
  const raw = (max - min) / count;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag;
  const start = Math.floor(min / step) * step;
  const ticks: number[] = [];
  for (let v = start; v <= max + step * 0.5; v += step) ticks.push(Math.round(v * 100) / 100);
  return ticks;
};

interface Hover {
  date: string;
  balance: number;
  kind: 'recorded' | 'estimated' | 'projection';
}

export const BalanceChart: React.FC<{ embedded?: boolean }> = ({ embedded = false }) => {
  const { transactions, settings, privacyMode } = useBudget();
  const [data, setData] = useState<BalanceHistory | null>(null);
  const [error, setError] = useState(false);
  const [width, setWidth] = useState(680);
  const [hover, setHover] = useState<Hover | null>(null);
  const [showTable, setShowTable] = useState(false);
  const [isDark, setIsDark] = useState(() =>
    typeof document !== 'undefined' ? document.documentElement.classList.contains('theme-dark') : false
  );
  const observer = useRef<ResizeObserver | null>(null);

  const SERIES = isDark ? '#34D399' : '#059669';
  const GRID = isDark ? '#252E3F' : '#DCE2EA';
  const SURFACE = isDark ? '#131822' : '#FFFFFF';
  const maskEur = (v: number) => (privacyMode ? '•••• €' : fmtEur(v));
  const maskTick = (v: number) => (privacyMode ? '••••' : fmtTick(v));

  useEffect(() => {
    const onTheme = () => setIsDark(document.documentElement.classList.contains('theme-dark'));
    window.addEventListener(AURA_THEME_EVENT, onTheme);
    return () => window.removeEventListener(AURA_THEME_EVENT, onTheme);
  }, []);

  const wrapRef = React.useCallback((el: HTMLDivElement | null) => {
    observer.current?.disconnect();
    observer.current = null;
    if (!el) return;
    setWidth(Math.max(280, Math.floor(el.getBoundingClientRect().width)));
    observer.current = new ResizeObserver(([entry]) => setWidth(Math.max(280, Math.floor(entry.contentRect.width))));
    observer.current.observe(el);
  }, []);

  useEffect(() => {
    let alive = true;
    api
      .getBalanceHistory()
      .then((h) => alive && (setData(h), setError(false)))
      .catch(() => alive && setError(true));
    return () => {
      alive = false;
    };
  }, [transactions, settings?.current_bank_balance]);

  useEffect(() => () => observer.current?.disconnect(), []);

  const geo = useMemo(() => {
    if (!data || data.points.length === 0) return null;
    const totalDays = Math.max(1, dayDiff(data.cycle_start, data.cycle_end));
    const all = [...data.points, ...data.projection].map((p) => p.balance);
    const lo = Math.min(...all, all.some((v) => v < 0) ? 0 : Infinity);
    const hi = Math.max(...all);
    const pad = Math.max(10, (hi - lo) * 0.08);
    const ticks = niceTicks(lo - pad, hi + pad);
    const yMin = ticks[0];
    const yMax = ticks[ticks.length - 1];
    const innerW = width - M.left - M.right;
    const innerH = HEIGHT - M.top - M.bottom;
    const x = (iso: string) => M.left + (dayDiff(data.cycle_start, iso) / totalDays) * innerW;
    const y = (v: number) => M.top + (1 - (v - yMin) / (yMax - yMin)) * innerH;
    const path = (pts: { date: string; balance: number }[]) =>
      pts.map((p, i) => `${i ? 'L' : 'M'}${x(p.date).toFixed(1)},${y(p.balance).toFixed(1)}`).join(' ');
    const actualPath = path(data.points);
    const last = data.points[data.points.length - 1];
    const areaPath = `${actualPath} L${x(last.date).toFixed(1)},${y(yMin).toFixed(1)} L${x(data.points[0].date).toFixed(1)},${y(yMin).toFixed(1)} Z`;
    const projPath = data.projection.length > 1 ? path(data.projection) : '';
    return { x, y, ticks, actualPath, areaPath, projPath, last, totalDays, innerW, yMin };
  }, [data, width]);

  if (error) return null;
  if (!data || !geo) {
    return <div className="skeleton h-[230px]" aria-label="Chargement du graphique du solde" />;
  }

  const projEnd = data.projection[data.projection.length - 1];
  const series: Hover[] = [
    ...data.points.map((p) => ({ date: p.date, balance: p.balance, kind: p.recorded ? 'recorded' : 'estimated' } as Hover)),
    ...data.projection.slice(1).map((p) => ({ date: p.date, balance: p.balance, kind: 'projection' } as Hover)),
  ];

  const onMove = (e: React.MouseEvent<SVGRectElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    const dayIndex = Math.round(ratio * geo.totalDays);
    setHover(series[Math.min(series.length - 1, dayIndex)] ?? null);
  };

  const showZero = geo.yMin < 0;
  const midTicks = [data.cycle_start, data.today, data.cycle_end].filter((d, i, arr) => arr.indexOf(d) === i);

  return (
    <div className={embedded ? 'pt-3 border-t border-obsidian-800/80' : 'bg-white rounded-3xl p-6 border border-obsidian-800 shadow-sm'}>
      <div className="flex flex-wrap items-center justify-between gap-3 mb-2">
        <div className="flex items-center gap-2 text-xs text-slate-500">
          <LineChart className="w-4 h-4 text-[#146C43]" />
          <span className="font-semibold text-[#14181F]">Trajectoire du solde</span>
          <span className="hidden sm:inline">
            · {fmtDay(data.cycle_start)} → {fmtDay(data.cycle_end)}
          </span>
        </div>
        <div className="flex items-center gap-4 text-[11px] text-slate-500">
          <span className="flex items-center gap-1.5">
            <svg width="16" height="6" aria-hidden="true">
              <line x1="0" y1="3" x2="16" y2="3" stroke={SERIES} strokeWidth="2.2" strokeLinecap="round" />
            </svg>
            Réel
          </span>
          <span className="flex items-center gap-1.5">
            <svg width="16" height="6" aria-hidden="true">
              <line x1="0" y1="3" x2="16" y2="3" stroke={SERIES} strokeWidth="2" strokeDasharray="4 3" opacity="0.65" />
            </svg>
            Projection
          </span>
          <button
            onClick={() => setShowTable((v) => !v)}
            className="flex items-center gap-1 text-slate-500 hover:text-[#146C43] font-medium"
            aria-pressed={showTable}
          >
            <Table2 className="w-3.5 h-3.5" /> {showTable ? 'Courbe' : 'Tableau'}
          </button>
        </div>
      </div>

      <div ref={wrapRef} className="relative">
        {showTable ? (
          <div className="max-h-[210px] overflow-y-auto text-xs">
            <table className="w-full">
              <thead className="text-[10px] uppercase tracking-wider text-slate-400 font-mono">
                <tr>
                  <th className="text-left py-1.5">Jour</th>
                  <th className="text-left py-1.5">Type</th>
                  <th className="text-right py-1.5">Solde</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-obsidian-800 tabular-nums">
                {series.map((p) => (
                  <tr key={`${p.kind}-${p.date}`}>
                    <td className="py-1.5 text-slate-700 capitalize">{fmtLongDay(p.date)}</td>
                    <td className="py-1.5 text-slate-500">
                      {p.kind === 'projection' ? 'Projection' : p.kind === 'recorded' ? 'Relevé' : 'Reconstitué'}
                    </td>
                    <td className="py-1.5 text-right font-mono font-semibold text-[#14181F]">{maskEur(p.balance)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <svg
            width={width}
            height={HEIGHT}
            role="img"
            aria-label={`Solde du compte : ${maskEur(geo.last.balance)} aujourd'hui, ${maskEur(projEnd.balance)} projeté le ${fmtLongDay(projEnd.date)}.`}
            className="block"
          >
            <defs>
              <linearGradient id="nordic-balance-fill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={SERIES} stopOpacity="0.16" />
                <stop offset="100%" stopColor={SERIES} stopOpacity="0.01" />
              </linearGradient>
            </defs>
            {geo.ticks.map((t) => (
              <g key={t}>
                <line x1={M.left} x2={width - M.right} y1={geo.y(t)} y2={geo.y(t)} stroke={GRID} strokeWidth="1" />
                <text x={M.left - 8} y={geo.y(t) + 3.5} textAnchor="end" className="fill-slate-400 text-[10px] tabular-nums">
                  {maskTick(t)}
                </text>
              </g>
            ))}
            {showZero && (
              <line x1={M.left} x2={width - M.right} y1={geo.y(0)} y2={geo.y(0)} stroke="#BE123C" strokeWidth="1" strokeDasharray="3 3" />
            )}

            {midTicks.map((d) => (
              <text
                key={d}
                x={geo.x(d)}
                y={HEIGHT - 8}
                textAnchor={d === data.cycle_start ? 'start' : d === data.cycle_end ? 'end' : 'middle'}
                className={`text-[10px] ${d === data.today ? 'fill-[#14181F] font-semibold' : 'fill-slate-400'}`}
              >
                {d === data.today ? "Aujourd'hui" : fmtDay(d)}
              </text>
            ))}

            <path d={geo.areaPath} fill="url(#nordic-balance-fill)" />
            {geo.projPath && (
              <path
                d={geo.projPath}
                fill="none"
                stroke={SERIES}
                strokeWidth="2"
                strokeDasharray="5 4"
                strokeLinecap="round"
                opacity="0.65"
              />
            )}
            <path d={geo.actualPath} fill="none" stroke={SERIES} strokeWidth="2.5" strokeLinejoin="round" strokeLinecap="round" />

            {geo.projPath && (
              <text
                x={geo.x(projEnd.date) - 4}
                y={geo.y(projEnd.balance) - 9}
                textAnchor="end"
                className="fill-[#146C43] text-[10px] font-bold tabular-nums"
              >
                ≈ {maskEur(projEnd.balance)}
              </text>
            )}

            <circle cx={geo.x(geo.last.date)} cy={geo.y(geo.last.balance)} r="4.5" fill={SERIES} stroke={SURFACE} strokeWidth="2.5" />

            {hover && (
              <g pointerEvents="none">
                <line x1={geo.x(hover.date)} x2={geo.x(hover.date)} y1={M.top} y2={HEIGHT - M.bottom} stroke="#94A3B8" strokeWidth="1" />
                <circle cx={geo.x(hover.date)} cy={geo.y(hover.balance)} r="5" fill={SERIES} stroke={SURFACE} strokeWidth="2.5" />
              </g>
            )}
            <rect
              x={M.left}
              y={M.top}
              width={geo.innerW}
              height={HEIGHT - M.top - M.bottom}
              fill="transparent"
              onMouseMove={onMove}
              onMouseLeave={() => setHover(null)}
            />
          </svg>
        )}

        {hover && !showTable && (
          <div
            className="absolute pointer-events-none bg-white border border-obsidian-750 rounded-xl px-3 py-2 shadow-lg text-[11px] whitespace-nowrap"
            style={{
              left: Math.min(Math.max(geo.x(hover.date) - 70, 0), width - 160),
              top: Math.max(0, geo.y(hover.balance) - 62),
            }}
          >
            <div className="text-slate-500 capitalize">{fmtLongDay(hover.date)}</div>
            <div className="font-mono font-bold text-[#14181F] tabular-nums">{maskEur(hover.balance)}</div>
            <div className="text-[10px] text-slate-400">
              {hover.kind === 'projection'
                ? 'Projection au rythme actuel'
                : hover.kind === 'recorded'
                  ? 'Solde relevé'
                  : 'Reconstitué'}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

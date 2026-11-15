import React, { useEffect, useMemo, useRef, useState } from 'react';
import { LineChart, Table2 } from 'lucide-react';
import { useBudget } from '../../context/BudgetContext';
import { api } from '../../services/api';
import { BalanceHistory } from '../../types';

// Couleur de série validée (OKLCH L 0.48–0.67, ≥ 3:1) sur la surface sombre #0E1117 ;
// le jaune de l'interface (#FACC15) est trop clair pour une marque de données.
const SERIES = '#C28404';
const GRID = '#232A38';
const SURFACE = '#0E1117';

const HEIGHT = 230;
const M = { top: 16, right: 16, bottom: 28, left: 52 };

const parse = (iso: string) => new Date(`${iso}T00:00:00`);
const dayDiff = (a: string, b: string) => Math.round((parse(b).getTime() - parse(a).getTime()) / 86_400_000);
const fmtEur = (v: number) =>
  `${v.toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €`;
const fmtTick = (v: number) => `${Math.round(v).toLocaleString('fr-FR')} €`;
const fmtDay = (iso: string) => parse(iso).toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' });
const fmtLongDay = (iso: string) =>
  parse(iso).toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' });

/** Graduations « rondes » (1, 2, 2.5, 5 × 10^n) couvrant [min, max] */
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

export const BalanceChart: React.FC = () => {
  const { transactions, settings } = useBudget();
  const [data, setData] = useState<BalanceHistory | null>(null);
  const [error, setError] = useState(false);
  const [width, setWidth] = useState(720);
  const [hover, setHover] = useState<Hover | null>(null);
  const [showTable, setShowTable] = useState(false);
  const observer = useRef<ResizeObserver | null>(null);
  // Ref par callback : le conteneur n'existe qu'une fois les données chargées (squelette avant)
  const wrapRef = React.useCallback((el: HTMLDivElement | null) => {
    observer.current?.disconnect();
    observer.current = null;
    if (!el) return;
    setWidth(Math.max(280, Math.floor(el.getBoundingClientRect().width)));
    observer.current = new ResizeObserver(([entry]) => setWidth(Math.max(280, Math.floor(entry.contentRect.width))));
    observer.current.observe(el);
  }, []);

  // Recharge quand les opérations ou le solde changent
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

  if (error) {
    return null; // le reste du tableau de bord reste utilisable
  }
  if (!data || !geo) {
    return <div className="skeleton h-[300px]" aria-label="Chargement du graphique du solde" />;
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
  const midTicks = [data.cycle_start, data.today, data.cycle_end].filter(
    (d, i, arr) => arr.indexOf(d) === i
  );

  return (
    <div className="bg-obsidian-900 rounded-2xl p-5 border border-obsidian-800">
      <div className="flex flex-wrap items-start justify-between gap-3 mb-3">
        <div>
          <h3 className="font-bold text-sm text-white flex items-center gap-2">
            <LineChart className="w-4 h-4 text-gold-400" />
            Solde du compte
          </h3>
          <p className="text-[11px] text-slate-400 mt-0.5">
            Cycle du {fmtDay(data.cycle_start)} au {fmtDay(data.cycle_end)} · projection à ton rythme actuel (
            {fmtEur(data.daily_pace)}/jour)
          </p>
        </div>
        <div className="flex items-center gap-4 text-[11px] text-slate-400">
          <span className="flex items-center gap-1.5">
            <svg width="18" height="6" aria-hidden="true">
              <line x1="0" y1="3" x2="18" y2="3" stroke={SERIES} strokeWidth="2" strokeLinecap="round" />
            </svg>
            Solde
          </span>
          <span className="flex items-center gap-1.5">
            <svg width="18" height="6" aria-hidden="true">
              <line x1="0" y1="3" x2="18" y2="3" stroke={SERIES} strokeWidth="2" strokeDasharray="4 3" opacity="0.75" />
            </svg>
            Projection
          </span>
          <button
            onClick={() => setShowTable((v) => !v)}
            className="flex items-center gap-1 text-slate-400 hover:text-gold-300"
            aria-pressed={showTable}
          >
            <Table2 className="w-3.5 h-3.5" /> {showTable ? 'Graphique' : 'Tableau'}
          </button>
        </div>
      </div>

      <div ref={wrapRef} className="relative">
        {showTable ? (
          <div className="max-h-[230px] overflow-y-auto text-xs">
            <table className="w-full">
              <thead className="text-[10px] uppercase tracking-wider text-slate-500 font-mono">
                <tr>
                  <th className="text-left py-1.5">Jour</th>
                  <th className="text-left py-1.5">Type</th>
                  <th className="text-right py-1.5">Solde</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-obsidian-800 tabular-nums">
                {series.map((p) => (
                  <tr key={`${p.kind}-${p.date}`}>
                    <td className="py-1.5 text-slate-300 capitalize">{fmtLongDay(p.date)}</td>
                    <td className="py-1.5 text-slate-500">
                      {p.kind === 'projection' ? 'Projection' : p.kind === 'recorded' ? 'Relevé' : 'Reconstitué'}
                    </td>
                    <td className="py-1.5 text-right font-mono text-slate-200">{fmtEur(p.balance)}</td>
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
            aria-label={`Solde du compte : ${fmtEur(geo.last.balance)} aujourd'hui, ${fmtEur(projEnd.balance)} projeté le ${fmtLongDay(projEnd.date)}.`}
            className="block"
          >
            {/* Grille horizontale + graduations */}
            {geo.ticks.map((t) => (
              <g key={t}>
                <line x1={M.left} x2={width - M.right} y1={geo.y(t)} y2={geo.y(t)} stroke={GRID} strokeWidth="1" />
                <text x={M.left - 8} y={geo.y(t) + 3.5} textAnchor="end" className="fill-slate-500 text-[10px] tabular-nums">
                  {fmtTick(t)}
                </text>
              </g>
            ))}
            {showZero && (
              <line x1={M.left} x2={width - M.right} y1={geo.y(0)} y2={geo.y(0)} stroke="#5A667D" strokeWidth="1" />
            )}

            {/* Axe des jours : début, aujourd'hui, fin du cycle */}
            {midTicks.map((d) => (
              <text
                key={d}
                x={geo.x(d)}
                y={HEIGHT - 8}
                textAnchor={d === data.cycle_start ? 'start' : d === data.cycle_end ? 'end' : 'middle'}
                className={`text-[10px] ${d === data.today ? 'fill-slate-300 font-semibold' : 'fill-slate-500'}`}
              >
                {d === data.today ? "Aujourd'hui" : fmtDay(d)}
              </text>
            ))}

            {/* Solde réel : voile + ligne ; projection en pointillés */}
            <path d={geo.areaPath} fill={SERIES} opacity="0.1" />
            {geo.projPath && (
              <path
                d={geo.projPath}
                fill="none"
                stroke={SERIES}
                strokeWidth="2"
                strokeDasharray="5 4"
                strokeLinecap="round"
                opacity="0.75"
              />
            )}
            <path d={geo.actualPath} fill="none" stroke={SERIES} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />

            {/* Libellé de fin de projection (seule valeur affichée en direct) */}
            {geo.projPath && (
              <text
                x={geo.x(projEnd.date) - 4}
                y={geo.y(projEnd.balance) - 9}
                textAnchor="end"
                className="fill-slate-300 text-[10px] font-semibold tabular-nums"
              >
                ≈ {fmtEur(projEnd.balance)}
              </text>
            )}

            {/* Point « aujourd'hui » avec anneau de surface */}
            <circle cx={geo.x(geo.last.date)} cy={geo.y(geo.last.balance)} r="4" fill={SERIES} stroke={SURFACE} strokeWidth="2" />

            {/* Survol : ligne verticale + point */}
            {hover && (
              <g pointerEvents="none">
                <line
                  x1={geo.x(hover.date)}
                  x2={geo.x(hover.date)}
                  y1={M.top}
                  y2={HEIGHT - M.bottom}
                  stroke="#5A667D"
                  strokeWidth="1"
                />
                <circle cx={geo.x(hover.date)} cy={geo.y(hover.balance)} r="4.5" fill={SERIES} stroke={SURFACE} strokeWidth="2" />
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
            className="absolute pointer-events-none bg-obsidian-850 border border-obsidian-700 rounded-lg px-2.5 py-1.5 shadow-xl text-[11px] whitespace-nowrap"
            style={{
              left: Math.min(Math.max(geo.x(hover.date) - 70, 0), width - 150),
              top: Math.max(0, geo.y(hover.balance) - 58),
            }}
          >
            <div className="text-slate-400 capitalize">{fmtLongDay(hover.date)}</div>
            <div className="font-mono font-bold text-white tabular-nums">{fmtEur(hover.balance)}</div>
            <div className="text-[10px] text-slate-500">
              {hover.kind === 'projection'
                ? 'Projection à ton rythme actuel'
                : hover.kind === 'recorded'
                  ? 'Solde relevé'
                  : 'Reconstitué à partir des opérations'}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

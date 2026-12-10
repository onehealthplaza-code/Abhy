"use client";
/**
 * Single-series charts (one hue, so no legend), drawn in SVG from the data.
 * Each chart has a per-mark hover tooltip and a table view for accessibility.
 */
import { useState } from "react";

const SERIES = "var(--color-series-1)";

type Point = { label: string; value: number };

function niceMax(v: number) {
  if (v <= 0) return 1;
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  return Math.ceil(v / p) * p;
}

function TableToggle({ rows, fmt, valueLabel }: { rows: Point[]; fmt: (v: number) => string; valueLabel: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="mt-2">
      <button className="text-xs font-medium text-brand-700 hover:underline" onClick={() => setOpen(!open)}>{open ? "Hide" : "Show"} table</button>
      {open && (
        <div className="mt-2 max-h-56 overflow-auto rounded-lg border border-line">
          <table className="w-full text-xs"><thead className="sticky top-0 bg-paper"><tr><th className="px-2 py-1 text-left">Label</th><th className="px-2 py-1 text-right">{valueLabel}</th></tr></thead>
            <tbody>{rows.map((r) => <tr key={r.label} className="border-t border-line"><td className="px-2 py-1">{r.label}</td><td className="num px-2 py-1 text-right">{fmt(r.value)}</td></tr>)}</tbody></table>
        </div>)}
    </div>
  );
}

export function ColumnChart({ data, fmt, valueLabel, height = 220 }: { data: Point[]; fmt: (v: number) => string; valueLabel: string; height?: number }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 720, H = height, padL = 56, padB = 24, padT = 12;
  const max = niceMax(Math.max(0, ...data.map((d) => d.value)));
  const plotW = W - padL - 8, plotH = H - padB - padT;
  const step = plotW / Math.max(1, data.length);
  const barW = Math.max(2, step - 2); // 2px surface gap between adjacent bars
  const y = (v: number) => padT + plotH - (v / max) * plotH;
  const ticks = [0, 0.5, 1].map((t) => t * max);
  const labelEvery = Math.ceil(data.length / 8);
  const h = hover !== null ? data[hover] : null;
  return (
    <div>
      <div className="relative">
        <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={`${valueLabel} column chart`} onMouseLeave={() => setHover(null)}>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={padL} x2={W - 8} y1={y(t)} y2={y(t)} stroke="var(--color-line)" strokeWidth={1} />
              <text x={padL - 8} y={y(t) + 4} textAnchor="end" className="fill-ink-3 text-[11px]">{fmt(t)}</text>
            </g>
          ))}
          {data.map((d, i) => {
            const x = padL + i * step + 1;
            const top = y(d.value);
            const hgt = Math.max(0, padT + plotH - top);
            const r = Math.min(4, barW / 2, hgt);
            return (
              <g key={d.label}>
                {hgt > 0 && <path d={`M${x},${padT + plotH} V${top + r} Q${x},${top} ${x + r},${top} H${x + barW - r} Q${x + barW},${top} ${x + barW},${top + r} V${padT + plotH} Z`}
                  fill={SERIES} opacity={hover === null || hover === i ? 1 : 0.45} />}
                <rect x={padL + i * step} y={padT} width={step} height={plotH} fill="transparent" onMouseEnter={() => setHover(i)} />
                {i % labelEvery === 0 && <text x={x + barW / 2} y={H - 6} textAnchor="middle" className="fill-ink-3 text-[11px]">{d.label}</text>}
              </g>
            );
          })}
        </svg>
        {h && hover !== null && (
          <div className="pointer-events-none absolute top-0 rounded-md border border-line bg-white px-2.5 py-1.5 text-xs shadow-md"
            style={{ left: `${((padL + hover * step + step / 2) / W) * 100}%`, transform: "translateX(-50%)" }}>
            <p className="text-ink-3">{h.label}</p><p className="num font-semibold text-ink">{fmt(h.value)}</p>
          </div>)}
      </div>
      <TableToggle rows={data} fmt={fmt} valueLabel={valueLabel} />
    </div>
  );
}

export function BarList({ data, fmt, valueLabel, max: limit = 8 }: { data: Point[]; fmt: (v: number) => string; valueLabel: string; max?: number }) {
  const [hover, setHover] = useState<string | null>(null);
  const rows = data.slice(0, limit);
  const top = Math.max(1, ...rows.map((r) => r.value));
  if (!rows.length) return <p className="py-6 text-center text-sm text-ink-3">No data for this period.</p>;
  return (
    <div>
      <ul className="space-y-2.5">
        {rows.map((r) => (
          <li key={r.label} onMouseEnter={() => setHover(r.label)} onMouseLeave={() => setHover(null)} title={`${r.label}: ${fmt(r.value)}`}>
            <div className="mb-1 flex justify-between text-sm"><span className="truncate text-ink-2">{r.label}</span><span className="num font-medium text-ink">{fmt(r.value)}</span></div>
            <div className="h-2 rounded-full bg-paper">
              <div className="h-2 rounded-full transition-opacity" style={{ width: `${(r.value / top) * 100}%`, background: SERIES, opacity: hover && hover !== r.label ? 0.45 : 1 }} />
            </div>
          </li>
        ))}
      </ul>
      <TableToggle rows={data} fmt={fmt} valueLabel={valueLabel} />
    </div>
  );
}

"use client";

// Hand-rolled SVG charts. Values arrive as decimal strings from the API and are converted to
// numbers here only to place marks; every number shown as text is formatted from the string.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { compactINR, rupees, shortDate } from "./format";

// Categorical series in fixed order (validated light-mode palette). Cash/Other are neutral.
export const SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
export const CASH_COLOR = "#a7b0bd";
export const OTHER_COLOR = "#6b7686";
const INK2 = "#3b4758";

function useWidth<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.floor(e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

function niceTicks(min: number, max: number, n = 4): number[] {
  if (min === max) { min -= 1; max += 1; }
  const raw = (max - min) / n;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw;
  const out = [];
  for (let v = Math.floor(min / step) * step; v <= max + step * 0.001; v += step) out.push(v);
  if (out[out.length - 1] < max) out.push(out[out.length - 1] + step);
  return out;
}

export type ValuePoint = { day: string; value: string; contributions: string };

/** Portfolio value vs net money invested, one y-axis (both rupees). Crosshair + tooltip on hover. */
export function ValueChart({ points, height = 260, label }: { points: ValuePoint[]; height?: number; label?: ReactNode }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  if (points.length < 2) return <div ref={ref} className="empty"><strong>Not enough history to draw a chart</strong>
    <div className="small">The series needs at least two days with closing prices.</div></div>;
  const pad = { l: 64, r: 12, t: 12, b: 26 };
  const w = Math.max(width, 280), iw = w - pad.l - pad.r, ih = height - pad.t - pad.b;
  const vals = points.map((p) => Number(p.value)), cons = points.map((p) => Number(p.contributions));
  const ticks = niceTicks(Math.min(...vals, ...cons), Math.max(...vals, ...cons));
  const lo = ticks[0], hi = ticks[ticks.length - 1];
  const x = (i: number) => pad.l + (i / (points.length - 1)) * iw;
  const y = (v: number) => pad.t + ih - ((v - lo) / (hi - lo)) * ih;
  const line = (arr: number[]) => arr.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const area = `${line(vals)}L${x(points.length - 1)},${pad.t + ih}L${pad.l},${pad.t + ih}Z`;
  const xticks = Array.from(new Set((w < 520 ? [0, 0.5, 1] : [0, 0.25, 0.5, 0.75, 1]).map((f) => Math.round(f * (points.length - 1)))));
  const hp = hover != null ? points[hover] : null;

  function move(e: React.PointerEvent<SVGRectElement>) {
    const r = (e.target as SVGRectElement).getBoundingClientRect();
    const i = Math.round(((e.clientX - r.left) / r.width) * (points.length - 1));
    setHover(Math.max(0, Math.min(points.length - 1, i)));
  }

  return (
    <div className="chart" ref={ref}>
      {label}
      <svg viewBox={`0 0 ${w} ${height}`} height={height} role="img"
        aria-label={`Portfolio value from ${shortDate(points[0].day)} to ${shortDate(points[points.length - 1].day)}: ${rupees(points[0].value)} to ${rupees(points[points.length - 1].value)}`}>
        {ticks.map((t) => <g key={t}><line className="gridline" x1={pad.l} x2={w - pad.r} y1={y(t)} y2={y(t)} />
          <text x={pad.l - 8} y={y(t) + 4} textAnchor="end">{compactINR(t)}</text></g>)}
        <line className="axis" x1={pad.l} x2={w - pad.r} y1={pad.t + ih} y2={pad.t + ih} />
        {xticks.map((i) => <text key={i} x={x(i)} y={height - 6} textAnchor={i === 0 ? "start" : i === points.length - 1 ? "end" : "middle"}>{shortDate(points[i].day)}</text>)}
        <path d={area} fill={SERIES[0]} opacity={0.07} />
        <path d={line(cons)} fill="none" stroke={OTHER_COLOR} strokeWidth={1.5} strokeDasharray="4 3" />
        <path d={line(vals)} fill="none" stroke={SERIES[0]} strokeWidth={2} strokeLinejoin="round" />
        {hp && hover != null && <g>
          <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={pad.t + ih} stroke="#9aa3b0" strokeWidth={1} />
          <circle cx={x(hover)} cy={y(vals[hover])} r={4} fill={SERIES[0]} stroke="#fff" strokeWidth={2} />
          <circle cx={x(hover)} cy={y(cons[hover])} r={3.5} fill={OTHER_COLOR} stroke="#fff" strokeWidth={2} />
        </g>}
        <rect x={pad.l} y={pad.t} width={iw} height={ih} fill="transparent" onPointerMove={move} onPointerLeave={() => setHover(null)} />
      </svg>
      {hp && hover != null && (
        <div className="tooltip" style={{ left: Math.min(Math.max(x(hover) + 12, 0), w - 200), top: 8 }}>
          <div className="t">{shortDate(hp.day)}</div>
          <div className="r"><span><span className="swatch line" style={{ background: SERIES[0] }} /> Value</span><span>{rupees(hp.value)}</span></div>
          <div className="r"><span><span className="swatch line" style={{ background: OTHER_COLOR }} /> Net invested</span><span>{rupees(hp.contributions)}</span></div>
        </div>)}
      <div className="legend">
        <span><span className="swatch line" style={{ background: SERIES[0] }} />Portfolio value</span>
        <span><span className="swatch line" style={{ background: OTHER_COLOR }} />Net money invested (deposits − withdrawals)</span>
      </div>
    </div>
  );
}

export type Slice = { key: string; label: string; pct: string; value?: string; target?: string | null; cash?: boolean };

/** Fold to at most 8 colours: the largest keep their slot, the rest become "Other". */
export function colourSlices(items: Slice[]): (Slice & { color: string })[] {
  const nonCash = items.filter((i) => !i.cash);
  const cash = items.filter((i) => i.cash);
  const keep = nonCash.length > 8 ? [...nonCash].sort((a, b) => Number(b.pct) - Number(a.pct)).slice(0, 7) : nonCash;
  const keepKeys = new Set(keep.map((k) => k.key));
  // colour follows the entity: slots assigned in symbol order, not by rank
  const ordered = nonCash.filter((i) => keepKeys.has(i.key)).sort((a, b) => a.label.localeCompare(b.label));
  const out = ordered.map((s, i) => ({ ...s, color: SERIES[i] }));
  const rest = nonCash.filter((i) => !keepKeys.has(i.key));
  if (rest.length) {
    out.push({ key: "__other", label: `Other (${rest.length})`, pct: String(rest.reduce((a, b) => a + Number(b.pct), 0)), color: OTHER_COLOR });
  }
  return [...out, ...cash.map((c) => ({ ...c, color: CASH_COLOR }))];
}

/** Allocation: one stacked bar (shares of the whole) plus a labelled bar list with target ticks. */
export function Allocation({ items, showTarget = true, valueLabel = "Value" }: { items: Slice[]; showTarget?: boolean; valueLabel?: string }) {
  const [tip, setTip] = useState<{ s: Slice & { color: string }; x: number } | null>(null);
  const slices = colourSlices(items);
  const max = Math.max(...slices.map((s) => Math.max(Number(s.pct), Number(s.target ?? 0))), 1);
  return (
    <div className="chart">
      <div className="stackbar" onPointerLeave={() => setTip(null)}>
        {slices.filter((s) => Number(s.pct) > 0).map((s) => (
          <div key={s.key} style={{ width: `${Number(s.pct)}%`, background: s.color }}
            onPointerMove={(e) => setTip({ s, x: e.nativeEvent.offsetX + (e.currentTarget as HTMLDivElement).offsetLeft })} />))}
      </div>
      {tip && <div className="tooltip" style={{ left: Math.max(0, tip.x - 60), top: 22 }}>
        <div className="t">{tip.s.label}</div><div className="r"><span>Weight</span><span>{Number(tip.s.pct).toFixed(2)}%</span></div>
        {tip.s.value && <div className="r"><span>{valueLabel}</span><span>{rupees(tip.s.value)}</span></div>}</div>}
      <div className="barlist">
        {slices.map((s) => (
          <div className="bl" key={s.key} title={s.target != null ? `Target ${Number(s.target).toFixed(2)}%` : undefined}>
            <span className="name"><span className="swatch" style={{ background: s.color }} />{s.label}</span>
            <span className="track">
              <i style={{ width: `${(Number(s.pct) / max) * 100}%`, background: s.color }} />
              {showTarget && s.target != null && <b style={{ left: `${(Number(s.target) / max) * 100}%` }} />}
            </span>
            <span className="v">{Number(s.pct).toFixed(2)}%</span>
            <span className="v2">{showTarget && s.target != null ? `/${Number(s.target).toFixed(0)}%` : ""}</span>
          </div>))}
      </div>
      {showTarget && items.some((i) => i.target != null) && <div className="legend"><span><span className="swatch" style={{ width: 2, height: 12, background: INK2 }} />Target weight</span></div>}
    </div>
  );
}

/** Signed bars around a zero line (P&L, deviation). Colour = sign; text carries the value. */
export function Diverging({ items, fmt }: { items: { key: string; label: string; v: string }[]; fmt: (v: string) => string }) {
  const max = Math.max(...items.map((i) => Math.abs(Number(i.v))), 1e-9);
  return (
    <div className="diverge">
      {items.map((i) => {
        const n = Number(i.v), wpc = (Math.abs(n) / max) * 50;
        return (
          <div className="dv" key={i.key} title={`${i.label}: ${fmt(i.v)}`}>
            <span className="name" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{i.label}</span>
            <span className="axis2"><i style={{ left: n >= 0 ? "50%" : `${50 - wpc}%`, width: `${wpc}%`, background: n >= 0 ? "#2e9e6f" : "#d9534a", borderRadius: n >= 0 ? "0 2px 2px 0" : "2px 0 0 2px" }} /></span>
            <span style={{ textAlign: "right" }} className={n > 0 ? "pos" : n < 0 ? "neg" : ""}>{fmt(i.v)}</span>
          </div>);
      })}
    </div>
  );
}

export function SampleNote({ sources }: { sources: string[] }) {
  if (!sources.includes("sample")) return null;
  return <span className="sample-label" title="The mock broker's generated price history. Not market data.">Sample prices (simulated, development only)</span>;
}

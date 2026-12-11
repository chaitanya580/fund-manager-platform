"use client";

// Price + volume (two stacked panels sharing the date axis, each with its own single y-axis),
// event markers, and a correlation matrix. Hand-rolled SVG like lib/charts.tsx.
import { useEffect, useRef, useState } from "react";
import { compactINR, shortDate } from "./format";
import { OTHER_COLOR, SERIES } from "./charts";

export type PBar = { day: string; close: number; volume: number; high: number; low: number; open: number };
export type PEvent = { id: number; date: string; kind: string; title: string };

// Fixed order: an event kind always gets the same hue.
export const EVENT_KINDS = ["results", "dividend", "news", "guidance", "rating", "agm", "other"] as const;
export const KIND_LABEL: Record<string, string> = { results: "Results", dividend: "Dividend", news: "News", guidance: "Guidance", rating: "Rating", agm: "AGM", other: "Other" };
export const kindColor = (k: string) => SERIES[Math.max(0, EVENT_KINDS.indexOf(k as (typeof EVENT_KINDS)[number]))] ?? OTHER_COLOR;
const SPIKE = "#e39a2d";
const VOL = "#b9c3d1";

function useWidth(): [React.RefObject<HTMLDivElement | null>, number] {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.floor(e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

function ticks(min: number, max: number, n = 4): number[] {
  if (min === max) { min -= 1; max += 1; }
  const raw = (max - min) / n, mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw;
  const out: number[] = [];
  for (let v = Math.floor(min / step) * step; v <= max + step * 0.001; v += step) out.push(v);
  if (out[out.length - 1] < max) out.push(out[out.length - 1] + step);
  return out;
}

const vol = (v: number) => (v >= 1e7 ? `${(v / 1e7).toFixed(1)} cr` : v >= 1e5 ? `${(v / 1e5).toFixed(1)} L` : v.toLocaleString("en-IN"));

export function PriceVolume({ bars, events, spikes = [], height = 340 }: { bars: PBar[]; events: PEvent[]; spikes?: string[]; height?: number }) {
  const [ref, width] = useWidth();
  const [hover, setHover] = useState<number | null>(null);
  if (bars.length < 2) return <div ref={ref} className="empty"><strong>No price history stored</strong><div className="small">Refresh candles from Zerodha, upload prices, or connect EcoData.</div></div>;
  const pad = { l: 60, r: 12, t: 10, b: 24 };
  const w = Math.max(width, 300), iw = w - pad.l - pad.r;
  const gap = 18, priceH = Math.round((height - pad.t - pad.b - gap) * 0.7), volH = height - pad.t - pad.b - gap - priceH;
  const closes = bars.map((b) => b.close);
  const pt = ticks(Math.min(...closes), Math.max(...closes));
  const plo = pt[0], phi = pt[pt.length - 1];
  const vmax = Math.max(...bars.map((b) => b.volume)) || 1;
  const vt = ticks(0, vmax, 2);
  const x = (i: number) => pad.l + (i / (bars.length - 1)) * iw;
  const py = (v: number) => pad.t + priceH - ((v - plo) / (phi - plo)) * priceH;
  const vTop = pad.t + priceH + gap;
  const vy = (v: number) => vTop + volH - (v / vt[vt.length - 1]) * volH;
  const idx = new Map(bars.map((b, i) => [b.day, i]));
  const evAt = (d: string) => { // event on a non-trading day -> next trading day
    if (idx.has(d)) return idx.get(d)!;
    const i = bars.findIndex((b) => b.day >= d);
    return i < 0 ? null : i;
  };
  const marks = events.map((e) => ({ e, i: evAt(e.date) })).filter((m): m is { e: PEvent; i: number } => m.i != null);
  const byIdx = new Map<number, PEvent[]>();
  marks.forEach((m) => byIdx.set(m.i, [...(byIdx.get(m.i) ?? []), m.e]));
  const spikeSet = new Set(spikes);
  const line = closes.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${py(v).toFixed(1)}`).join("");
  const bw = Math.max(1, iw / bars.length - 1);
  const xt = Array.from(new Set((w < 520 ? [0, 0.5, 1] : [0, 0.25, 0.5, 0.75, 1]).map((f) => Math.round(f * (bars.length - 1)))));
  const kinds = EVENT_KINDS.filter((k) => marks.some((m) => m.e.kind === k));
  const hb = hover != null ? bars[hover] : null;

  function move(e: React.PointerEvent<SVGRectElement>) {
    const r = (e.target as SVGRectElement).getBoundingClientRect();
    const i = Math.round(((e.clientX - r.left) / r.width) * (bars.length - 1));
    // snap to a nearby event so markers are easy to hit
    const near = [...byIdx.keys()].find((k) => Math.abs(k - i) <= Math.max(1, Math.round(bars.length / 150)));
    setHover(Math.max(0, Math.min(bars.length - 1, near ?? i)));
  }

  return (
    <div className="chart" ref={ref}>
      <svg viewBox={`0 0 ${w} ${height}`} height={height} role="img"
        aria-label={`Closing price and volume from ${shortDate(bars[0].day)} to ${shortDate(bars[bars.length - 1].day)}, with ${marks.length} events marked`}>
        {pt.map((t) => <g key={`p${t}`}><line className="gridline" x1={pad.l} x2={w - pad.r} y1={py(t)} y2={py(t)} />
          <text x={pad.l - 8} y={py(t) + 4} textAnchor="end">{compactINR(t)}</text></g>)}
        {vt.slice(1).map((t) => <g key={`v${t}`}><line className="gridline" x1={pad.l} x2={w - pad.r} y1={vy(t)} y2={vy(t)} />
          <text x={pad.l - 8} y={vy(t) + 4} textAnchor="end">{vol(t)}</text></g>)}
        <text x={pad.l} y={vTop - 5} className="small" style={{ fontSize: 10.5 }}>Volume</text>
        <line className="axis" x1={pad.l} x2={w - pad.r} y1={pad.t + priceH} y2={pad.t + priceH} />
        <line className="axis" x1={pad.l} x2={w - pad.r} y1={vTop + volH} y2={vTop + volH} />
        {marks.map((m, j) => <line key={j} x1={x(m.i)} x2={x(m.i)} y1={pad.t} y2={vTop + volH} stroke={kindColor(m.e.kind)} strokeOpacity={0.35} strokeWidth={1} />)}
        {bars.map((b, i) => <rect key={b.day} x={x(i) - bw / 2} y={vy(b.volume)} width={bw} height={vTop + volH - vy(b.volume)} fill={spikeSet.has(b.day) ? SPIKE : VOL} />)}
        <path d={line} fill="none" stroke={SERIES[0]} strokeWidth={2} strokeLinejoin="round" />
        {marks.map((m, j) => <circle key={j} cx={x(m.i)} cy={pad.t + 5} r={4.5} fill={kindColor(m.e.kind)} stroke="#fff" strokeWidth={2}><title>{`${m.e.date} · ${KIND_LABEL[m.e.kind] ?? m.e.kind}: ${m.e.title}`}</title></circle>)}
        {xt.map((i) => <text key={i} x={x(i)} y={height - 6} textAnchor={i === 0 ? "start" : i === bars.length - 1 ? "end" : "middle"}>{shortDate(bars[i].day)}</text>)}
        {hb && hover != null && <g>
          <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={vTop + volH} stroke="#9aa3b0" strokeWidth={1} />
          <circle cx={x(hover)} cy={py(hb.close)} r={4} fill={SERIES[0]} stroke="#fff" strokeWidth={2} />
        </g>}
        <rect x={pad.l} y={pad.t} width={iw} height={vTop + volH - pad.t} fill="transparent" onPointerMove={move} onPointerLeave={() => setHover(null)} />
      </svg>
      {hb && hover != null && (
        <div className="tooltip" style={{ left: Math.min(Math.max(x(hover) + 12, 0), w - 260), top: 8, maxWidth: 250 }}>
          <div className="t">{shortDate(hb.day)}</div>
          <div className="r"><span>Close</span><span>₹{hb.close.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</span></div>
          {hover > 0 && <div className="r"><span>Day change</span><span>{((hb.close / bars[hover - 1].close - 1) * 100).toFixed(2)}%</span></div>}
          <div className="r"><span>Volume</span><span>{vol(hb.volume)}{spikeSet.has(hb.day) ? " · spike" : ""}</span></div>
          {(byIdx.get(hover) ?? []).map((e) => <div key={e.id} className="small" style={{ marginTop: 4, whiteSpace: "normal" }}>
            <span className="swatch" style={{ background: kindColor(e.kind) }} /> <b>{KIND_LABEL[e.kind] ?? e.kind}:</b> {e.title}</div>)}
        </div>)}
      <div className="legend">
        <span><span className="swatch line" style={{ background: SERIES[0] }} />Close</span>
        <span><span className="swatch" style={{ background: VOL }} />Volume</span>
        {spikes.length > 0 && <span><span className="swatch" style={{ background: SPIKE }} />Volume spike (≥ 2σ above the 20-day mean)</span>}
        {kinds.map((k) => <span key={k}><span className="swatch" style={{ background: kindColor(k), borderRadius: "50%" }} />{KIND_LABEL[k]}</span>)}
      </div>
    </div>
  );
}

// Diverging blue (positive) <-> red (negative) through a neutral grey at 0.
const NEG = [220, 60, 61], MID = [239, 239, 239], POS = [37, 125, 224];
function mix(a: number[], b: number[], t: number) { return `rgb(${a.map((v, i) => Math.round(v + (b[i] - v) * t)).join(",")})`; }
export function corrColor(r: number | null) {
  if (r == null) return "#fafafa";
  return r >= 0 ? mix(MID, POS, Math.min(1, r)) : mix(MID, NEG, Math.min(1, -r));
}

export function CorrMatrix({ symbols, matrix, caption }: { symbols: string[]; matrix: (number | null)[][]; caption: string }) {
  return (
    <div className="table-wrap">
      <table className="corr" aria-label={caption}>
        <thead><tr><th className="l" /> {symbols.map((s) => <th key={s}>{s}</th>)}</tr></thead>
        <tbody>{symbols.map((a, i) => <tr key={a}><td className="l"><span className="sym">{a}</span></td>
          {symbols.map((b, j) => { const r = matrix[i][j]; return (
            <td key={b} style={{ background: corrColor(r), color: r != null && Math.abs(r) > 0.6 ? "#fff" : "var(--ink)", textAlign: "center" }} title={`${a} vs ${b}: ${r ?? "n/a"}`}>
              {r == null ? "—" : r.toFixed(2)}</td>); })}
        </tr>)}</tbody>
      </table>
      <div className="legend" style={{ padding: "8px 12px" }}>
        <span><span className="swatch" style={{ background: corrColor(-1) }} />−1 move opposite</span>
        <span><span className="swatch" style={{ background: corrColor(0) }} />0 unrelated</span>
        <span><span className="swatch" style={{ background: corrColor(1) }} />+1 move together</span>
        <span className="muted">{caption}</span>
      </div>
    </div>
  );
}

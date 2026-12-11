"use client";

import { useEffect, useState } from "react";
import { api } from "./api";
import { Diverging } from "./charts";
import { KIND_LABEL, PriceVolume, kindColor, type PBar, type PEvent } from "./research-charts";
import { Card, DataTable, Empty, Kpi, Loading, RANGES, Seg, type Col, type RangeId } from "./ui";

export type Src = { source: string; label: string };
export type Sent = { score: number; label: string; positive: string[]; negative: string[] };
export type Reaction = {
  event_id: number; kind: string; title: string; date: string; trading_day: string; metric: string; expected: string | null; actual: string | null;
  surprise_pct: number | null; pre_drift_pct: number | null; day_pct: number | null; short_pct: number | null; excess_short_pct: number | null;
  volume_ratio: number | null; sentiment: Sent | null; reading: string;
};
export type KindSum = { kind: string; count: number; avg_day_pct: number | null; avg_short_pct: number | null; avg_volume_ratio: number | null; up_share_pct: number | null };
export type Behaviour = {
  symbol: string; price_sources: Src[]; event_sources: Src[]; bars: number; from: string | null; to: string | null;
  regime: { label: string; ratio: number | null; recent_avg: number | null; base_avg: number | null };
  spikes: { day: string; volume: number; avg_volume: number; z: number; move_pct: number | null; explained: boolean }[];
  reactions: Reaction[]; by_kind: KindSum[]; insights: string[]; method: string;
};

export const signed = (v: number | null | undefined, d = 1, suf = "%") => (v == null ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(d)}${suf}`);
export const toneN = (v: number | null | undefined) => (v == null || v === 0 ? "" : v > 0 ? "pos" : "neg");
export const day = (s: string | null) => (s ? new Date(s.length === 10 ? s + "T00:00:00" : s).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "—");

/** Every research screen says where its numbers came from; sample data is flagged loudly. */
export function Sources({ items, what = "Data" }: { items: Src[]; what?: string }) {
  if (items.length === 0) return <span className="chip warn">{what}: none stored</span>;
  return <>{items.map((s) => <span key={s.source} className={`chip ${s.source === "sample" || s.source === "ai" || s.source === "rules" ? "warn" : ""}`} title={s.source === "sample" ? "Fictional demo data, not real market or company data" : undefined}>{what}: {s.label}</span>)}</>;
}

export function SentChip({ s }: { s: Sent | null }) {
  if (!s) return null;
  const cls = s.label === "positive" ? "good" : s.label === "negative" ? "bad" : "";
  const why = [...s.positive.map((w) => `+${w}`), ...s.negative.map((w) => `−${w}`)].join(", ");
  return <span className={`chip ${cls}`} title={why ? `Lexicon words: ${why}` : "No lexicon words found"}>{s.label} {s.score !== 0 && `(${s.score > 0 ? "+" : ""}${s.score.toFixed(2)})`}</span>;
}

export function KindDot({ kind }: { kind: string }) {
  return <span className="nowrap"><span className="swatch" style={{ background: kindColor(kind), borderRadius: "50%" }} /> {KIND_LABEL[kind] ?? kind}</span>;
}

const REGIME: Record<string, string> = { elevated: "Elevated activity", subdued: "Subdued activity", normal: "Normal activity", unknown: "Not enough history" };

export function BehaviourPanel({ symbol }: { symbol: string }) {
  const [b, setB] = useState<Behaviour | null>(null);
  const [p, setP] = useState<{ bars: PBar[]; events: PEvent[] } | null>(null);
  const [range, setRange] = useState<RangeId>("365");
  const [kind, setKind] = useState("all");
  const [err, setErr] = useState("");
  useEffect(() => {
    setB(null); setErr("");
    api<Behaviour>(`/companies/${symbol}/behaviour`).then(setB).catch((e) => setErr(e.message));
  }, [symbol]);
  useEffect(() => {
    setP(null);
    const days = Math.min(2000, Number(range));
    api<{ bars: PBar[]; events: PEvent[] }>(`/companies/${symbol}/prices?days=${Math.max(30, days)}`).then(setP).catch(() => setP({ bars: [], events: [] }));
  }, [symbol, range]);
  if (err) return <div className="error">{err}</div>;
  if (!b) return <Loading what="Analysing investor behaviour" />;
  const kinds = Array.from(new Set(b.reactions.map((r) => r.kind)));
  const rows = b.reactions.filter((r) => kind === "all" || r.kind === kind).slice().reverse();
  const cols: Col<Reaction>[] = [
    { key: "d", label: "Date", align: "l", sort: (r) => r.trading_day, render: (r) => day(r.trading_day) },
    { key: "k", label: "Event", align: "l", sort: (r) => r.kind, render: (r) => <span className="wrap" style={{ display: "block", minWidth: 220, maxWidth: 360 }}><KindDot kind={r.kind} /> · {r.title} {r.kind === "news" && <SentChip s={r.sentiment} />}</span> },
    { key: "s", label: "Surprise", title: "(actual − expected) / |expected|", sort: (r) => r.surprise_pct, td: (r) => toneN(r.surprise_pct), render: (r) => r.surprise_pct == null ? "—" : <span title={`${r.metric}: expected ${r.expected}, actual ${r.actual}`}>{signed(r.surprise_pct)}</span> },
    { key: "pre", label: "Week before", title: "Close D−6 → D−1", sort: (r) => r.pre_drift_pct, td: (r) => toneN(r.pre_drift_pct), render: (r) => signed(r.pre_drift_pct) },
    { key: "day", label: "Day", title: "Close D−1 → D", sort: (r) => r.day_pct, td: (r) => toneN(r.day_pct), render: (r) => signed(r.day_pct) },
    { key: "wk", label: "Week after", title: "Close D−1 → D+5", sort: (r) => r.short_pct, td: (r) => toneN(r.short_pct), render: (r) => signed(r.short_pct) },
    { key: "v", label: "Volume", title: "Mean volume D..D+2 vs prior 20 days", sort: (r) => r.volume_ratio, render: (r) => (r.volume_ratio == null ? "—" : `${r.volume_ratio.toFixed(1)}×`) },
  ];
  const last = b.spikes.filter((s) => !s.explained).slice(-1)[0];
  return (
    <>
      <div className="row" style={{ gap: 6, margin: "0 0 10px" }}><Sources items={b.price_sources} what="Prices" /><Sources items={b.event_sources} what="Events" /></div>
      <div className="kpis">
        <Kpi label="Trading activity" value={REGIME[b.regime.label]} tone={b.regime.label === "elevated" ? "flag" : ""} sub={b.regime.ratio != null ? `Last 20 days ${b.regime.ratio.toFixed(2)}× the prior 120` : undefined} />
        <Kpi label="Volume spikes" value={b.spikes.length} sub={`${b.spikes.filter((s) => !s.explained).length} with no recorded event`} />
        <Kpi label="Events analysed" value={b.reactions.length} sub={kinds.map((k) => KIND_LABEL[k] ?? k).join(" · ") || "None recorded"} />
        <Kpi label="Latest unexplained spike" value={last ? day(last.day) : "—"} sub={last ? `${last.z.toFixed(1)}σ · price ${signed(last.move_pct)}` : "None"} tone={last ? "flag" : ""} />
      </div>
      <Card title="Price, volume and events" meta="Hover a coloured dot for the event; orange volume bars are spikes"
        actions={<Seg label="Date range" options={RANGES.map((r) => ({ id: r.id, label: r.label }))} value={range} onChange={setRange} />}>
        {!p ? <Loading /> : <PriceVolume bars={p.bars} events={p.events} spikes={b.spikes.map((s) => s.day)} />}
      </Card>
      <div className="grid cols-2">
        <Card title="What the data shows" meta="Generated from the numbers below; each line can be checked against them">
          {b.insights.length === 0 ? <p className="muted">Not enough events or history for patterns yet.</p>
            : <ul className="insights">{b.insights.map((x, i) => <li key={i}>{x}</li>)}</ul>}
        </Card>
        <Card title="Average week-after move by event type" meta="Close the day before → five sessions after">
          {b.by_kind.length === 0 ? <Empty title="No events recorded" /> : <>
            <Diverging fmt={(v) => signed(Number(v))} items={b.by_kind.filter((k) => k.avg_short_pct != null).map((k) => ({ key: k.kind, label: `${KIND_LABEL[k.kind] ?? k.kind} (${k.count})`, v: String(k.avg_short_pct) }))} />
            <p className="small muted" style={{ marginBottom: 0 }}>{b.by_kind.map((k) => `${KIND_LABEL[k.kind] ?? k.kind}: up after ${k.up_share_pct ?? "—"}% of events, ${k.avg_volume_ratio ?? "—"}× volume`).join(" · ")}</p>
          </>}
        </Card>
      </div>
      <Card title="Reaction to each event" flush meta="Expectations vs outcome, and how the price and volume responded"
        actions={kinds.length > 1 ? <Seg label="Event type" value={kind} onChange={setKind} options={[{ id: "all", label: "All" }, ...kinds.map((k) => ({ id: k, label: KIND_LABEL[k] ?? k }))]} /> : undefined}>
        <DataTable rows={rows} cols={cols} rowKey={(r) => `${r.event_id}-${r.date}`} initial={{ key: "d", dir: -1 }}
          expand={(r) => <p style={{ margin: 0 }}>{r.reading}{r.excess_short_pct != null && ` Versus the benchmark: ${signed(r.excess_short_pct)}.`}</p>}
          empty={<Empty title="No events recorded for this company">Add results, dividends and news under Research → Companies, or upload a CSV.</Empty>} />
      </Card>
      <p className="small muted">{b.method}</p>
    </>
  );
}

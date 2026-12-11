"use client";

import Link from "next/link";
import { useSearchParams, useRouter } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api, type Summary } from "@/lib/api";
import { pct } from "@/lib/format";
import { BehaviourPanel, KindDot, Sources, day, signed, toneN, type Reaction, type Src } from "@/lib/research";
import { CorrMatrix } from "@/lib/research-charts";
import { Card, DataTable, Empty, Loading, PageHeader, type Col } from "@/lib/ui";

type Holding = {
  symbol: string; weight: string; regime: string; volume_ratio: number | null; spikes_90d: number; unexplained_spikes: number;
  last_spike: { day: string; z: number; move_pct: number | null } | null; last_event: Reaction | null; insights: string[];
};
type PB = { holdings: Holding[]; symbols: string[]; correlation_60d: (number | null)[][]; price_sources: Src[] };

export default function BehaviourPage() {
  return <Suspense fallback={<Loading />}><Behaviour /></Suspense>;
}

function Behaviour() {
  const params = useSearchParams();
  const router = useRouter();
  const [ports, setPorts] = useState<Summary[] | null>(null);
  const pid = params.get("portfolio") ?? (ports?.[0] ? String(ports[0].id) : null);
  const sym = params.get("symbol");
  const [pb, setPb] = useState<PB | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api<Summary[]>("/portfolios").then(setPorts).catch((e) => setErr(e.message)); }, []);
  useEffect(() => { if (pid) { setPb(null); api<PB>(`/portfolios/${pid}/behaviour`).then(setPb).catch((e) => setErr(e.message)); } }, [pid]);
  const go = (q: Record<string, string>) => router.replace(`/behaviour?${new URLSearchParams({ ...(pid ? { portfolio: pid } : {}), ...(sym ? { symbol: sym } : {}), ...q })}`);

  if (err) return <div className="error">{err}</div>;
  if (!ports) return <Loading />;
  const cols: Col<Holding>[] = [
    { key: "s", label: "Stock", align: "l", sort: (r) => r.symbol, render: (r) => <button className="link sym" onClick={() => go({ symbol: r.symbol })}>{r.symbol}</button> },
    { key: "w", label: "Weight", sort: (r) => Number(r.weight), render: (r) => pct(r.weight) },
    { key: "g", label: "Activity", align: "l", sort: (r) => r.volume_ratio, render: (r) => <span className={r.regime === "elevated" ? "flag" : r.regime === "subdued" ? "muted" : ""}>{r.regime}{r.volume_ratio != null && ` · ${r.volume_ratio.toFixed(2)}×`}</span> },
    { key: "sp", label: "Spikes (90d)", sort: (r) => r.spikes_90d, render: (r) => r.spikes_90d },
    { key: "u", label: "Unexplained", title: "Volume spikes with no recorded event nearby", sort: (r) => r.unexplained_spikes, td: (r) => (r.unexplained_spikes ? "flag" : ""), render: (r) => r.unexplained_spikes },
    { key: "e", label: "Latest event", align: "l", sort: (r) => r.last_event?.trading_day ?? null, render: (r) => r.last_event ? <span className="wrap" style={{ display: "block", maxWidth: 300 }}><KindDot kind={r.last_event.kind} /> · {r.last_event.title}<span className="subline">{day(r.last_event.trading_day)}</span></span> : <span className="muted">None recorded</span> },
    { key: "d", label: "Day", sort: (r) => r.last_event?.day_pct ?? null, td: (r) => toneN(r.last_event?.day_pct), render: (r) => signed(r.last_event?.day_pct) },
    { key: "wk", label: "Week after", sort: (r) => r.last_event?.short_pct ?? null, td: (r) => toneN(r.last_event?.short_pct), render: (r) => signed(r.last_event?.short_pct) },
  ];
  return (
    <>
      <PageHeader title="Behavioural analytics" sub="How investors reacted to results, dividends and news: volume, price moves, expectations vs outcomes. Descriptive, not predictive."
        actions={<select aria-label="Portfolio" value={pid ?? ""} onChange={(e) => router.replace(`/behaviour?portfolio=${e.target.value}`)}>{ports.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>} />
      {!pb ? <Loading what="Analysing holdings" /> : <>
        <div className="row" style={{ gap: 6, marginBottom: 10 }}><Sources items={pb.price_sources} what="Prices" /></div>
        <Card title="Holdings at a glance" flush meta="Click a stock for its full behaviour profile. Expand a row for the top insights.">
          <DataTable rows={pb.holdings} cols={cols} rowKey={(r) => r.symbol} initial={{ key: "w", dir: -1 }} onRow={(r) => go({ symbol: r.symbol })}
            expand={(r) => r.insights.length ? <ul className="insights">{r.insights.map((x, i) => <li key={i}>{x}</li>)}</ul> : <span className="muted">No patterns yet.</span>}
            empty={<Empty title="No holdings" />} />
        </Card>
        {pb.symbols.length > 1 && <Card title="Do the holdings move together?" meta="Correlation of daily returns, last 60 sessions">
          <CorrMatrix symbols={pb.symbols} matrix={pb.correlation_60d} caption="High positive values mean less diversification." />
        </Card>}
        {sym && <>
          <h2 style={{ margin: "24px 0 8px" }}>{sym} <Link href={`/research/${sym}`} className="small" style={{ fontWeight: 400 }}>Full research →</Link></h2>
          <BehaviourPanel symbol={sym} key={sym} />
        </>}
      </>}
    </>
  );
}

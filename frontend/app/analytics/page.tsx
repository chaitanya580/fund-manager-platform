"use client";

import { useEffect, useState } from "react";
import { api, type Detail, type Overview, type Perf } from "@/lib/api";
import { Diverging, SampleNote, ValueChart } from "@/lib/charts";
import { pct, pp, rupees, shortDate, tone } from "@/lib/format";
import { Card, DataTable, Empty, Kpi, Loading, PageHeader, RANGES, Seg, type RangeId } from "@/lib/ui";

type H = { symbol: string; qty: number; invested: string; market_value: string; unrealised: string; unrealised_pct: string; realised: string; weight: string; deviation?: string | null; target?: string | null };

export default function AnalyticsPage() {
  const [o, setO] = useState<Overview | null>(null);
  const [sel, setSel] = useState("all");
  const [range, setRange] = useState<RangeId>("365");
  const [perf, setPerf] = useState<Perf | null>(null);
  const [det, setDet] = useState<Detail | null>(null);
  const [error, setError] = useState("");

  useEffect(() => { api<Overview>("/overview").then(setO).catch((e) => setError(e.message)); }, []);
  useEffect(() => {
    setPerf(null);
    api<Perf>(sel === "all" ? `/performance?days=${range}` : `/portfolios/${sel}/performance?days=${range}`).then(setPerf).catch((e) => setError(e.message));
  }, [sel, range]);
  useEffect(() => { setDet(null); if (sel !== "all") api<Detail>(`/portfolios/${sel}`).then(setDet).catch((e) => setError(e.message)); }, [sel]);

  if (error) return <div className="error">{error}</div>;
  if (!o) return <Loading what="Loading analytics" />;
  const rows: H[] | null = sel === "all" ? o.holdings : det ? det.valuation.rows.filter((r) => r.qty > 0 || Number(r.realised) !== 0) : null;
  const sm = perf?.summary;

  return (
    <>
      <PageHeader title="Analytics" sub="Returns, profit and loss attribution and allocation drift, rebuilt from the trade ledger."
        actions={<>
          <select className="inline" value={sel} onChange={(e) => setSel(e.target.value)} aria-label="Portfolio">
            <option value="all">All portfolios</option>
            {o.portfolios.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <Seg label="Date range" options={RANGES.map((r) => ({ id: r.id, label: r.label }))} value={range} onChange={setRange} />
        </>} />
      <div className="kpis">
        <Kpi label="Time-weighted return" value={sm?.twr_pct != null ? pct(sm.twr_pct, true) : "—"} tone={tone(sm?.twr_pct)}
          sub={sm?.start_day ? `${shortDate(sm.start_day)} – ${shortDate(sm.end_day!)}` : "Selected period"} title="Daily returns chained; deposits and withdrawals don't count as performance" />
        <Kpi label="Gain in period" value={sm?.change != null ? rupees(sm.change) : "—"} tone={tone(sm?.change)} sub="Value change less money added" />
        <Kpi label="Overall return" value={sm?.overall_return_pct != null ? pct(sm.overall_return_pct, true) : "—"} tone={tone(sm?.overall_return_pct)} sub="Since inception, on net money invested" />
        <Kpi label="Value at end" value={sm?.end_value ? rupees(sm.end_value) : "—"} sub={sm?.start_value ? `from ${rupees(sm.start_value)}` : undefined} />
      </div>

      <Card title="Value over time" actions={perf && <SampleNote sources={perf.sources} />}
        meta="Each day: shares held that day × that day's close + cash. Days with a missing close are left out.">
        {!perf ? <Loading /> : <ValueChart points={perf.points} height={300} />}
      </Card>

      {!rows ? <Loading /> : rows.length === 0 ? <Card><Empty title="No holdings to analyse" /></Card> : <>
        <div className="grid cols-2 section-gap">
          <Card title="Unrealised P&L by holding" meta="Market value − average cost">
            <Diverging fmt={(v) => rupees(v)} items={[...rows].filter((r) => r.qty > 0).sort((a, b) => Number(b.unrealised) - Number(a.unrealised)).map((r) => ({ key: r.symbol, label: r.symbol, v: r.unrealised }))} />
          </Card>
          <Card title="Realised P&L by holding" meta="Booked on sells, average cost">
            {rows.every((r) => Number(r.realised) === 0) ? <Empty title="Nothing realised yet">Realised profit appears after a sell is recorded in the ledger.</Empty> :
              <Diverging fmt={(v) => rupees(v)} items={rows.filter((r) => Number(r.realised) !== 0).map((r) => ({ key: r.symbol, label: r.symbol, v: r.realised }))} />}
          </Card>
        </div>
        {det && <Card title="Drift from target" meta={`Weight − target, percentage points · band ±${Number(det.valuation.band_pp).toFixed(2)} pp`}>
          <Diverging fmt={(v) => pp(v)} items={[...det.valuation.rows, det.valuation.cash].filter((r) => r.deviation != null)
            .map((r) => ({ key: r.symbol, label: r.symbol === "CASH" ? "Cash" : r.symbol, v: r.deviation! }))} />
        </Card>}
        <Card title="Holding returns" flush>
          <DataTable rows={rows} rowKey={(r) => r.symbol} initial={{ key: "ret", dir: -1 }} cols={[
            { key: "sym", label: "Symbol", align: "l", sort: (r) => r.symbol, render: (r) => <span className="sym">{r.symbol}</span> },
            { key: "qty", label: "Qty", sort: (r) => r.qty, render: (r) => r.qty },
            { key: "inv", label: "Invested", sort: (r) => Number(r.invested), render: (r) => rupees(r.invested) },
            { key: "mv", label: "Market value", sort: (r) => Number(r.market_value), render: (r) => rupees(r.market_value) },
            { key: "un", label: "Unrealised", sort: (r) => Number(r.unrealised), td: (r) => tone(r.unrealised), render: (r) => rupees(r.unrealised) },
            { key: "ret", label: "Return", sort: (r) => Number(r.unrealised_pct), td: (r) => tone(r.unrealised_pct), render: (r) => pct(r.unrealised_pct, true) },
            { key: "re", label: "Realised", sort: (r) => Number(r.realised), td: (r) => tone(r.realised), render: (r) => rupees(r.realised) },
            { key: "w", label: "Weight", sort: (r) => Number(r.weight), render: (r) => pct(r.weight) },
          ]} />
        </Card>
      </>}
    </>
  );
}

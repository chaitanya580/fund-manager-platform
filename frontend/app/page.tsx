"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { api, type Activity, type Detail, type Overview, type Perf, type PropSummary } from "@/lib/api";
import { Allocation, Diverging, SampleNote, ValueChart, type Slice } from "@/lib/charts";
import { pct, rupees, shortDate, tone } from "@/lib/format";
import { PortfolioTable } from "@/lib/portfolio-table";
import { useMe } from "@/lib/session";
import { Badge, Card, Empty, Kpi, Loading, PageHeader, RANGES, Seg, proposalStatus, type RangeId } from "@/lib/ui";

type H = { symbol: string; qty: number; invested: string; market_value: string; unrealised: string; unrealised_pct: string; weight: string; target?: string | null };

export default function Dashboard() {
  const me = useMe();
  const [o, setO] = useState<Overview | null>(null);
  const [sel, setSel] = useState<string>("all");
  const [range, setRange] = useState<RangeId>("365");
  const [det, setDet] = useState<Detail | null>(null);
  const [perf, setPerf] = useState<Perf | null>(null);
  const [acts, setActs] = useState<Activity[] | null>(null);
  const [props, setProps] = useState<PropSummary[] | null>(null);
  const [error, setError] = useState("");
  const staff = me?.role !== "client";

  useEffect(() => {
    api<Overview>("/overview").then(setO).catch((e) => setError(e.message));
    api<PropSummary[]>("/proposals?status=open").then(setProps).catch(() => setProps([]));
    if (staff) api<Activity[]>("/activity?limit=10").then(setActs).catch(() => setActs([]));
  }, [staff]);
  useEffect(() => {
    setDet(null);
    if (sel !== "all") api<Detail>(`/portfolios/${sel}`).then(setDet).catch((e) => setError(e.message));
  }, [sel]);
  useEffect(() => {
    setPerf(null);
    api<Perf>(sel === "all" ? `/performance?days=${range}` : `/portfolios/${sel}/performance?days=${range}`)
      .then(setPerf).catch(() => setPerf({ points: [], summary: {} as Perf["summary"], sources: [] }));
  }, [sel, range]);

  // The numbers for the chosen scope: firm totals, or one portfolio's valuation.
  const scope = useMemo(() => {
    if (!o) return null;
    if (sel === "all") return {
      total: o.aum, invested: o.equity_invested, mv: o.equity_value, unreal: o.unrealised, unrealPct: o.unrealised_pct,
      realised: o.realised, cash: o.cash, cashPct: o.cash_pct, holdings: o.holdings as H[], hasTargets: false,
    };
    if (!det) return null;
    const v = det.valuation;
    return {
      total: v.total_value, invested: v.equity_invested, mv: v.equity_value, unreal: v.unrealised, unrealPct: v.unrealised_pct,
      realised: v.realised, cash: v.cash.market_value, cashPct: v.cash.weight, holdings: v.rows.filter((r) => r.qty > 0) as H[], hasTargets: true,
    };
  }, [o, det, sel]);

  if (error && !o) return <div className="error">{error}</div>;
  if (!o) return <Loading what="Loading dashboard" />;
  const sm = perf?.summary;
  const name = sel === "all" ? "All portfolios" : o.portfolios.find((p) => String(p.id) === sel)?.name;
  const missing = sel === "all" ? o.missing_prices > 0 : (det?.valuation.missing_prices.length ?? 0) > 0;

  return (
    <>
      <PageHeader title="Dashboard" sub={`${name} · values at ${o.portfolios[0]?.price_source === "mock" ? "mock (development) prices" : "latest prices"}`}
        actions={<>
          <select className="inline" value={sel} onChange={(e) => setSel(e.target.value)} aria-label="Portfolio">
            <option value="all">All portfolios ({o.portfolios.length})</option>
            {o.portfolios.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <Seg label="Date range" options={RANGES.map((r) => ({ id: r.id, label: r.label }))} value={range} onChange={setRange} />
        </>} />
      {missing && <div className="note">Some holdings have no live price and are valued at cost. See the portfolio for details.</div>}

      {!scope ? <Loading /> : <>
        <div className="kpis">
          <Kpi label="Total AUM" value={rupees(scope.total)} sub={<>{o.portfolios.length > 1 && sel === "all" ? `${o.portfolios.length} portfolios` : "Holdings + cash"}</>} />
          <Kpi label="Invested capital" value={rupees(scope.invested)} sub="Cost of shares held (average cost)" />
          <Kpi label="Market value" value={rupees(scope.mv)} sub="Shares held at current prices" />
          <Kpi label="Unrealised P&L" value={rupees(scope.unreal)} tone={tone(scope.unreal)} sub={<span className={tone(scope.unrealPct)}>{pct(scope.unrealPct, true)} on cost</span>} />
          <Kpi label="Realised P&L" value={rupees(scope.realised)} tone={tone(scope.realised)} sub="Booked on sells (average cost)" />
          <Kpi label="Cash" value={rupees(scope.cash)} sub={`${pct(scope.cashPct)} of the portfolio`} />
          <Kpi label="Daily return" value={sm?.daily_return_pct != null ? pct(sm.daily_return_pct, true) : "—"} tone={tone(sm?.daily_return_pct)}
            sub={sm?.daily_change != null ? <span className={tone(sm.daily_change)}>{rupees(sm.daily_change)} vs previous close</span> : "Needs two days of closes"} />
          <Kpi label="Overall return" value={sm?.overall_return_pct != null ? pct(sm.overall_return_pct, true) : "—"} tone={tone(sm?.overall_return_pct)}
            title="(Value − net money invested) ÷ net money invested" sub={sm?.contributions ? `On ${rupees(sm.contributions)} net invested` : "No deposits recorded"} />
        </div>

        <div className="grid cols-2-1 section-gap">
          <Card title="Performance" meta={sm?.twr_pct != null ? <>Time-weighted return over the period: <b className={tone(sm.twr_pct)}>{pct(sm.twr_pct, true)}</b> · {shortDate(sm.start_day!)} – {shortDate(sm.end_day!)}</> : "Value rebuilt daily from the trade ledger and closing prices"}
            actions={perf && <SampleNote sources={perf.sources} />}>
            {!perf ? <Loading /> : <ValueChart points={perf.points} />}
          </Card>
          <Card title="Asset allocation" meta={scope.hasTargets ? "Weight of total value; tick = target" : "Weight of total AUM, all portfolios"}>
            {scope.holdings.length === 0 ? <Empty title="No holdings" /> :
              <Allocation showTarget={scope.hasTargets} items={[
                ...scope.holdings.map((h): Slice => ({ key: h.symbol, label: h.symbol, pct: h.weight, value: h.market_value, target: h.target ?? null })),
                { key: "CASH", label: "Cash", pct: scope.cashPct, value: scope.cash, cash: true, target: det?.valuation.cash.target ?? null },
              ]} />}
            <h3 style={{ marginTop: 18 }}>Sector allocation</h3>
            <p className="small muted" style={{ margin: 0 }}>No sector classification is configured, so every holding is <b>Unclassified</b>. Sector data needs a reference source (for example the exchange&apos;s industry classification); it isn&apos;t guessed.</p>
          </Card>
        </div>

        <div className="grid cols-3 section-gap">
          <Card title="Top gainers & losers" meta="Unrealised return on cost">
            {scope.holdings.length === 0 ? <Empty title="No holdings" /> :
              <Diverging fmt={(v) => pct(v, true)} items={[...scope.holdings].sort((a, b) => Number(b.unrealised_pct) - Number(a.unrealised_pct))
                .map((h) => ({ key: h.symbol, label: h.symbol, v: h.unrealised_pct }))} />}
          </Card>
          <Card title="Largest holdings" meta="By market value">
            <div className="list-rows">
              {[...scope.holdings].sort((a, b) => Number(b.market_value) - Number(a.market_value)).slice(0, 6).map((h) => (
                <div key={h.symbol}><span><b>{h.symbol}</b> <span className="muted small">{h.qty} sh</span></span><span>{rupees(h.market_value)} <span className="muted small">· {pct(h.weight)}</span></span></div>))}
            </div>
          </Card>
          <Concentration holdings={scope.holdings} cashPct={scope.cashPct} />
        </div>

        <div className="grid cols-2">
          <Card title="Pending proposals & approvals" actions={<Link href="/proposals" className="small">View all →</Link>} flush>
            {!props ? <Loading /> : props.length === 0 ? <Empty title="Nothing waiting">Proposals created from the simulators and rules appear here.</Empty> : (
              <div className="table-wrap"><table>
                <thead><tr><th className="l">Proposal</th><th className="l">Portfolio</th><th className="l">Status</th><th>Value</th></tr></thead>
                <tbody>{props.filter((p) => sel === "all" || String(p.portfolio_id) === sel).slice(0, 6).map((p) => (
                  <tr key={p.id}><td className="l"><Link href={`/proposals/${p.id}`}>#{p.id} {p.kind_label}</Link></td><td className="l">{p.portfolio}</td>
                    <td className="l"><Badge status={proposalStatus(p)} /></td><td>{rupees(p.value)}</td></tr>))}</tbody>
              </table></div>)}
          </Card>
          {staff && <Card title="Recent transactions" actions={<Link href="/orders?tab=ledger" className="small">Trade ledger →</Link>} flush>
            {!acts ? <Loading /> : acts.length === 0 ? <Empty title="No transactions yet" /> : (
              <div className="table-wrap"><table>
                <thead><tr><th className="l">Date</th><th className="l">Portfolio</th><th className="l">Entry</th><th>Amount</th></tr></thead>
                <tbody>{acts.filter((a) => sel === "all" || String(a.portfolio_id) === sel).slice(0, 8).map((a) => (
                  <tr key={`${a.type}${a.id}`}><td className="l">{shortDate(a.on)}</td><td className="l">{a.portfolio}</td>
                    <td className="l">{a.type === "trade" ? <><span className={`side ${a.side}`}>{a.side}</span> {a.qty} {a.symbol} @ {rupees(a.price)}</> : <span style={{ textTransform: "capitalize" }}>{a.kind}</span>}</td>
                    <td className={a.type === "cash" ? (a.kind === "withdrawal" || a.kind === "charge" ? "neg" : "pos") : ""}>{rupees(a.amount)}</td></tr>))}</tbody>
              </table></div>)}
          </Card>}
        </div>

        {sel === "all" && <Card title="Portfolios" flush className="" actions={<Link href="/portfolios" className="small">All portfolios →</Link>}>
          <PortfolioTable o={o} />
        </Card>}
      </>}
    </>
  );
}

function Concentration({ holdings, cashPct }: { holdings: H[]; cashPct: string }) {
  const w = holdings.map((h) => Number(h.weight)).sort((a, b) => b - a);
  const top1 = w[0] ?? 0, top3 = w.slice(0, 3).reduce((a, b) => a + b, 0);
  // Effective number of holdings = 1 / Σ(share of equity)²: 1 = one stock, N = N equal stocks.
  const eq = w.reduce((a, b) => a + b, 0);
  const eff = eq > 0 ? 1 / w.reduce((a, b) => a + (b / eq) ** 2, 0) : 0;
  return (
    <Card title="Concentration" meta="Share of total value">
      <div className="list-rows">
        <div><span>Largest single holding</span><b>{top1.toFixed(2)}%</b></div>
        <div><span>Top 3 holdings</span><b>{top3.toFixed(2)}%</b></div>
        <div><span>Holdings</span><b>{holdings.length}</b></div>
        <div title="1 ÷ sum of squared equity weights"><span>Effective number of holdings</span><b>{eff ? eff.toFixed(1) : "—"}</b></div>
        <div><span>Cash</span><b>{Number(cashPct).toFixed(2)}%</b></div>
      </div>
    </Card>
  );
}

"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState, type FormEvent } from "react";
import { api, type Detail, type Perf, type Row } from "@/lib/api";
import { Allocation, Diverging, SampleNote, ValueChart, type Slice } from "@/lib/charts";
import { pct, pp, rupees, tone, when } from "@/lib/format";
import { useMe } from "@/lib/session";
import { Simulator, type Preset } from "@/lib/simulator";
import { TaxTab } from "@/lib/tax";
import { TaxRules } from "@/lib/tax-rules";
import { BrokerPanel } from "@/lib/live";
import { Card, DataTable, Empty, Kpi, Loading, PageHeader, PageTabs, RANGES, Seg, type Col, type RangeId } from "@/lib/ui";

type Tab = "holdings" | "performance" | "simulate" | "tax" | "targets" | "ledger" | "broker" | "reports";

export default function PortfolioPage() {
  return <Suspense fallback={<Loading />}><Portfolio /></Suspense>;
}

function Portfolio() {
  const { id } = useParams<{ id: string }>();
  const params = useSearchParams();
  const me = useMe();
  const [d, setD] = useState<Detail | null>(null);
  const [book, setBook] = useState<"real" | "paper">("real");
  const [tab, setTab] = useState<Tab>((params.get("tab") as Tab) || "holdings");
  const [error, setError] = useState("");
  const [preset, setPreset] = useState<Preset | null>(null);
  const load = useCallback(() => {
    api<Detail>(`/portfolios/${id}?book=${book}`).then(setD).catch((e) => setError(e.message));
  }, [id, book]);
  useEffect(load, [load]);

  if (error) return <div className="error">{error}</div>;
  if (!d || !me) return <Loading what="Loading portfolio" />;
  const v = d.valuation;
  const staff = me.role !== "client";
  const simulates = me.role === "fund_manager" || me.role === "analyst";
  const tabs: { id: Tab; label: string }[] = [
    { id: "holdings", label: "Holdings" },
    { id: "performance", label: "Performance" },
    ...(simulates && book === "real" ? [{ id: "simulate" as Tab, label: "Simulate & propose" }] : []),
    ...(staff && book === "real" ? [{ id: "tax" as Tab, label: "Tax" }] : []),
    ...(book === "real" ? [{ id: "targets" as Tab, label: "Targets & limits" }] : []),
    ...(staff ? [{ id: "ledger" as Tab, label: "Ledger" }] : []),
    ...(staff && book === "real" ? [{ id: "broker" as Tab, label: "Broker" }] : []),
    ...(book === "real" ? [{ id: "reports" as Tab, label: "Reports" }] : []),
  ];
  const active = tabs.some((x) => x.id === tab) ? tab : "holdings";

  return (
    <>
      <PageHeader crumbs={<Link href="/portfolios">Portfolios</Link>} title={d.name}
        sub={<>Prices: <span className="chip">{d.price_source === "mock" ? "mock (development)" : d.price_source}</span> as of {when(d.priced_at)} · targets v{d.target_version} · band ±{Number(d.settings.rebalance_band_pp)} pp · cash floor {Number(d.settings.cash_floor_pct)}%</>}
        actions={<>
          <Seg label="Book" value={book} onChange={setBook} options={[{ id: "real", label: "Real book" }, { id: "paper", label: `Paper book${d.paper_fills ? ` (${d.paper_fills})` : ""}` }]} />
          {(me.role === "fund_manager" || me.role === "admin") && <KillSwitch id={id} halted={d.halted} onChange={load} />}
        </>} />
      {book === "paper" && <div className="info">Paper book: the real ledger plus simulated paper fills. Paper trades never touch the real ledger.</div>}
      {d.halted && <div className="error">Trading halted (kill switch): {d.halt_reason}. No orders can be sent.</div>}
      {d.open_breaks > 0 && <div className="error">{d.open_breaks} open reconciliation break(s): new proposals are blocked until resolved. <Link href="/operations">Operations →</Link></div>}
      {d.price_error && <div className="note">{d.price_error}</div>}
      {v.missing_prices.length > 0 && (
        <div className="note">No live price for {v.missing_prices.join(", ")}: valued at cost, and the simulators are disabled.</div>
      )}
      <BrokerCard id={id} />

      <div className="kpis">
        <Kpi label="Portfolio value" value={rupees(v.total_value)} sub="Holdings + cash" />
        <Kpi label="Invested capital" value={rupees(v.equity_invested)} sub={`Market value ${rupees(v.equity_value)}`} />
        <Kpi label="Unrealised P&L" value={rupees(v.unrealised)} tone={tone(v.unrealised)} sub={<span className={tone(v.unrealised_pct)}>{pct(v.unrealised_pct, true)} on cost</span>} />
        <Kpi label="Realised P&L" value={rupees(v.realised)} tone={tone(v.realised)} sub="Average cost basis" />
        <Kpi label="Cash" value={rupees(v.cash.market_value)} sub={`${pct(v.cash.weight)} · target ${pct(v.cash.target)}`} />
        <Kpi label="Max deviation" value={d.max_deviation == null ? "—" : `${Number(d.max_deviation).toFixed(2)} pp`} tone={d.outside_band ? "flag" : ""} sub={d.outside_band ? `${d.outside_band} outside ±${Number(v.band_pp)} pp band` : "All within band"} />
        <Kpi label="Holdings" value={v.rows.filter((r) => r.qty > 0).length} sub={`${v.rows.filter((r) => r.target != null).length} with a target`} />
        <Kpi label="Single-stock limit" value={d.settings.max_stock_pct ? pct(d.settings.max_stock_pct) : "—"} sub="Used in proposal risk checks" />
      </div>

      <PageTabs tabs={tabs} value={active} onChange={setTab} />
      {active === "holdings" && <>
        <Holdings d={d} staff={staff} id={id} onEvaluate={simulates && book === "real" ? (p) => { setPreset({ ...p, nonce: Date.now() }); setTab("simulate"); } : undefined} />
        <div className="grid cols-2">
          <Card title="Allocation" meta="Weight of total value · tick = target">
            <Allocation items={[...v.rows.filter((r) => r.qty > 0 || r.target != null).map((r): Slice => ({ key: r.symbol, label: r.symbol, pct: r.weight, value: r.market_value, target: r.target })),
              { key: "CASH", label: "Cash", pct: v.cash.weight, value: v.cash.market_value, target: v.cash.target, cash: true }]} />
          </Card>
          <Card title="Drift from target" meta={`Weight − target · band ±${Number(v.band_pp).toFixed(2)} pp`}>
            <Diverging fmt={(x) => pp(x)} items={[...v.rows, v.cash].filter((r) => r.deviation != null).map((r) => ({ key: r.symbol, label: r.symbol === "CASH" ? "Cash" : r.symbol, v: r.deviation! }))} />
          </Card>
        </div>
      </>}
      {active === "performance" && <PerfTab id={id} />}
      {active === "simulate" && <Simulator id={id} symbols={v.rows.map((r) => r.symbol)} disabled={v.missing_prices.length > 0 || d.open_breaks > 0} preset={preset} />}
      {active === "tax" && <>
        <TaxTab id={id} symbols={v.rows.map((r) => ({ symbol: r.symbol, qty: r.qty, ltp: r.ltp }))} />
        <TaxRules canAdd={me.role === "fund_manager" || me.role === "admin"} canVerify={me.role === "admin"} />
      </>}
      {active === "targets" && (d.can_edit ? <TargetsEditor d={d} id={id} onSaved={load} /> : <Card title="Targets"><p className="muted">Only a fund manager can change targets.</p></Card>)}
      {active === "ledger" && <>
        {d.can_edit && book === "real" && <><RecordForms id={id} onSaved={load} /><ImportTrades id={id} onSaved={load} /></>}
        <Trades id={id} key={d.total_value + d.target_version} />
      </>}
      {active === "broker" && <BrokerPanel pid={Number(id)} role={me.role} />}
      {active === "reports" && <Reports id={id} />}
    </>
  );
}

function PerfTab({ id }: { id: string }) {
  const [range, setRange] = useState<RangeId>("365");
  const [p, setP] = useState<Perf | null>(null);
  useEffect(() => { setP(null); api<Perf>(`/portfolios/${id}/performance?days=${range}`).then(setP).catch(() => setP({ points: [], sources: [], summary: {} as Perf["summary"] })); }, [id, range]);
  const sm = p?.summary;
  return (
    <Card title="Value over time" meta={sm?.twr_pct != null ? <>Time-weighted return <b className={tone(sm.twr_pct)}>{pct(sm.twr_pct, true)}</b> · overall return <b className={tone(sm.overall_return_pct)}>{pct(sm.overall_return_pct, true)}</b> · last day <b className={tone(sm.daily_return_pct)}>{pct(sm.daily_return_pct, true)}</b></> : undefined}
      actions={<>{p && <SampleNote sources={p.sources} />}<Seg label="Date range" options={RANGES.map((r) => ({ id: r.id, label: r.label }))} value={range} onChange={setRange} /></>}>
      {!p ? <Loading /> : <ValueChart points={p.points} height={300} />}
    </Card>
  );
}

function Reports({ id }: { id: string }) {
  const now = new Date();
  const thisFy = now.getMonth() >= 3 ? now.getFullYear() : now.getFullYear() - 1;
  const [fy, setFy] = useState(String(thisFy));
  const base = `/api/portfolios/${id}/reports`;
  return (
    <div className="panel">
      <h2>Reports <span className="muted small">(CSV)</span></h2>
      <div className="row" style={{ alignItems: "center" }}>
        <a className="btn secondary" href={`${base}/holdings.csv`}>Holdings &amp; weights</a>
        <a className="btn secondary" href={`${base}/trades.csv`}>Trades</a>
        <a className="btn secondary" href={`${base}/capital-gains.csv?fy=${fy}`}>Capital gains (FIFO)</a>
        <select value={fy} onChange={(e) => setFy(e.target.value)} style={{ width: 150 }}>
          {[0, 1, 2, 3].map((k) => <option key={k} value={thisFy - k}>FY {thisFy - k}–{String(thisFy - k + 1).slice(2)}</option>)}
        </select>
      </div>
      <p className="muted small">Capital gains use FIFO lots and an indicative long/short split (held over 365 days). Have a chartered accountant confirm before filing.</p>
    </div>
  );
}

function KillSwitch({ id, halted, onChange }: { id: string; halted: boolean; onChange: () => void }) {
  const [error, setError] = useState("");
  async function toggle() {
    setError("");
    try {
      if (halted) {
        const hs = await api<{ id: number; portfolio_id: number | null; resumed_at: string | null }[]>("/halts");
        const h = hs.find((x) => x.portfolio_id === Number(id) && !x.resumed_at);
        if (!h) return setError("This portfolio is halted firm-wide; an admin lifts that on the Orders page.");
        await api(`/halts/${h.id}/resume`, { method: "POST" });
      } else {
        const reason = window.prompt("Reason for halting this portfolio?");
        if (!reason) return;
        await api("/halts", { method: "POST", json: { portfolio_id: Number(id), reason } });
      }
      onChange();
    } catch (err) { setError((err as Error).message); }
  }
  return <>
    {error && <span className="error small">{error}</span>}
    <button className={halted ? "secondary" : "danger secondary"} onClick={toggle}>{halted ? "Resume trading" : "Kill switch: halt"}</button>
  </>;
}

type HFilter = "all" | "over" | "under" | "gain" | "loss";

/** Overweight / underweight against target, using the portfolio's rebalance band. */
function position(r: Row, band: number): { label: string; cls: string; dir: 1 | -1 | 0 } {
  if (r.deviation == null) return { label: "No target", cls: "muted", dir: 0 };
  const dv = Number(r.deviation);
  if (dv > band) return { label: "Overweight", cls: "flag", dir: 1 };
  if (dv < -band) return { label: "Underweight", cls: "flag", dir: -1 };
  return { label: dv === 0 ? "On target" : "Within band", cls: "muted", dir: 0 };
}

/** % of the holding to sell to bring weight back to target (weight - target) / weight. */
function trimPct(r: Row): string {
  const w = Number(r.weight), dv = Number(r.deviation);
  return Math.min(100, Math.max(1, Math.floor((dv / w) * 100))).toString();
}

function Holdings({ d, staff, id, onEvaluate }: { d: Detail; staff: boolean; id: string; onEvaluate?: (p: Omit<Preset, "nonce">) => void }) {
  const v = d.valuation;
  const band = Number(v.band_pp);
  const [q, setQ] = useState("");
  const [f, setF] = useState<HFilter>("all");
  const rows = v.rows.filter((r) => r.symbol.toLowerCase().includes(q.toLowerCase()) && (
    f === "all" || (f === "over" && position(r, band).dir === 1) || (f === "under" && position(r, band).dir === -1) || (f === "gain" && Number(r.unrealised) > 0) || (f === "loss" && Number(r.unrealised) < 0)));
  const cols: Col<Row>[] = [
    { key: "sym", label: "Symbol", align: "l", sort: (r) => r.symbol, render: (r) => <span className="sym">{r.symbol}</span> },
    { key: "qty", label: "Qty", sort: (r) => r.qty, render: (r) => r.qty },
    { key: "avg", label: "Avg price", sort: (r) => Number(r.avg_price), render: (r) => rupees(r.avg_price) },
    { key: "ltp", label: "CMP", title: "Current market price (LTP)", sort: (r) => (r.ltp == null ? null : Number(r.ltp)), render: (r) => (r.ltp ? rupees(r.ltp) : <span className="flag">no price</span>) },
    { key: "inv", label: "Invested", sort: (r) => Number(r.invested), render: (r) => rupees(r.invested) },
    { key: "mv", label: "Market value", sort: (r) => Number(r.market_value), render: (r) => rupees(r.market_value) },
    { key: "un", label: "Unrealised P&L", sort: (r) => Number(r.unrealised), td: (r) => tone(r.unrealised), render: (r) => rupees(r.unrealised) },
    { key: "ret", label: "Return", sort: (r) => Number(r.unrealised_pct), td: (r) => tone(r.unrealised_pct), render: (r) => pct(r.unrealised_pct, true) },
    { key: "w", label: "Weight", sort: (r) => Number(r.weight), render: (r) => pct(r.weight) },
    { key: "t", label: "Target", sort: (r) => (r.target == null ? null : Number(r.target)), render: (r) => pct(r.target) },
    { key: "dev", label: "Deviation", title: "Weight − target; ▲ overweight / ▼ underweight when outside the band", sort: (r) => (r.deviation == null ? null : Number(r.deviation)), render: (r) => {
      const ps = position(r, band);
      return <>
        <span className={r.outside_band ? "flag" : ""}>{pp(r.deviation)}</span>
        {ps.dir !== 0 && <span className="subline"><span className="flag" title={`${ps.label}: outside the ±${band} pp band`}>{ps.dir === 1 ? "▲ Over" : "▼ Under"}</span>
          {onEvaluate && ps.dir === 1 && r.qty > 0 && <> · <button className="link small" onClick={(e) => { e.stopPropagation(); onEvaluate({ kind: "percent_trade", legs: [{ symbol: r.symbol, side: "SELL", pct: trimPct(r), basis: "holding" }] }); }} title={`Preview selling ${trimPct(r)}% of the holding to return to target`}>Book profit</button></>}
          {onEvaluate && ps.dir === -1 && <> · <button className="link small" onClick={(e) => { e.stopPropagation(); onEvaluate({ kind: "percent_trade", legs: [{ symbol: r.symbol, side: "BUY", pct: Math.abs(Number(r.deviation)).toFixed(2), basis: "portfolio" }] }); }} title="Preview buying the gap as % of portfolio value">Top up</button></>}
        </span>}
      </>;
    } },
  ];
  return (
    <Card title="Holdings" flush meta={`Weights include cash. ▲ Over / ▼ Under = outside the ±${Number(v.band_pp)} pp band; “Book profit” and “Top up” open a % trade preview.${staff ? " Click a row for tax lots." : ""}`}
      actions={<>
        <input className="search" placeholder="Search symbol" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search holdings" />
        <Seg label="Filter" value={f} onChange={setF} options={[{ id: "all", label: "All" }, { id: "over", label: "Overweight" }, { id: "under", label: "Underweight" }, { id: "gain", label: "Gainers" }, { id: "loss", label: "Losers" }]} />
      </>}>
      <DataTable rows={rows} cols={cols} rowKey={(r) => r.symbol} initial={{ key: "mv", dir: -1 }}
        expand={staff ? (r) => (r.qty ? <Lots id={id} symbol={r.symbol} /> : <span className="muted">Not held yet: target only.</span>) : undefined}
        empty={<Empty title="No holdings match" />}
        footer={<>
          {f === "all" && !q && <tr>
            {staff && <td />}<td className="l"><span className="sym">Cash</span></td><td /><td /><td /><td /><td>{rupees(v.cash.market_value)}</td><td /><td />
            <td>{pct(v.cash.weight)}</td><td>{pct(v.cash.target)}</td>
            <td className={v.cash.outside_band ? "flag" : ""}>{pp(v.cash.deviation)}</td>
          </tr>}
          <tr className="total">
            {staff && <td />}<td className="l">Total</td><td /><td /><td /><td>{rupees(v.equity_invested)}</td>
            <td>{rupees(v.total_value)}</td><td className={tone(v.unrealised)}>{rupees(v.unrealised)}</td>
            <td className={tone(v.unrealised_pct)}>{pct(v.unrealised_pct, true)}</td><td>100.00%</td><td /><td />
          </tr>
        </>} />
    </Card>
  );
}

type Lots = {
  avg_price: string; fifo_avg_price: string; realised_avg: string; realised_fifo: string;
  open_lots: { lot_id: string; opened_at: string; orig_qty: number; open_qty: number; cost_per_share: string }[];
  matches: { sell_trade_id: string; lot_id: string; qty: number; realised_pnl: string; holding_days: number; long_term: boolean }[];
};

function Lots({ id, symbol }: { id: string; symbol: string }) {
  const [l, setL] = useState<Lots | null>(null);
  useEffect(() => { api<Lots>(`/portfolios/${id}/holdings/${symbol}`).then(setL); }, [id, symbol]);
  if (!l) return <span className="muted">Loading lots…</span>;
  return (
    <div className="grid cols-2">
      <div>
        <h3>Open lots (FIFO order)</h3>
        <table>
          <thead><tr><th>Lot</th><th>Bought</th><th>Qty</th><th>Open</th><th>Cost/share</th></tr></thead>
          <tbody>{l.open_lots.map((x) => (
            <tr key={x.lot_id}><td>{x.lot_id}</td><td>{x.opened_at}</td><td>{x.orig_qty}</td><td>{x.open_qty}</td><td>{rupees(x.cost_per_share)}</td></tr>
          ))}</tbody>
        </table>
      </div>
      <div>
        <h3>Average cost vs FIFO</h3>
        <table><tbody>
          <tr><td>Average price</td><td>{rupees(l.avg_price)}</td><td>FIFO average</td><td>{rupees(l.fifo_avg_price)}</td></tr>
          <tr><td>Realised (avg)</td><td className={tone(l.realised_avg)}>{rupees(l.realised_avg)}</td><td>Realised (FIFO)</td><td className={tone(l.realised_fifo)}>{rupees(l.realised_fifo)}</td></tr>
        </tbody></table>
        {l.matches.length > 0 && (
          <table>
            <thead><tr><th>Sale</th><th>From lot</th><th>Qty</th><th>Realised</th><th>Days held</th><th className="l">Term</th></tr></thead>
            <tbody>{l.matches.map((m, i) => (
              <tr key={i}><td>{m.sell_trade_id}</td><td>{m.lot_id}</td><td>{m.qty}</td><td className={tone(m.realised_pnl)}>{rupees(m.realised_pnl)}</td><td>{m.holding_days}</td><td className="l">{m.long_term ? "long" : "short"}</td></tr>
            ))}</tbody>
          </table>
        )}
        <p className="small muted">Long/short term is indicative (over 365 days); a CA must confirm tax treatment.</p>
      </div>
    </div>
  );
}

function TargetsEditor({ d, id, onSaved }: { d: Detail; id: string; onSaved: () => void }) {
  const init = Object.fromEntries(d.valuation.rows.filter((r) => r.target != null).map((r) => [r.symbol, Number(r.target!).toString()]));
  const [t, setT] = useState<Record<string, string>>(init);
  const [cash, setCash] = useState(Number(d.settings.cash_target_pct).toString());
  const [floor, setFloor] = useState(Number(d.settings.cash_floor_pct).toString());
  const [band, setBand] = useState(Number(d.settings.rebalance_band_pp).toString());
  const [add, setAdd] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const sum = Object.values(t).reduce((a, x) => a + (Number(x) || 0), 0) + (Number(cash) || 0);

  async function save(e: FormEvent) {
    e.preventDefault(); setMsg(null);
    try {
      const r = await api<{ version: number }>(`/portfolios/${id}/targets`, { method: "PUT", json: { targets: t, cash_target_pct: cash } });
      await api(`/portfolios/${id}/settings`, { method: "PUT", json: { cash_floor_pct: floor, rebalance_band_pp: band } });
      setMsg({ ok: true, text: `Saved as version ${r.version}.` });
      onSaved();
    } catch (err) { setMsg({ ok: false, text: (err as Error).message }); }
  }

  return (
    <form className="panel" onSubmit={save}>
      <h2>Target allocation <span className="muted small">— each save is a new version</span></h2>
      <div className="row">
        {Object.entries(t).map(([sym, val]) => (
          <div key={sym}><label>{sym} %</label>
            <input className="num" value={val} inputMode="decimal" onChange={(e) => setT({ ...t, [sym]: e.target.value })} /></div>
        ))}
        <div><label>Cash target %</label><input className="num" value={cash} inputMode="decimal" onChange={(e) => setCash(e.target.value)} /></div>
        <div><label>Add stock</label>
          <div className="row" style={{ gap: 4 }}>
            <input className="num" placeholder="SYMBOL" value={add} onChange={(e) => setAdd(e.target.value.toUpperCase())} />
            <button type="button" className="secondary" onClick={() => { if (add && !(add in t)) setT({ ...t, [add]: "0" }); setAdd(""); }}>Add</button>
          </div></div>
      </div>
      <div className="row">
        <div><label>Cash floor %</label><input className="num" value={floor} inputMode="decimal" onChange={(e) => setFloor(e.target.value)} /></div>
        <div><label>Rebalance band (± pp)</label><input className="num" value={band} inputMode="decimal" onChange={(e) => setBand(e.target.value)} /></div>
        <div><span className={Math.abs(sum - 100) < 1e-9 ? "chip good" : "chip warn"}>Total {sum.toFixed(2)}%</span></div>
        <div><button>Save</button></div>
      </div>
      {msg && <div className={msg.ok ? "ok" : "error"}>{msg.text}</div>}
    </form>
  );
}

function RecordForms({ id, onSaved }: { id: string; onSaved: () => void }) {
  const today = new Date().toISOString().slice(0, 10);
  const [tr, setTr] = useState({ symbol: "", side: "BUY", qty: "", price: "", charges: "0", trade_date: today });
  const [cm, setCm] = useState({ kind: "deposit", amount: "", on: today });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  async function addTrade(e: FormEvent) {
    e.preventDefault(); setMsg(null);
    try {
      await api(`/portfolios/${id}/trades`, { method: "POST", json: { ...tr, symbol: tr.symbol.toUpperCase(), qty: Number(tr.qty) } });
      setMsg({ ok: true, text: "Trade recorded." }); setTr({ ...tr, symbol: "", qty: "", price: "" }); onSaved();
    } catch (err) { setMsg({ ok: false, text: (err as Error).message }); }
  }
  async function addCash(e: FormEvent) {
    e.preventDefault(); setMsg(null);
    try {
      await api(`/portfolios/${id}/cash`, { method: "POST", json: cm });
      setMsg({ ok: true, text: "Cash movement recorded." }); setCm({ ...cm, amount: "" }); onSaved();
    } catch (err) { setMsg({ ok: false, text: (err as Error).message }); }
  }

  return (
    <div className="panel">
      <h2>Record history <span className="muted small">— trades that already happened, not orders</span></h2>
      <form className="row" onSubmit={addTrade}>
        <div><label>Symbol</label><input className="num" value={tr.symbol} onChange={(e) => setTr({ ...tr, symbol: e.target.value })} required /></div>
        <div><label>Side</label><select value={tr.side} onChange={(e) => setTr({ ...tr, side: e.target.value })}><option>BUY</option><option>SELL</option></select></div>
        <div><label>Qty</label><input className="num" inputMode="numeric" value={tr.qty} onChange={(e) => setTr({ ...tr, qty: e.target.value })} required /></div>
        <div><label>Price (₹)</label><input className="num" inputMode="decimal" value={tr.price} onChange={(e) => setTr({ ...tr, price: e.target.value })} required /></div>
        <div><label>Charges (₹)</label><input className="num" inputMode="decimal" value={tr.charges} onChange={(e) => setTr({ ...tr, charges: e.target.value })} /></div>
        <div><label>Date</label><input type="date" value={tr.trade_date} max={today} onChange={(e) => setTr({ ...tr, trade_date: e.target.value })} /></div>
        <div><button>Add trade</button></div>
      </form>
      <form className="row" onSubmit={addCash}>
        <div><label>Cash</label><select value={cm.kind} onChange={(e) => setCm({ ...cm, kind: e.target.value })}>
          <option value="deposit">Deposit</option><option value="withdrawal">Withdrawal</option><option value="dividend">Dividend</option><option value="charge">Charge</option></select></div>
        <div><label>Amount (₹)</label><input className="num" inputMode="decimal" value={cm.amount} onChange={(e) => setCm({ ...cm, amount: e.target.value })} required /></div>
        <div><label>Date</label><input type="date" value={cm.on} max={today} onChange={(e) => setCm({ ...cm, on: e.target.value })} /></div>
        <div><button>Add cash movement</button></div>
      </form>
      {msg && <div className={msg.ok ? "ok" : "error"}>{msg.text}</div>}
    </div>
  );
}

type TradeRow = { id: number; ref: string; symbol: string; side: string; qty: number; price: string; charges: string; trade_date: string; source: string };

type ImportRes = { rows: number; saved: boolean; errors: { line: number | null; error: string }[];
  preview: { line: number; ref: string; symbol: string; side: string; qty: number; price: string; charges: string; trade_date: string }[] };

function ImportTrades({ id, onSaved }: { id: string; onSaved: () => void }) {
  const [csv, setCsv] = useState("");
  const [res, setRes] = useState<ImportRes | null>(null);
  const [err, setErr] = useState("");
  async function go(dry: boolean) {
    setErr("");
    try {
      const r = await api<ImportRes>(`/portfolios/${id}/trades/import`, { method: "POST", json: { csv, dry_run: dry } });
      setRes(r); if (r.saved) { setCsv(""); onSaved(); }
    } catch (e) { setErr((e as Error).message); }
  }
  return (
    <Card title="Import past trades (CSV)" meta="Records history only; never places an order. Checked against FIFO; nothing is saved unless every row is valid.">
      <p className="small muted" style={{ marginTop: 0 }}>Columns: <code>symbol, side, qty, price, trade_date</code> (YYYY-MM-DD); optional <code>charges, exchange, ref</code>. A <code>ref</code> (e.g. the contract-note trade id) prevents double imports.</p>
      <div className="row">
        <input type="file" accept=".csv,text/csv" aria-label="CSV file" onChange={async (e) => { const f = e.target.files?.[0]; if (f) { setCsv(await f.text()); setRes(null); } }} />
      </div>
      <textarea rows={5} value={csv} onChange={(e) => { setCsv(e.target.value); setRes(null); }} placeholder={"symbol,side,qty,price,trade_date,charges,ref\nSTOCKA,BUY,10,1200,2025-06-02,15,CN-1001"} style={{ width: "100%", fontFamily: "var(--mono, monospace)", marginTop: 8 }} aria-label="CSV text" />
      <div className="row" style={{ marginTop: 8 }}>
        <button className="secondary" disabled={!csv.trim()} onClick={() => go(true)}>Check</button>
        <button disabled={!res || res.saved || res.errors.length > 0 || res.rows === 0} onClick={() => go(false)}>Import {res && !res.saved && !res.errors.length ? `${res.rows} trades` : ""}</button>
      </div>
      {err && <div className="error">{err}</div>}
      {res?.saved && <div className="ok">Imported {res.rows} trades.</div>}
      {res && res.errors.length > 0 && <div className="error">{res.errors.length} problem(s); nothing saved:<ul style={{ margin: "4px 0 0 18px" }}>{res.errors.slice(0, 20).map((x, i) => <li key={i}>{x.line ? `Line ${x.line}: ` : ""}{x.error}</li>)}</ul></div>}
      {res && !res.saved && res.errors.length === 0 && <div className="table-wrap"><table>
        <thead><tr><th>Line</th><th className="l">Ref</th><th className="l">Date</th><th className="l">Stock</th><th className="l">Side</th><th>Qty</th><th>Price</th><th>Charges</th></tr></thead>
        <tbody>{res.preview.map((x) => <tr key={x.line}><td>{x.line}</td><td className="l small">{x.ref}</td><td className="l">{x.trade_date}</td><td className="l">{x.symbol}</td><td className="l"><span className={`side ${x.side}`}>{x.side}</span></td><td>{x.qty}</td><td>{rupees(x.price)}</td><td>{rupees(x.charges)}</td></tr>)}</tbody>
      </table></div>}
    </Card>
  );
}

function Trades({ id }: { id: string }) {
  const [rows, setRows] = useState<TradeRow[] | null>(null);
  useEffect(() => { api<TradeRow[]>(`/portfolios/${id}/trades`).then(setRows); }, [id]);
  if (!rows) return null;
  return (
    <div className="panel">
      <h2>Trade ledger <span className="muted small">({rows.length} trades)</span></h2>
      {rows.length === 0 ? <Empty title="No trades recorded" /> : <div className="table-wrap"><table>
        <thead><tr><th className="l">Date</th><th className="l">Ref</th><th className="l">Stock</th><th className="l">Side</th><th>Qty</th><th>Price</th><th>Charges</th><th className="l">Source</th></tr></thead>
        <tbody>{rows.map((t) => (
          <tr key={t.id}><td className="l">{t.trade_date}</td><td className="l mono">{t.ref}</td><td className="l"><span className="sym">{t.symbol}</span></td><td className="l"><span className={`side ${t.side}`}>{t.side}</span></td><td>{t.qty}</td><td>{rupees(t.price)}</td><td>{rupees(t.charges)}</td><td className="l"><span className="chip">{t.source}</span></td></tr>
        ))}</tbody>
      </table></div>}
    </div>
  );
}

type Broker = { mode: string; kite_configured: boolean; status: string; broker_user_id: string | null; valid_until: string | null };

function BrokerCard({ id }: { id: string }) {
  const params = useSearchParams();
  const me = useMe();
  const [b, setB] = useState<Broker | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api<Broker>(`/portfolios/${id}/broker`).then(setB).catch(() => {}); }, [id]);
  if (!b || b.mode === "mock") return null;
  const result = params.get("broker");
  const canLink = me && ["admin", "fund_manager", "client"].includes(me.role);

  async function connect() {
    setError("");
    try {
      const r = await api<{ login_url: string }>(`/portfolios/${id}/broker/connect`, { method: "POST" });
      window.location.href = r.login_url;
    } catch (err) { setError((err as Error).message); }
  }

  return (
    <div className="panel row" style={{ alignItems: "center" }}>
      <strong>Zerodha</strong>
      {b.status === "linked"
        ? <span className="chip good">Connected{b.broker_user_id ? ` (${b.broker_user_id})` : ""} until {new Date(b.valid_until!).toLocaleString("en-IN")}</span>
        : <span className="chip warn">{b.status === "expired" ? "Session expired" : "Not connected"}</span>}
      {canLink && b.status !== "linked" && <button onClick={connect} disabled={!b.kite_configured}>Log in to Zerodha</button>}
      {!b.kite_configured && <span className="small muted">Kite Connect keys are not configured.</span>}
      {result && result !== "linked" && <span className="error">Zerodha login {result.replace("_", " ")}.</span>}
      {error && <span className="error">{error}</span>}
    </div>
  );
}

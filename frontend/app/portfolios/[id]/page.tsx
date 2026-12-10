"use client";

import { useParams, useSearchParams } from "next/navigation";
import { Fragment, useCallback, useEffect, useState, type FormEvent } from "react";
import { api, type Detail, type Preview, type Row } from "@/lib/api";
import { pct, pp, rupees, tone } from "@/lib/format";
import { useMe } from "@/lib/session";

export default function PortfolioPage() {
  const { id } = useParams<{ id: string }>();
  const me = useMe();
  const [d, setD] = useState<Detail | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    api<Detail>(`/portfolios/${id}`).then(setD).catch((e) => setError(e.message));
  }, [id]);
  useEffect(load, [load]);

  if (error) return <div className="error">{error}</div>;
  if (!d || !me) return <p className="muted">Loading…</p>;
  const v = d.valuation;
  const staff = me.role !== "client";
  const simulates = me.role === "fund_manager" || me.role === "analyst";

  return (
    <>
      <h1>{d.name}</h1>
      <p className="muted small">
        Prices: <span className="chip">{d.price_source === "mock" ? "mock (development)" : d.price_source}</span>{" "}
        as of {new Date(d.priced_at).toLocaleString("en-IN")} · targets v{d.target_version} ·
        band ±{Number(d.settings.rebalance_band_pp)} pp · cash floor {Number(d.settings.cash_floor_pct)}%
      </p>
      {d.price_error && <div className="note">{d.price_error}</div>}
      {v.missing_prices.length > 0 && (
        <div className="note">No live price for {v.missing_prices.join(", ")}: valued at cost, and the simulators are disabled.</div>
      )}
      <BrokerCard id={id} />

      <div className="kpis">
        <Kpi label="Portfolio value" value={rupees(v.total_value)} />
        <Kpi label="Invested (equity)" value={rupees(v.equity_invested)} />
        <Kpi label="Unrealised P&L" value={`${rupees(v.unrealised)} (${pct(v.unrealised_pct, true)})`} cls={tone(v.unrealised)} />
        <Kpi label="Realised P&L (avg cost)" value={rupees(v.realised)} cls={tone(v.realised)} />
        <Kpi label="Cash" value={`${rupees(v.cash.market_value)} (${pct(v.cash.weight)})`} />
      </div>

      <Holdings d={d} staff={staff} id={id} />
      {simulates && <Simulator id={id} disabled={v.missing_prices.length > 0} />}
      {d.can_edit && <TargetsEditor d={d} id={id} onSaved={load} />}
      {d.can_edit && <RecordForms id={id} onSaved={load} />}
      {staff && <Trades id={id} key={d.total_value + d.target_version} />}
    </>
  );
}

function Kpi({ label, value, cls = "" }: { label: string; value: string; cls?: string }) {
  return <div className="kpi"><div className="label">{label}</div><div className={`value ${cls}`}>{value}</div></div>;
}

function Bar({ r }: { r: Row }) {
  const scale = 60; // % shown at full width
  const w = Math.min(Number(r.weight) / scale * 100, 100);
  const t = r.target == null ? null : Math.min(Number(r.target) / scale * 100, 100);
  return (
    <div className="bar" title={`weight ${pct(r.weight)} · target ${pct(r.target)}`}>
      <div className={`fill ${r.outside_band ? "out" : ""}`} style={{ width: `${w}%` }} />
      {t != null && <div className="tick" style={{ left: `${t}%` }} />}
    </div>
  );
}

function Holdings({ d, staff, id }: { d: Detail; staff: boolean; id: string }) {
  const v = d.valuation;
  const [open, setOpen] = useState<string | null>(null);
  return (
    <div className="panel">
      <h2>Holdings and allocation</h2>
      <table>
        <thead><tr>
          <th>Stock</th><th>Qty</th><th>Avg price</th><th>Invested</th><th>LTP</th><th>Market value</th>
          <th>Unrealised</th><th>%</th><th>Weight</th><th>Target</th><th>Deviation</th><th className="l">vs target</th>
        </tr></thead>
        <tbody>
          {v.rows.map((r) => (
            <Fragment key={r.symbol}>
              <tr className={staff && r.qty ? "click" : ""} onClick={() => staff && r.qty && setOpen(open === r.symbol ? null : r.symbol)}>
                <td>{r.symbol}{staff && r.qty ? <span className="muted small"> {open === r.symbol ? "▾" : "▸"}</span> : null}</td>
                <td>{r.qty}</td><td>{rupees(r.avg_price)}</td><td>{rupees(r.invested)}</td>
                <td>{r.ltp ? rupees(r.ltp) : <span className="flag">no price</span>}</td>
                <td>{rupees(r.market_value)}</td>
                <td className={tone(r.unrealised)}>{rupees(r.unrealised)}</td>
                <td className={tone(r.unrealised_pct)}>{pct(r.unrealised_pct, true)}</td>
                <td>{pct(r.weight)}</td><td>{pct(r.target)}</td>
                <td className={r.outside_band ? "flag" : ""}>{pp(r.deviation)}</td>
                <td className="l"><Bar r={r} /></td>
              </tr>
              {open === r.symbol && <tr><td colSpan={12} style={{ background: "#fafbfd" }}><Lots id={id} symbol={r.symbol} /></td></tr>}
            </Fragment>
          ))}
          <tr>
            <td>Cash</td><td /><td /><td /><td /><td>{rupees(v.cash.market_value)}</td><td /><td />
            <td>{pct(v.cash.weight)}</td><td>{pct(v.cash.target)}</td>
            <td className={v.cash.outside_band ? "flag" : ""}>{pp(v.cash.deviation)}</td>
            <td className="l"><Bar r={v.cash} /></td>
          </tr>
          <tr className="total">
            <td>Total</td><td /><td /><td>{rupees(v.equity_invested)}</td><td />
            <td>{rupees(v.total_value)}</td><td className={tone(v.unrealised)}>{rupees(v.unrealised)}</td>
            <td className={tone(v.unrealised_pct)}>{pct(v.unrealised_pct, true)}</td><td>100.00%</td><td /><td /><td />
          </tr>
        </tbody>
      </table>
      <p className="small muted">Weights include cash. Bars: fill = current weight, black tick = target; orange = outside the ±{Number(v.band_pp)} pp band.</p>
    </div>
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
        <strong>Open lots (FIFO order)</strong>
        <table>
          <thead><tr><th>Lot</th><th>Bought</th><th>Qty</th><th>Open</th><th>Cost/share</th></tr></thead>
          <tbody>{l.open_lots.map((x) => (
            <tr key={x.lot_id}><td>{x.lot_id}</td><td>{x.opened_at}</td><td>{x.orig_qty}</td><td>{x.open_qty}</td><td>{rupees(x.cost_per_share)}</td></tr>
          ))}</tbody>
        </table>
      </div>
      <div>
        <strong>Average cost vs FIFO</strong>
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

const METHODS = [
  { id: "P1", label: "P1 · Realise a profit amount, split by share of gains", amount: "Profit to realise (₹)" },
  { id: "P2", label: "P2 · Raise a cash amount, split by gainers' value", amount: "Cash to raise (₹)" },
  { id: "P3", label: "P3 · Sell the gain, keep the principal", amount: null },
  { id: "P4", label: "P4 · Trim every holding by the same %", amount: "Total to sell (₹)" },
];

function Simulator({ id, disabled }: { id: string; disabled: boolean }) {
  const [tab, setTab] = useState<"rebalance" | "profit">("rebalance");
  const [minTicket, setMinTicket] = useState("0");
  const [method, setMethod] = useState("P1");
  const [amount, setAmount] = useState("10000");
  const [res, setRes] = useState<Preview | null>(null);
  const [error, setError] = useState("");
  const m = METHODS.find((x) => x.id === method)!;

  async function run(e: FormEvent) {
    e.preventDefault();
    setError(""); setRes(null);
    try {
      const out = tab === "rebalance"
        ? await api<{ preview: Preview }>(`/portfolios/${id}/tools/rebalance`, { method: "POST", json: { min_ticket: minTicket || "0" } })
        : await api<{ preview: Preview }>(`/portfolios/${id}/tools/profit-booking`, { method: "POST", json: { method, amount: m.amount ? amount : null } });
      setRes(out.preview);
    } catch (err) { setError((err as Error).message); }
  }

  return (
    <div className="panel">
      <h2>Simulator <span className="muted small">— preview only; nothing is saved or sent</span></h2>
      <div className="tabs">
        <button className={tab === "rebalance" ? "on" : ""} onClick={() => { setTab("rebalance"); setRes(null); }}>Rebalance</button>
        <button className={tab === "profit" ? "on" : ""} onClick={() => { setTab("profit"); setRes(null); }}>Profit booking</button>
      </div>
      <form className="row" onSubmit={run}>
        {tab === "rebalance" ? (
          <div><label htmlFor="mt">Minimum trade (₹)</label><input id="mt" className="num" value={minTicket} onChange={(e) => setMinTicket(e.target.value)} inputMode="decimal" /></div>
        ) : (
          <>
            <div style={{ minWidth: 360 }}><label htmlFor="m">Meaning of “proportional”</label>
              <select id="m" value={method} onChange={(e) => setMethod(e.target.value)}>
                {METHODS.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}
              </select></div>
            {m.amount && <div><label htmlFor="amt">{m.amount}</label><input id="amt" className="num" value={amount} onChange={(e) => setAmount(e.target.value)} inputMode="decimal" /></div>}
          </>
        )}
        <div><button disabled={disabled}>Preview</button></div>
      </form>
      {tab === "profit" && <p className="small muted">The client has not yet chosen which meaning applies (PRD §3.1); compare them here.</p>}
      {error && <div className="error">{error}</div>}
      {res && (
        <>
          {res.lines.length === 0 ? <div className="ok">Nothing to trade.</div> : (
            <table>
              <thead><tr><th>Stock</th><th className="l">Side</th><th>Qty</th><th>Price</th><th>Value</th><th>Expected realised</th><th>Weight after</th><th className="l">Reason</th></tr></thead>
              <tbody>
                {res.lines.map((l, i) => (
                  <tr key={i}><td>{l.symbol}</td><td className={`l ${l.side === "SELL" ? "neg" : "pos"}`}>{l.side}</td><td>{l.qty}</td><td>{rupees(l.price)}</td><td>{rupees(l.value)}</td>
                    <td className={tone(l.expected_realised)}>{l.side === "SELL" ? rupees(l.expected_realised) : "—"}</td><td>{pct(res.post_weights[l.symbol])}</td><td className="l small">{l.reason}</td></tr>
                ))}
                <tr className="total"><td colSpan={4}>Cash {rupees(res.cash_before)} → {rupees(res.cash_after)} ({pct(res.post_weights.CASH)})</td>
                  <td>{rupees(res.cash_raised)} sold</td><td className={tone(res.realised)}>{rupees(res.realised)}</td><td /><td /></tr>
              </tbody>
            </table>
          )}
          {res.notes.map((n, i) => <p key={i} className="small muted">• {n}</p>)}
        </>
      )}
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

function Trades({ id }: { id: string }) {
  const [rows, setRows] = useState<TradeRow[] | null>(null);
  useEffect(() => { api<TradeRow[]>(`/portfolios/${id}/trades`).then(setRows); }, [id]);
  if (!rows) return null;
  return (
    <div className="panel">
      <h2>Trade ledger</h2>
      <table>
        <thead><tr><th>Date</th><th className="l">Ref</th><th className="l">Stock</th><th className="l">Side</th><th>Qty</th><th>Price</th><th>Charges</th><th className="l">Source</th></tr></thead>
        <tbody>{rows.map((t) => (
          <tr key={t.id}><td>{t.trade_date}</td><td className="l">{t.ref}</td><td className="l">{t.symbol}</td><td className="l">{t.side}</td><td>{t.qty}</td><td>{rupees(t.price)}</td><td>{rupees(t.charges)}</td><td className="l">{t.source}</td></tr>
        ))}</tbody>
      </table>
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

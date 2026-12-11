"use client";

import { useEffect, useState, type FormEvent } from "react";
import { api } from "./api";
import { pct, rupees, tone } from "./format";
import { Card, DataTable, Empty, Kpi, Loading, type Col } from "./ui";

/** Combined tax of a set of sells (proposal impact or simulator preview). */
export type SaleTax = {
  fy: string; rule: string; rule_verified: boolean; stcg: string; ltcg: string; tax: string; note: string;
  lines: { symbol: string; qty: number; stcg: string; ltcg: string; tax_alone: string; wait_until: string | null; saving_if_wait: string | null }[];
};

type Estimate = {
  symbol: string; qty: number; price: string; on: string; rule: string; rule_verified: boolean; fy: string;
  lots: { lot_id: string; bought_on: string; qty: number; cost_per_share: string; days_held: number; term: "short" | "long"; gain: string; long_term_on: string }[];
  stcg: string; ltcg: string; year_realised_st: string; year_realised_lt: string; tax: string; proceeds: string;
  post_tax_proceeds: string; effective_rate_pct: string | null; wait_until: string | null; tax_if_wait: string | null;
  saving_if_wait: string | null; caveats: string[];
};

type Holding = { symbol: string; qty: number; short_qty: number; long_qty: number; unrealised_short: string; unrealised_long: string; next_long_term_on: string | null };
type Summary = {
  fy: string; rule: string; rule_verified: boolean;
  rates: { stcg_rate_pct: string; ltcg_rate_pct: string; ltcg_exemption: string; cess_pct: string; long_term_min_days: number };
  realised_st: string; realised_lt: string; exemption_used: string; exemption_left: string; tax_so_far: string;
  unrealised_st: string; unrealised_lt: string; tax_if_all_sold_today: string; price_source: string; holdings: Holding[];
};

const day = (s: string | null) => (s ? new Date(s + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "—");

export function RuleChip({ name, verified }: { name: string; verified: boolean }) {
  return <span className={`chip ${verified ? "" : "warn"}`} title={verified ? "Verified by a chartered accountant" : "Platform default; not yet verified by a chartered accountant"}>
    {name} · {verified ? "verified" : "UNVERIFIED"}</span>;
}

/** Compact block for proposal and simulator screens. */
export function SaleTaxBlock({ t }: { t: SaleTax }) {
  const waits = t.lines.filter((l) => l.wait_until && Number(l.saving_if_wait) > 0);
  return (
    <div className="taxbox">
      <div className="row" style={{ alignItems: "baseline", gap: 12 }}>
        <b>Estimated capital-gains tax: {rupees(t.tax)}</b>
        <span className="muted small">STCG {rupees(t.stcg)} · LTCG {rupees(t.ltcg)} · {t.fy}</span>
        <RuleChip name={t.rule} verified={t.rule_verified} />
      </div>
      {waits.map((l) => <p key={l.symbol} className="small" style={{ margin: "4px 0 0" }}>
        <b>{l.symbol}</b>: holding until {day(l.wait_until)} (long-term) would save about <b className="pos">{rupees(l.saving_if_wait)}</b> at the same price.</p>)}
      <p className="small muted" style={{ margin: "4px 0 0" }}>{t.note}</p>
    </div>
  );
}

export function TaxTab({ id, symbols }: { id: string; symbols: { symbol: string; qty: number; ltp: string | null }[] }) {
  const [s, setS] = useState<Summary | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api<Summary>(`/portfolios/${id}/tax/summary`).then(setS).catch((e) => setErr(e.message)); }, [id]);
  if (err) return <div className="error">{err}</div>;
  if (!s) return <Loading what="Loading tax summary" />;
  const cols: Col<Holding>[] = [
    { key: "s", label: "Symbol", align: "l", sort: (r) => r.symbol, render: (r) => <span className="sym">{r.symbol}</span> },
    { key: "q", label: "Qty", sort: (r) => r.qty, render: (r) => r.qty },
    { key: "lq", label: "Long-term qty", sort: (r) => r.long_qty, render: (r) => r.long_qty },
    { key: "ul", label: "Unrealised LT", sort: (r) => Number(r.unrealised_long), td: (r) => tone(r.unrealised_long), render: (r) => rupees(r.unrealised_long) },
    { key: "sq", label: "Short-term qty", sort: (r) => r.short_qty, render: (r) => r.short_qty },
    { key: "us", label: "Unrealised ST", sort: (r) => Number(r.unrealised_short), td: (r) => tone(r.unrealised_short), render: (r) => rupees(r.unrealised_short) },
    { key: "n", label: "Next lot turns long-term", sort: (r) => r.next_long_term_on, render: (r) => day(r.next_long_term_on) },
  ];
  const r = s.rates;
  return (
    <>
      <div className="note">
        Indicative estimates using rule <RuleChip name={s.rule} verified={s.rule_verified} />: STCG {Number(r.stcg_rate_pct)}%, LTCG {Number(r.ltcg_rate_pct)}% above {rupees(r.ltcg_exemption)} a year,
        long-term after {r.long_term_min_days} days, cess {Number(r.cess_pct)}%. Surcharge, STT, charges and grandfathering are not included. Confirm with a chartered accountant.
        {!s.rule_verified && " An admin records the CA's verification under Admin → Tax rules."}
      </div>
      <div className="kpis">
        <Kpi label={`Realised gains · ${s.fy}`} value={rupees(String(Number(s.realised_st) + Number(s.realised_lt)))} tone={tone(String(Number(s.realised_st) + Number(s.realised_lt)))} sub={`Short-term ${rupees(s.realised_st)} · long-term ${rupees(s.realised_lt)}`} />
        <Kpi label="Tax so far (est.)" value={rupees(s.tax_so_far)} sub={`LTCG exemption left ${rupees(s.exemption_left)}`} />
        <Kpi label="Unrealised gains" value={rupees(String(Number(s.unrealised_st) + Number(s.unrealised_lt)))} tone={tone(String(Number(s.unrealised_st) + Number(s.unrealised_lt)))} sub={`Short-term ${rupees(s.unrealised_st)} · long-term ${rupees(s.unrealised_lt)}`} />
        <Kpi label="Extra tax if all sold today" value={rupees(s.tax_if_all_sold_today)} sub={`At ${s.price_source === "mock" ? "mock" : "latest"} prices`} />
      </div>
      <Estimator id={id} symbols={symbols} />
      <Card title="Unrealised gains by tax term" flush meta="FIFO lots; a lot is long-term once held longer than the rule's minimum">
        <DataTable rows={s.holdings} cols={cols} rowKey={(h) => h.symbol} initial={{ key: "s", dir: 1 }} empty={<Empty title="No holdings" />} />
      </Card>
    </>
  );
}

function Estimator({ id, symbols }: { id: string; symbols: { symbol: string; qty: number; ltp: string | null }[] }) {
  const held = symbols.filter((x) => x.qty > 0);
  const [sym, setSym] = useState(held[0]?.symbol ?? "");
  const [qty, setQty] = useState("");
  const [price, setPrice] = useState("");
  const [e, setE] = useState<Estimate | null>(null);
  const [err, setErr] = useState("");
  const cur = held.find((x) => x.symbol === sym);
  async function run(ev: FormEvent) {
    ev.preventDefault(); setErr(""); setE(null);
    const q = new URLSearchParams({ symbol: sym, qty: qty || String(cur?.qty ?? 0) });
    if (price) q.set("price", price);
    try { setE(await api<Estimate>(`/portfolios/${id}/tax/estimate?${q}`)); } catch (x) { setErr((x as Error).message); }
  }
  return (
    <Card title="Tax before selling" meta="Which FIFO lots a sale uses, the tax it adds this year, and what waiting would save">
      <form className="row" onSubmit={run}>
        <div><label>Stock</label><select value={sym} onChange={(x) => { setSym(x.target.value); setE(null); }}>{held.map((x) => <option key={x.symbol}>{x.symbol}</option>)}</select></div>
        <div><label>Quantity (held {cur?.qty ?? 0})</label><input className="num" value={qty} onChange={(x) => setQty(x.target.value)} placeholder={String(cur?.qty ?? "")} /></div>
        <div><label>Price (blank = CMP {cur?.ltp ? rupees(cur.ltp) : "n/a"})</label><input className="num" value={price} onChange={(x) => setPrice(x.target.value)} /></div>
        <div><button disabled={!sym}>Estimate</button></div>
      </form>
      {err && <div className="error">{err}</div>}
      {e && <>
        <div className="kpis" style={{ marginTop: 12 }}>
          <Kpi label="Proceeds" value={rupees(e.proceeds)} sub={`${e.qty} × ${rupees(e.price)}`} />
          <Kpi label="Gain" value={rupees(String(Number(e.stcg) + Number(e.ltcg)))} tone={tone(String(Number(e.stcg) + Number(e.ltcg)))} sub={`ST ${rupees(e.stcg)} · LT ${rupees(e.ltcg)}`} />
          <Kpi label="Extra tax (est.)" value={rupees(e.tax)} sub={e.effective_rate_pct ? `${pct(e.effective_rate_pct)} of the gain` : "No taxable gain"} />
          <Kpi label="After tax" value={rupees(e.post_tax_proceeds)} />
        </div>
        {e.wait_until && <div className="info">Holding until <b>{day(e.wait_until)}</b>, when every lot in this sale is long-term, the tax would be about <b>{rupees(e.tax_if_wait)}</b>: a saving of <b>{rupees(e.saving_if_wait)}</b> at the same price.</div>}
        <div className="table-wrap"><table>
          <thead><tr><th className="l">Lot bought</th><th>Qty</th><th>Cost</th><th>Days held</th><th className="l">Term</th><th>Gain</th><th className="l">Long-term from</th></tr></thead>
          <tbody>{e.lots.map((l) => <tr key={l.lot_id}>
            <td className="l">{day(l.bought_on)}</td><td>{l.qty}</td><td>{rupees(l.cost_per_share)}</td><td>{l.days_held}</td>
            <td className="l">{l.term === "long" ? "Long-term" : <span className="flag">Short-term</span>}</td>
            <td className={tone(l.gain)}>{rupees(l.gain)}</td><td className="l">{l.term === "long" ? "—" : day(l.long_term_on)}</td></tr>)}</tbody>
        </table></div>
        {e.caveats.map((c) => <p key={c} className="small muted" style={{ margin: "2px 0" }}>• {c}</p>)}
      </>}
    </Card>
  );
}

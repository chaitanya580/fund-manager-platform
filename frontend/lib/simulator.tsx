"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent, type ReactNode } from "react";
import { api, type Preview } from "./api";
import { pct, rupees, tone } from "./format";

type Kind = "rebalance" | "profit_booking" | "withdrawal" | "average_down" | "partial_sell" | "position_size";

const KINDS: { id: Kind; label: string }[] = [
  { id: "rebalance", label: "Rebalance" },
  { id: "profit_booking", label: "Profit booking" },
  { id: "withdrawal", label: "Withdrawal" },
  { id: "partial_sell", label: "Partial sell" },
  { id: "average_down", label: "Average down" },
  { id: "position_size", label: "Risk-aware buy" },
];

const METHODS = [
  { id: "P1", label: "P1 · Realise a profit amount, split by share of gains", amount: "Profit to realise (₹)" },
  { id: "P2", label: "P2 · Raise a cash amount, split by gainers' value", amount: "Cash to raise (₹)" },
  { id: "P3", label: "P3 · Sell the gain, keep the principal", amount: null },
  { id: "P4", label: "P4 · Trim every holding by the same %", amount: "Total to sell (₹)" },
];

function Field({ label, children, wide }: { label: string; children: ReactNode; wide?: boolean }) {
  return <div style={wide ? { minWidth: 340 } : undefined}><label>{label}</label>{children}</div>;
}

export function Simulator({ id, symbols, disabled }: { id: string; symbols: string[]; disabled: boolean }) {
  const router = useRouter();
  const [kind, setKind] = useState<Kind>("rebalance");
  const [f, setF] = useState<Record<string, string>>({
    min_ticket: "0", method: "P1", amount: "10000", w_amount: "25000", w_method: "P2",
    symbol: symbols[0] ?? "", tranches: "-10, -20", max_weight_pct: "40", thesis_intact: "",
    levels: "20:0.25, 35:0.25", ps_symbol: "", stop: "", risk_pct: "1", extra_cash: "0",
  });
  const [res, setRes] = useState<Preview | null>(null);
  const [params, setParams] = useState<object | null>(null);
  const [rationale, setRationale] = useState("");
  const [error, setError] = useState("");
  const set = (k: string) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const m = METHODS.find((x) => x.id === f.method)!;
  const nums = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);

  function build(): object {
    switch (kind) {
      case "rebalance": return { kind, min_ticket: f.min_ticket || "0" };
      case "profit_booking": return { kind, method: f.method, amount: m.amount ? f.amount : null };
      case "withdrawal": return { kind, amount: f.w_amount, method: f.w_method };
      case "average_down": return { kind, symbol: f.symbol, tranches: nums(f.tranches), max_weight_pct: f.max_weight_pct, thesis_intact: f.thesis_intact === "yes" };
      case "partial_sell": return { kind, levels: nums(f.levels).map((x) => x.split(":").map((y) => y.trim())), symbol: f.ps_symbol || null };
      case "position_size": return { kind, symbol: f.symbol, stop: f.stop, risk_pct: f.risk_pct, extra_cash: f.extra_cash || "0" };
    }
  }

  async function run(e: FormEvent) {
    e.preventDefault();
    setError(""); setRes(null);
    const p = build();
    try {
      const out = await api<{ preview: Preview }>(`/portfolios/${id}/tools`, { method: "POST", json: p });
      setRes(out.preview); setParams(p);
    } catch (err) { setError((err as Error).message); }
  }

  async function save() {
    setError("");
    try {
      const r = await api<{ id: number }>(`/portfolios/${id}/proposals`, { method: "POST", json: { params, rationale } });
      router.push(`/proposals/${r.id}`);
    } catch (err) { setError((err as Error).message); }
  }

  const symSelect = (k: string, any = false) => (
    <select value={f[k]} onChange={set(k)}>
      {any && <option value="">All stocks</option>}
      {symbols.map((s) => <option key={s}>{s}</option>)}
    </select>
  );

  return (
    <div className="panel">
      <h2>Simulator <span className="muted small">: previews only; save one as a proposal to send it for approval</span></h2>
      <div className="tabs">
        {KINDS.map((k) => (
          <button key={k.id} className={kind === k.id ? "on" : ""} onClick={() => { setKind(k.id); setRes(null); setError(""); }}>{k.label}</button>
        ))}
      </div>
      <form className="row" onSubmit={run}>
        {kind === "rebalance" && <Field label="Minimum trade (₹)"><input className="num" value={f.min_ticket} onChange={set("min_ticket")} /></Field>}
        {kind === "profit_booking" && <>
          <Field label="Meaning of “proportional”" wide><select value={f.method} onChange={set("method")}>{METHODS.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}</select></Field>
          {m.amount && <Field label={m.amount}><input className="num" value={f.amount} onChange={set("amount")} /></Field>}
        </>}
        {kind === "withdrawal" && <>
          <Field label="Amount to withdraw (₹)"><input className="num" value={f.w_amount} onChange={set("w_amount")} /></Field>
          <Field label="Rest raised by" wide><select value={f.w_method} onChange={set("w_method")}>{METHODS.filter((x) => ["P2", "P4"].includes(x.id)).map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}</select></Field>
        </>}
        {kind === "average_down" && <>
          <Field label="Stock">{symSelect("symbol")}</Field>
          <Field label="Tranches (% loss)"><input value={f.tranches} onChange={set("tranches")} style={{ width: 120 }} /></Field>
          <Field label="Max weight %"><input className="num" value={f.max_weight_pct} onChange={set("max_weight_pct")} /></Field>
          <Field label="Thesis intact?"><select value={f.thesis_intact} onChange={set("thesis_intact")}><option value="">Not confirmed</option><option value="yes">Yes, analyst confirms</option></select></Field>
        </>}
        {kind === "partial_sell" && <>
          <Field label="Levels (gain%:fraction)"><input value={f.levels} onChange={set("levels")} style={{ width: 180 }} /></Field>
          <Field label="Stock">{symSelect("ps_symbol", true)}</Field>
        </>}
        {kind === "position_size" && <>
          <Field label="Stock">{symSelect("symbol")}</Field>
          <Field label="Stop-loss (₹)"><input className="num" value={f.stop} onChange={set("stop")} required /></Field>
          <Field label="Risk per trade (% of portfolio)"><input className="num" value={f.risk_pct} onChange={set("risk_pct")} /></Field>
          <Field label="Sale proceeds to count (₹)"><input className="num" value={f.extra_cash} onChange={set("extra_cash")} /></Field>
        </>}
        <div><button disabled={disabled}>Preview</button></div>
      </form>
      {kind === "profit_booking" && <p className="small muted">The client hasn't chosen which meaning applies yet (PRD §3.1); compare them here.</p>}
      {error && <div className="error">{error}</div>}
      {res && (
        <>
          {res.lines.length === 0 ? <div className="ok">Nothing to trade.</div> : (
            <table>
              <thead><tr><th>Stock</th><th className="l">Side</th><th>Qty</th><th>Price</th><th>Value</th><th>Realised (avg)</th><th>Realised (FIFO)</th><th className="l">Tax term (FIFO)</th><th>Weight after</th><th className="l">Reason</th></tr></thead>
              <tbody>
                {res.lines.map((l, i) => (
                  <tr key={i}>
                    <td>{l.symbol}</td><td className={`l ${l.side === "SELL" ? "neg" : "pos"}`}>{l.side}</td><td>{l.qty}</td><td>{rupees(l.price)}</td><td>{rupees(l.value)}</td>
                    <td className={tone(l.expected_realised)}>{l.side === "SELL" ? rupees(l.expected_realised) : "—"}</td>
                    <td className={tone(l.fifo?.realised)}>{l.fifo ? rupees(l.fifo.realised) : "—"}</td>
                    <td className="l small">{l.fifo ? <>
                      {l.fifo.long_term_qty > 0 && `${l.fifo.long_term_qty} long `}{l.fifo.short_term_qty > 0 && `${l.fifo.short_term_qty} short`}
                      {l.fifo.turns_long_soon_qty > 0 && <span className="flag"> · {l.fifo.turns_long_soon_qty} turn long-term within 30 days</span>}
                    </> : "—"}</td>
                    <td>{pct(res.post_weights[l.symbol])}</td><td className="l small">{l.reason}</td>
                  </tr>
                ))}
                <tr className="total"><td colSpan={4}>Cash {rupees(res.cash_before)} → {rupees(res.cash_after)} ({pct(res.post_weights.CASH)})</td>
                  <td>{rupees(res.cash_raised)} sold</td><td className={tone(res.realised)}>{rupees(res.realised)}</td><td colSpan={4} /></tr>
              </tbody>
            </table>
          )}
          {res.notes.map((n, i) => <p key={i} className="small muted">• {n}</p>)}
          {res.lines.length > 0 && (
            <div className="row">
              <div style={{ flex: 1 }}><label>Rationale for the approver</label><input value={rationale} onChange={(e) => setRationale(e.target.value)} placeholder="Why this trade, why now" /></div>
              <div><button onClick={save}>Save as proposal</button></div>
            </div>
          )}
        </>
      )}
    </div>
  );
}

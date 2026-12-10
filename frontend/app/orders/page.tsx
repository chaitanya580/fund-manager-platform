"use client";

import Link from "next/link";
import { Fragment, useCallback, useEffect, useState } from "react";
import { api, type Check } from "@/lib/api";
import { rupees } from "@/lib/format";
import { useMe } from "@/lib/session";

type O = { id: number; portfolio_id: number; portfolio: string; proposal_id: number; mode: string; status: string; symbol: string; side: string;
  qty: number; filled_qty: number; limit_price: string; avg_fill_price: string | null; tag: string; status_message: string; created_at: string };
type OD = O & { checks: Check[]; events: { status: string; message: string; source: string; at: string }[]; fills: { qty: number; price: string; ltp_at_fill: string; at: string }[] };
type H = { id: number; portfolio_id: number | null; portfolio: string; reason: string; by: string; at: string; resumed_at: string | null; resumed_by: string | null };

export default function OrdersPage() {
  const me = useMe();
  const [rows, setRows] = useState<O[] | null>(null);
  const [halts, setHalts] = useState<H[]>([]);
  const [open, setOpen] = useState<OD | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    api<O[]>("/orders").then(setRows).catch((e) => setError(e.message));
    api<H[]>("/halts").then(setHalts);
  }, []);
  useEffect(load, [load]);

  async function cancel(o: O) {
    const reason = window.prompt("Reason for cancelling?");
    if (!reason) return;
    try { await api(`/orders/${o.id}/cancel`, { method: "POST", json: { reason } }); load(); }
    catch (err) { setError((err as Error).message); }
  }
  async function firmHalt() {
    const reason = window.prompt("Reason for halting ALL portfolios?");
    if (!reason) return;
    try { await api("/halts", { method: "POST", json: { reason } }); load(); } catch (err) { setError((err as Error).message); }
  }
  async function resume(h: H) {
    try { await api(`/halts/${h.id}/resume`, { method: "POST" }); load(); } catch (err) { setError((err as Error).message); }
  }
  const active = halts.filter((h) => !h.resumed_at);

  return (
    <>
      <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
        <h1>Orders <span className="chip">paper only</span></h1>
        {(me?.role === "admin" || me?.role === "fund_manager") && <button className="danger" onClick={firmHalt}>Kill switch: halt all portfolios</button>}
      </div>
      {active.map((h) => (
        <div key={h.id} className="error row" style={{ alignItems: "center" }}>
          <span>Halted: {h.portfolio} — {h.reason} (by {h.by}, {new Date(h.at).toLocaleString("en-IN")})</span>
          <button className="secondary" onClick={() => resume(h)}>Resume</button>
        </div>))}
      {error && <div className="error">{error}</div>}
      <div className="panel">
        {!rows ? <p className="muted">Loading…</p> : rows.length === 0 ? <p className="muted">No orders yet. Approved proposals are sent from their proposal page.</p> : (
          <table>
            <thead><tr><th>#</th><th className="l">Portfolio</th><th className="l">Proposal</th><th className="l">Stock</th><th className="l">Side</th><th>Qty</th><th>Filled</th><th>Limit</th><th>Fill price</th><th className="l">Status</th><th className="l">Tag</th><th /></tr></thead>
            <tbody>{rows.map((o) => (
              <Fragment key={o.id}>
                <tr className="click" onClick={() => open?.id === o.id ? setOpen(null) : api<OD>(`/orders/${o.id}`).then(setOpen)}>
                  <td>{o.id}</td><td className="l">{o.portfolio}</td><td className="l"><Link href={`/proposals/${o.proposal_id}`} onClick={(e) => e.stopPropagation()}>#{o.proposal_id}</Link></td>
                  <td className="l">{o.symbol}</td><td className={`l ${o.side === "SELL" ? "neg" : "pos"}`}>{o.side}</td><td>{o.qty}</td><td>{o.filled_qty}</td>
                  <td>{rupees(o.limit_price)}</td><td>{o.avg_fill_price ? rupees(o.avg_fill_price) : "—"}</td>
                  <td className="l"><span className={`status ${o.status}`}>{o.status}</span> <span className="small muted">{o.status_message}</span></td>
                  <td className="l small">{o.tag}</td>
                  <td>{me?.role === "fund_manager" && ["OPEN", "SENT", "PENDING_SEND"].includes(o.status) && <button className="link" onClick={(e) => { e.stopPropagation(); cancel(o); }}>Cancel</button>}</td>
                </tr>
                {open?.id === o.id && <tr><td colSpan={12} style={{ background: "#fafbfd" }}>
                  <div className="grid cols-2">
                    <div><strong>Status timeline</strong><ul className="timeline">{open.events.map((e, i) => <li key={i}>{e.status} <span className="muted small">{e.source} · {new Date(e.at).toLocaleString("en-IN")} {e.message}</span></li>)}</ul></div>
                    <div><strong>Pre-trade checks at send</strong><ul className="timeline">{(open.checks ?? []).map((c, i) => <li key={i} className={c.ok ? "" : "neg"}>{c.ok ? "✓" : "✗"} {c.name}: <span className="small">{c.detail}</span></li>)}</ul></div>
                  </div>
                </td></tr>}
              </Fragment>))}</tbody>
          </table>
        )}
      </div>
    </>
  );
}

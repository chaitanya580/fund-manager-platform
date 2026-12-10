"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError, type Check } from "@/lib/api";
import { rupees, tone } from "@/lib/format";
import { useMe } from "@/lib/session";
import type { PropSummary } from "../page";

type Detail = PropSummary & {
  params: Record<string, unknown>; notes: string[]; maker: string; decided_by: string | null;
  trigger_id: number | null; analyst_review_required: boolean; client_consent_required: boolean; consented: boolean;
  lines_detail: { id: number; symbol: string; side: string; qty: number; ref_price: string; value: string; expected_realised: string; reason: string }[];
  events: { action: string; actor: string; role: string; comment: string; at: string }[];
  actions: string[]; orders: number[];
};

const LABEL: Record<string, string> = { submit: "Submit for approval", review: "Mark reviewed", approve: "Approve", reject: "Reject", cancel: "Cancel", consent: "Give consent" };

export default function ProposalPage() {
  const { id } = useParams<{ id: string }>();
  const me = useMe();
  const [d, setD] = useState<Detail | null>(null);
  const [comment, setComment] = useState("");
  const [error, setError] = useState("");
  const [checks, setChecks] = useState<Check[] | null>(null);
  const load = useCallback(() => { api<Detail>(`/proposals/${id}`).then(setD).catch((e) => setError(e.message)); }, [id]);
  useEffect(load, [load]);

  async function act(a: string) {
    setError("");
    try { await api(`/proposals/${id}/${a}`, { method: "POST", json: { comment } }); setComment(""); load(); }
    catch (err) { setError((err as Error).message); }
  }
  async function send() {
    setError(""); setChecks(null);
    try { await api(`/proposals/${id}/send`, { method: "POST" }); load(); }
    catch (err) {
      setError((err as Error).message);
      const det = (err as ApiError).detail as { checks?: Check[] } | undefined;
      if (det?.checks) setChecks(det.checks);
    }
  }

  if (error && !d) return <div className="error">{error}</div>;
  if (!d || !me) return <p className="muted">Loading…</p>;
  const canSend = d.ready_to_send && me.role === "fund_manager";

  return (
    <>
      <p className="small"><Link href="/proposals">← Proposals</Link></p>
      <h1>Proposal #{d.id}: {d.kind_label} <span className={`status ${d.status}`}>{d.status}</span></h1>
      <p className="muted small">
        <Link href={`/portfolios/${d.portfolio_id}`}>{d.portfolio}</Link> · maker {d.maker}
        {d.created_by.startsWith("rule:") && ` (raised by ${d.created_by})`}
        {d.expires_at && ` · expires ${new Date(d.expires_at).toLocaleString("en-IN")}`}
        {d.analyst_review_required && " · analyst review required"}
        {d.client_consent_required && ` · client consent required${d.consented ? " (given)" : ""}`}
      </p>
      <div className="panel">
        <h2>Proposed trades</h2>
        <table>
          <thead><tr><th>Stock</th><th className="l">Side</th><th>Qty</th><th>Price when proposed</th><th>Value</th><th>Realised (avg)</th><th className="l">Reason</th></tr></thead>
          <tbody>{d.lines_detail.map((l) => (
            <tr key={l.id}><td>{l.symbol}</td><td className={`l ${l.side === "SELL" ? "neg" : "pos"}`}>{l.side}</td><td>{l.qty}</td><td>{rupees(l.ref_price)}</td><td>{rupees(l.value)}</td>
              <td className={tone(l.expected_realised)}>{l.side === "SELL" ? rupees(l.expected_realised) : "—"}</td><td className="l small">{l.reason}</td></tr>))}
            <tr className="total"><td colSpan={4}>Total</td><td>{rupees(d.value)}</td><td className={tone(d.expected_realised)}>{rupees(d.expected_realised)}</td><td /></tr>
          </tbody>
        </table>
        {d.notes.map((n, i) => <p key={i} className="small muted">• {n}</p>)}
      </div>
      <div className="grid cols-2">
        <div className="panel">
          <h2>Decision</h2>
          {d.actions.length === 0 && !canSend && d.orders.length === 0 && <p className="muted">No action for you at this stage.</p>}
          {d.actions.length > 0 && <>
            <label>Comment {d.actions.includes("reject") && "(required to reject)"}</label>
            <input value={comment} onChange={(e) => setComment(e.target.value)} />
            <div className="row" style={{ marginTop: 10 }}>
              {d.actions.map((a) => <button key={a} className={["reject", "cancel"].includes(a) ? "secondary" : ""} onClick={() => act(a)}>{LABEL[a]}</button>)}
            </div>
          </>}
          {d.status === "submitted" && me.email === d.maker && <p className="small muted">You made this proposal, so another fund manager has to approve it.</p>}
          {canSend && d.orders.length === 0 && <>
            <p>Approved. Sending runs the pre-trade checks on fresh prices; if any check fails, nothing is sent.</p>
            <button onClick={send}>Send as PAPER orders</button>
          </>}
          {d.orders.length > 0 && <p>Sent as paper orders: {d.orders.map((o) => <Link key={o} href={`/orders?highlight=${o}`} style={{ marginRight: 8 }}>#{o}</Link>)}</p>}
          {error && <div className="error">{error}</div>}
          {checks && (
            <table>
              <thead><tr><th className="l">Check</th><th className="l">Stock</th><th className="l">Result</th></tr></thead>
              <tbody>{checks.map((c, i) => (
                <tr key={i}><td className="l">{c.name}</td><td className="l">{c.symbol ?? "—"}</td><td className={`l ${c.ok ? "pos" : "neg"}`} style={{ whiteSpace: "normal" }}>{c.ok ? "✓" : "✗"} {c.detail}</td></tr>))}</tbody>
            </table>
          )}
        </div>
        <div className="panel">
          <h2>History</h2>
          <ul className="timeline">{d.events.map((e, i) => (
            <li key={i}><strong>{e.action}</strong> by {e.actor} <span className="muted small">({e.role}) · {new Date(e.at).toLocaleString("en-IN")}</span>
              {e.comment && <div className="small">“{e.comment}”</div>}</li>))}</ul>
        </div>
      </div>
    </>
  );
}

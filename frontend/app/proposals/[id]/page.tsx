"use client";

import { LiveTicketsCard } from "@/lib/live";
import { SaleTaxBlock } from "@/lib/tax";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError, type Check, type PropSummary } from "@/lib/api";
import { pct, pp, rupees, tone, when } from "@/lib/format";
import { RiskList, type Impact } from "@/lib/proposal";
import { useMe } from "@/lib/session";
import { Badge, Card, Loading, PageHeader, proposalStatus } from "@/lib/ui";

type Detail = PropSummary & {
  params: Record<string, unknown>; notes: string[]; maker: string; decided_by: string | null;
  trigger_id: number | null; analyst_review_required: boolean; client_consent_required: boolean; consented: boolean;
  lines_detail: { id: number; symbol: string; side: string; qty: number; ref_price: string; value: string; expected_realised: string; reason: string }[];
  events: { action: string; actor: string; role: string; comment: string; at: string }[];
  actions: string[]; orders: number[]; impact: Impact | null;
};

const LABEL: Record<string, string> = { submit: "Submit for approval", review: "Mark reviewed", approve: "Approve", reject: "Reject", cancel: "Cancel proposal", consent: "Give consent" };

export default function ProposalPage() {
  const { id } = useParams<{ id: string }>();
  const me = useMe();
  const [d, setD] = useState<Detail | null>(null);
  const [comment, setComment] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [checks, setChecks] = useState<Check[] | null>(null);
  const load = useCallback(() => { api<Detail>(`/proposals/${id}`).then(setD).catch((e) => setError(e.message)); }, [id]);
  useEffect(load, [load]);

  async function act(a: string) {
    setError("");
    if ((a === "reject" || a === "cancel") && !window.confirm(`${LABEL[a]} #${id}? This can't be undone.`)) return;
    setBusy(true);
    try { await api(`/proposals/${id}/${a}`, { method: "POST", json: { comment } }); setComment(""); load(); }
    catch (err) { setError((err as Error).message); }
    finally { setBusy(false); }
  }
  async function send() {
    setError(""); setChecks(null);
    if (!window.confirm("Send as PAPER orders? Pre-trade checks run first; nothing is sent to a broker.")) return;
    setBusy(true);
    try { await api(`/proposals/${id}/send`, { method: "POST" }); load(); }
    catch (err) {
      setError((err as Error).message);
      const det = (err as ApiError).detail as { checks?: Check[] } | undefined;
      if (det?.checks) setChecks(det.checks);
    } finally { setBusy(false); }
  }

  if (error && !d) return <div className="error">{error}</div>;
  if (!d || !me) return <Loading what="Loading proposal" />;
  const live = d.events.some((e) => e.action === "live_prepared");
  const canSend = d.ready_to_send && me.role === "fund_manager" && !live;
  const st = proposalStatus(d);
  const stage = ["rejected", "cancelled", "expired"].includes(d.status) ? -1
    : d.status === "draft" ? 0 : ["submitted", "reviewed"].includes(d.status) ? 1 : d.status === "approved" ? 2
    : st === "executed" ? 4 : 3;
  const im = d.impact;
  const rationale = d.events.find((e) => e.action === "created")?.comment;

  return (
    <>
      <PageHeader crumbs={<Link href="/proposals">Proposals & Approvals</Link>}
        title={<>Proposal #{d.id}: {d.kind_label} <Badge status={st} /></>}
        sub={<>
          <Link href={`/portfolios/${d.portfolio_id}`}>{d.portfolio}</Link> · maker {d.maker}
          {d.created_by.startsWith("rule:") && ` (raised by ${d.created_by})`} · created {when(d.created_at)}
          {d.expires_at && ` · expires ${when(d.expires_at)}`}
          {d.analyst_review_required && " · analyst review required"}
          {d.client_consent_required && ` · client consent required${d.consented ? " (given)" : ""}`}
        </>} />
      <div className="steps" aria-label="Progress">
        {["Draft", "Submitted", "Approved", "Sent (paper)", "Executed"].map((s, i) => (
          <span key={s} className={stage < 0 ? (i === 0 ? "bad" : "") : i < stage ? "done" : i === stage ? "cur" : ""}>{s}</span>))}
        {stage < 0 && <span className="bad">{d.status}</span>}
      </div>
      <div style={{ height: 16 }} />

      <div className="grid cols-2-1 section-gap">
        <Card title="What and why">
          <dl className="facts">
            <dt>Action</dt><dd>{d.lines_detail.map((l) => `${l.side === "BUY" ? "Buy" : "Sell"} ${l.qty} ${l.symbol}`).join(" · ") || "—"}</dd>
            <dt>Rationale</dt><dd>{rationale || <span className="muted">None given</span>}</dd>
            <dt>Trade value</dt><dd>{rupees(d.value)}{im && <span className="muted"> · buys {rupees(im.buys)} · sells {rupees(im.sells)}</span>}</dd>
            <dt>Expected realised</dt><dd className={tone(d.expected_realised)}>{rupees(d.expected_realised)} <span className="muted small">(average cost)</span></dd>
            {im && <><dt>Cash</dt><dd>{rupees(im.cash_before)} ({pct(im.cash_pct_before)}) → <b>{rupees(im.cash_after)}</b> ({pct(im.cash_pct_after)})</dd></>}
            <dt>Estimated costs</dt><dd className="muted">{im?.costs_note ?? "Not modelled; see the contract note after execution."}</dd>
          </dl>
          {im?.tax && <SaleTaxBlock t={im.tax} />}
          {d.notes.length > 0 && <div style={{ marginTop: 12 }}>{d.notes.filter((n) => n !== rationale).map((n, i) => <p key={i} className="small muted" style={{ margin: "2px 0" }}>• {n}</p>)}</div>}
        </Card>
        <Card title="Risks" meta={im ? "At current prices" : "Shown while the proposal is open"}>
          {im ? <RiskList risks={im.risks} /> : <p className="muted small">This proposal is closed; see orders and history.</p>}
        </Card>
      </div>

      <Card title="Proposed trades and impact" flush meta={im ? `Before → after, valued at ${im.price_source === "mock" ? "mock" : "latest"} prices; weights include cash` : undefined}>
        <div className="table-wrap"><table>
          <thead><tr><th className="l">Stock</th><th className="l">Side</th><th>Qty</th><th>Price when proposed</th><th>Value</th>
            {im && <><th>Holding</th><th>Weight now</th><th>Target</th><th>Weight after</th><th>Dev. after</th><th className="l">Tax term (FIFO)</th></>}
            <th>Realised (avg)</th><th className="l">Reason</th></tr></thead>
          <tbody>{d.lines_detail.map((l) => {
            const x = im?.lines.find((y) => y.symbol === l.symbol && y.side === l.side);
            return (
              <tr key={l.id}>
                <td className="l"><span className="sym">{l.symbol}</span></td><td className="l"><span className={`side ${l.side}`}>{l.side}</span></td>
                <td>{l.qty}</td><td>{rupees(l.ref_price)}{x?.drift_pct != null && Math.abs(Number(x.drift_pct)) >= 0.01 && <span className="subline">now {pct(x.drift_pct, true)}</span>}</td><td>{rupees(l.value)}</td>
                {im && <>
                  <td>{x ? `${x.qty_before} → ${x.qty_after}` : "—"}</td><td>{pct(x?.weight_before)}</td><td>{pct(x?.target)}</td>
                  <td><b>{pct(x?.weight_after)}</b></td><td>{pp(x?.deviation_after ?? null)}</td>
                  <td className="l small">{x && l.side === "SELL" ? <>{x.long_term_qty > 0 && `${x.long_term_qty} long `}{x.short_term_qty > 0 && <span className="flag">{x.short_term_qty} short</span>}</> : "—"}</td>
                </>}
                <td className={tone(l.expected_realised)}>{l.side === "SELL" ? rupees(l.expected_realised) : "—"}</td>
                <td className="l wrap small" style={{ minWidth: 200 }}>{l.reason}</td>
              </tr>);
          })}
            <tr className="total"><td className="l" colSpan={4}>Total</td><td>{rupees(d.value)}</td>{im && <td colSpan={6} />}<td className={tone(d.expected_realised)}>{rupees(d.expected_realised)}</td><td /></tr>
          </tbody>
        </table></div>
      </Card>

      <div className="grid cols-2">
        <Card title="Decision">
          <div className="info small" style={{ marginTop: 0 }}>Maker-checker: the maker can&apos;t approve their own proposal. Approval leads only to PAPER orders.</div>
          {d.actions.length === 0 && !canSend && d.orders.length === 0 && <p className="muted">No action for you at this stage.</p>}
          {d.actions.length > 0 && <>
            <label htmlFor="cmt">Comment {d.actions.includes("reject") && "(required to reject)"}</label>
            <textarea id="cmt" rows={2} value={comment} onChange={(e) => setComment(e.target.value)} />
            <div className="row" style={{ marginTop: 10 }}>
              {d.actions.map((a) => <button key={a} disabled={busy} className={a === "reject" ? "danger secondary" : a === "cancel" ? "secondary" : ""} onClick={() => act(a)}>{LABEL[a]}</button>)}
            </div>
          </>}
          {d.status === "submitted" && me.email === d.maker && <p className="small muted">You made this proposal, so another fund manager has to approve it.</p>}
          {live && d.orders.length === 0 && <p className="small">Live order tickets were prepared for this proposal (below); cancel them to send paper orders instead.</p>}
          {canSend && d.orders.length === 0 && <>
            <p>Approved. Sending runs the pre-trade checks on fresh prices; if any check fails, nothing is sent.</p>
            <button disabled={busy} onClick={send}>Send as PAPER orders</button>
          </>}
          {d.orders.length > 0 && <p>Sent as paper orders: {d.orders.map((o) => <Link key={o} href={`/orders?highlight=${o}`} style={{ marginRight: 8 }}>#{o}</Link>)}</p>}
          {error && <div className="error">{error}</div>}
          {checks && (
            <table>
              <thead><tr><th className="l">Check</th><th className="l">Stock</th><th className="l">Result</th></tr></thead>
              <tbody>{checks.map((c, i) => (
                <tr key={i}><td className="l">{c.name}</td><td className="l">{c.symbol ?? "—"}</td><td className="l wrap"><Badge status={c.ok ? "ok" : "failed"} label={c.ok ? "Pass" : "Fail"} /> {c.detail}</td></tr>))}</tbody>
            </table>
          )}
        </Card>
        <Card title="Audit history" meta="Every action, by whom and when">
          <ul className="timeline">{d.events.map((e, i) => (
            <li key={i}><b style={{ textTransform: "capitalize" }}>{e.action === "live_prepared" ? "Live tickets prepared" : e.action.replace(/_/g, " ")}</b> by {e.actor} <span className="muted small">({e.role})</span>
              <div className="when">{when(e.at)}</div>
              {e.comment && <div className="quote">“{e.comment}”</div>}</li>))}</ul>
        </Card>
      </div>
      <LiveTicketsCard proposalId={d.id} readyToSend={d.ready_to_send} paperSent={d.orders.length > 0} role={me.role} onChange={load} />
    </>
  );
}

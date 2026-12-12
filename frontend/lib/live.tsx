"use client";

// Live Zerodha order tickets and read-only broker views (Phase 7).
// Sending is refused by the server unless FMP_LIVE_ORDERS_ENABLED is on; the screen says so plainly
// and never shows a live order as executed unless Kite reported it.

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError, type Check } from "@/lib/api";
import { rupees, when } from "@/lib/format";
import { Badge, Card, DataTable, Empty, Loading, type Col } from "@/lib/ui";

export type LiveStatus = { enabled: boolean; broker: string; authorised: boolean; reasons: string[]; validated_on_real_account: boolean };
export type Ticket = {
  id: number; portfolio_id: number; portfolio: string; proposal_id: number; status: string; symbol: string; side: string;
  qty: number; filled_qty: number; limit_price: string; avg_fill_price: string | null; tag: string; broker_order_id: string | null;
  status_message: string; phrase: string; prepared_by: string; prepared_at: string; confirmed_by: string | null;
  confirmed_at: string | null; expires_at: string; checks: Check[] | null;
  events?: { status: string; message: string; actor: string; at: string }[];
};

export function useLiveStatus() {
  const [s, setS] = useState<LiveStatus | null>(null);
  useEffect(() => { api<LiveStatus>("/live/status").then(setS).catch(() => setS(null)); }, []);
  return s;
}

export function LiveBanner({ s }: { s: LiveStatus }) {
  if (s.enabled) return (
    <div className="note small" style={{ marginTop: 0 }}><b>Live sending is ON.</b> Confirmed tickets are sent to Zerodha. Not yet validated on a real account.</div>);
  return (
    <div className="info small" style={{ marginTop: 0 }}>
      <b>Live sending is disabled.</b> Tickets can be prepared and reviewed, but confirmation is refused and nothing reaches Zerodha.
      <ul style={{ margin: "6px 0 0 18px", padding: 0 }}>{s.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
    </div>);
}

function ChecksTable({ checks }: { checks: Check[] }) {
  return (
    <div className="table-wrap"><table>
      <thead><tr><th className="l">Check</th><th className="l">Stock</th><th className="l">Result</th></tr></thead>
      <tbody>{checks.map((c, i) => (
        <tr key={i}><td className="l">{c.name}</td><td className="l">{c.symbol ?? "—"}</td>
          <td className="l wrap"><Badge status={c.ok ? "ok" : "failed"} label={c.ok ? "Pass" : "Fail"} /> {c.detail}</td></tr>))}</tbody>
    </table></div>);
}

function Confirm({ t, onDone }: { t: Ticket; onDone: () => void }) {
  const [typed, setTyped] = useState("");
  const [err, setErr] = useState("");
  const [checks, setChecks] = useState<Check[] | null>(null);
  const [busy, setBusy] = useState(false);
  async function go() {
    setErr(""); setChecks(null); setBusy(true);
    try { await api(`/live-orders/${t.id}/confirm`, { method: "POST", json: { phrase: typed } }); onDone(); }
    catch (e) {
      setErr((e as Error).message);
      const d = (e as ApiError).detail as { checks?: Check[] } | undefined;
      if (d?.checks) setChecks(d.checks);
      onDone();
    } finally { setBusy(false); }
  }
  async function cancel() {
    const reason = window.prompt("Reason for cancelling this ticket?");
    if (!reason) return;
    try { await api(`/live-orders/${t.id}/cancel`, { method: "POST", json: { reason } }); onDone(); }
    catch (e) { setErr((e as Error).message); }
  }
  return (
    <div className="confirm-live">
      <label htmlFor={`ph-${t.id}`}>To confirm, type <code>{t.phrase}</code></label>
      <div className="row">
        <input id={`ph-${t.id}`} value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" spellCheck={false} style={{ flex: "1 1 220px" }} />
        <button disabled={busy || typed.trim().toUpperCase() !== t.phrase.toUpperCase()} onClick={go}>Confirm live order</button>
        <button className="secondary" disabled={busy} onClick={cancel}>Cancel ticket</button>
      </div>
      {err && <div className="error">{err}</div>}
      {checks && <ChecksTable checks={checks} />}
    </div>);
}

function History({ t }: { t: Ticket }) {
  return (
    <div>
      <p className="small muted" style={{ margin: "0 0 6px" }}>
        Tag <code>{t.tag}</code>{t.broker_order_id && <> · Kite order <code>{t.broker_order_id}</code></>} · prepared by {t.prepared_by}
        {t.confirmed_by && <> · confirmed by {t.confirmed_by}</>} · expires {when(t.expires_at)}
      </p>
      <ul className="timeline">{(t.events ?? []).map((e, i) => (
        <li key={i}><Badge status={e.status} /> <span className="small">{e.message}</span>
          <div className="when">{e.actor} · {when(e.at)}</div></li>))}</ul>
    </div>);
}

const cols = (withPortfolio: boolean): Col<Ticket>[] => [
  ...(withPortfolio ? [{ key: "p", label: "Portfolio", align: "l" as const, render: (t: Ticket) => <Link href={`/proposals/${t.proposal_id}`}>{t.portfolio} · #{t.proposal_id}</Link> }] : []),
  { key: "sym", label: "Stock", align: "l", sort: (t) => t.symbol, render: (t) => <span className="sym">{t.symbol}</span> },
  { key: "side", label: "Side", align: "l", render: (t) => <span className={`side ${t.side}`}>{t.side}</span> },
  { key: "qty", label: "Qty", sort: (t) => t.qty, render: (t) => t.filled_qty ? `${t.filled_qty}/${t.qty}` : t.qty },
  { key: "px", label: "Limit", render: (t) => rupees(t.limit_price) },
  { key: "val", label: "Value", render: (t) => rupees(String(Number(t.limit_price) * t.qty)) },
  { key: "st", label: "Status", align: "l", render: (t) => <Badge status={t.status} /> },
  { key: "msg", label: "Detail", align: "l", td: () => "wrap small", render: (t) => t.status_message },
];

/** Tickets of one proposal, with prepare and confirm actions. */
export function LiveTicketsCard({ proposalId, readyToSend, paperSent, role, onChange }: {
  proposalId: number; readyToSend: boolean; paperSent: boolean; role: string; onChange?: () => void;
}) {
  const s = useLiveStatus();
  const [tickets, setTickets] = useState<Ticket[] | null>(null);
  const [err, setErr] = useState("");
  const [checks, setChecks] = useState<Check[] | null>(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => {
    api<Ticket[]>(`/proposals/${proposalId}/live-tickets`).then(setTickets).catch((e) => setErr(e.message));
  }, [proposalId]);
  useEffect(load, [load]);
  if (!s || !tickets) return null;
  const active = tickets.filter((t) => t.status !== "CANCELLED");
  if (!active.length && (!readyToSend || paperSent)) return null;

  async function prepare() {
    setErr(""); setChecks(null); setBusy(true);
    try { await api(`/proposals/${proposalId}/live-tickets`, { method: "POST" }); load(); onChange?.(); }
    catch (e) {
      setErr((e as Error).message);
      const d = (e as ApiError).detail as { checks?: Check[] } | undefined;
      if (d?.checks) setChecks(d.checks);
    } finally { setBusy(false); }
  }
  const refresh = () => { load(); onChange?.(); };
  const canConfirm = role === "fund_manager" || role === "admin";

  return (
    <Card title="Live execution (Zerodha)" meta="LIMIT · CNC · DAY · one ticket per line">
      <LiveBanner s={s} />
      {!active.length && role === "fund_manager" && <>
        <p className="small">Prepare live order tickets instead of paper orders. Each ticket then needs a typed confirmation by a
          second, authorised person. Preparing does not send anything.</p>
        <button className="secondary" disabled={busy} onClick={prepare}>Prepare live order tickets</button>
      </>}
      {err && <div className="error">{err}</div>}
      {checks && <ChecksTable checks={checks} />}
      {tickets.length > 0 && <DataTable rows={tickets} cols={cols(false)} rowKey={(t) => t.id}
        expand={(t) => <>
          <History t={t} />
          {t.status === "PREPARED" && canConfirm && (s.authorised
            ? <Confirm t={t} onDone={refresh} />
            : <p className="small muted">Only people listed in FMP_LIVE_AUTHORISED_USERS can confirm live orders.</p>)}
        </>} />}
      {active.length > 0 && <p className="small muted" style={{ marginBottom: 0 }}>Click a ticket to see its history{canConfirm ? " and confirm it" : ""}.
        A ticket left unconfirmed expires at the 15:30 close.</p>}
    </Card>);
}

/** All tickets the user can see (orders page). */
export function LiveTicketsTable() {
  const [rows, setRows] = useState<Ticket[] | null>(null);
  const s = useLiveStatus();
  useEffect(() => { api<Ticket[]>("/live-orders").then(setRows).catch(() => setRows([])); }, []);
  if (!rows || !s) return <Loading what="Loading live tickets" />;
  return (
    <Card title="Live order tickets" meta="Zerodha · separate from paper orders" flush>
      <div style={{ padding: "0 16px" }}><LiveBanner s={s} /></div>
      <DataTable rows={rows} cols={cols(true)} rowKey={(t) => t.id}
        empty={<Empty title="No live tickets">Prepare them from an approved proposal.</Empty>} />
    </Card>);
}

type View<T> = { source: string; fetched_at: string; data: T | null; note: string };
type Position = { bucket: string; symbol: string; product: string; quantity: number; average_price: string; last_price: string; pnl: string };
type BrokerOrder = { order_id: string; status: string; tag: string; symbol: string; side: string; quantity: number; filled_quantity: number; price: string; average_price: string; time: string | null };
type Funds = { net: string; cash: string; live_balance: string; collateral: string };

/** Positions, today's orders and funds read from the broker, each with the time it was read. */
export function BrokerPanel({ pid, role }: { pid: number; role: string }) {
  const [pos, setPos] = useState<View<Position[]> | null>(null);
  const [ord, setOrd] = useState<View<BrokerOrder[]> | null>(null);
  const [fund, setFund] = useState<View<Funds> | null>(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const load = useCallback(() => {
    setErr("");
    api<View<Position[]>>(`/portfolios/${pid}/broker/positions`).then(setPos).catch((e) => setErr(e.message));
    api<View<BrokerOrder[]>>(`/portfolios/${pid}/broker/orders`).then(setOrd).catch((e) => setErr(e.message));
    api<View<Funds>>(`/portfolios/${pid}/broker/margins`).then(setFund).catch((e) => setErr(e.message));
  }, [pid]);
  useEffect(load, [load]);
  async function refreshTickets() {
    setMsg("");
    try { const r = await api<{ changed: number }>(`/portfolios/${pid}/live-orders/refresh`, { method: "POST" }); setMsg(`${r.changed} live ticket(s) updated from Kite`); }
    catch (e) { setMsg((e as Error).message); }
  }
  if (err) return <div className="error">{err}</div>;
  if (!pos || !ord || !fund) return <Loading what="Reading broker" />;
  const stamp = (v: View<unknown>) => `${v.source === "mock" ? "Mock broker" : v.source === "kite" ? "Zerodha Kite" : v.source} · read ${when(v.fetched_at)}`;
  return (<>
    <div className="info small" style={{ marginTop: 0 }}>{pos.note}
      <div className="row" style={{ marginTop: 8 }}>
        <button className="secondary" onClick={load}>Read again</button>
        {pos.source === "kite" && (role === "fund_manager" || role === "admin") && <button className="secondary" onClick={refreshTickets}>Update live tickets from Kite</button>}
        {msg && <span className="small">{msg}</span>}
      </div>
    </div>
    <div className="grid cols-2-1 section-gap">
      <Card title="Positions" meta={stamp(pos)} flush>
        <DataTable rows={pos.data ?? []} rowKey={(p) => `${p.bucket}-${p.symbol}-${p.product}`}
          empty={<Empty title="No positions">{pos.source === "mock" ? "No Zerodha account is connected." : pos.data === null ? pos.note : "Nothing open at Zerodha."}</Empty>}
          cols={[
            { key: "b", label: "Book", align: "l", render: (p) => p.bucket },
            { key: "s", label: "Stock", align: "l", render: (p) => <span className="sym">{p.symbol}</span> },
            { key: "pr", label: "Product", align: "l", render: (p) => p.product },
            { key: "q", label: "Qty", render: (p) => p.quantity },
            { key: "a", label: "Avg", render: (p) => rupees(p.average_price) },
            { key: "l", label: "LTP", render: (p) => rupees(p.last_price) },
            { key: "pnl", label: "P&L", render: (p) => rupees(p.pnl) },
          ]} />
      </Card>
      <Card title="Funds (equity)" meta={stamp(fund)}>
        {fund.data ? <dl className="facts">
          <dt>Available margin</dt><dd><b>{rupees(fund.data.net)}</b></dd>
          <dt>Cash</dt><dd>{rupees(fund.data.cash)}</dd><dt>Live balance</dt><dd>{rupees(fund.data.live_balance)}</dd>
          <dt>Collateral</dt><dd>{rupees(fund.data.collateral)}</dd></dl>
          : <p className="muted small">No funds data: {fund.source === "mock" ? "no Zerodha account is connected" : fund.note}.</p>}
      </Card>
    </div>
    <Card title="Today's orders at the broker" meta={stamp(ord)} flush>
      <DataTable rows={ord.data ?? []} rowKey={(o) => o.order_id}
        empty={<Empty title="No orders today">{ord.source === "mock" ? "No Zerodha account is connected." : ord.data === null ? ord.note : "Kite lists no orders for today."}</Empty>}
        cols={[
          { key: "t", label: "Time", align: "l", render: (o) => o.time ?? "—" },
          { key: "s", label: "Stock", align: "l", render: (o) => <span className="sym">{o.symbol}</span> },
          { key: "sd", label: "Side", align: "l", render: (o) => <span className={`side ${o.side}`}>{o.side}</span> },
          { key: "q", label: "Filled", render: (o) => `${o.filled_quantity}/${o.quantity}` },
          { key: "p", label: "Price", render: (o) => rupees(o.price) },
          { key: "st", label: "Kite status", align: "l", render: (o) => o.status },
          { key: "tag", label: "Tag", align: "l", render: (o) => o.tag ? <code>{o.tag}</code> : <span className="muted">manual</span> },
        ]} />
    </Card>
  </>);
}

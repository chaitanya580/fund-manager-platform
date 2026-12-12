"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { api, type Activity, type Check } from "@/lib/api";
import { rupees, shortDate, when } from "@/lib/format";
import { useMe } from "@/lib/session";
import { LiveTicketsTable } from "@/lib/live";
import { Badge, Card, DataTable, Empty, Loading, PageHeader, PageTabs, Seg, orderStatus } from "@/lib/ui";

type O = { id: number; portfolio_id: number; portfolio: string; proposal_id: number; mode: string; status: string; symbol: string; side: string;
  qty: number; filled_qty: number; limit_price: string; avg_fill_price: string | null; tag: string; status_message: string; created_at: string };
type OD = O & { checks: Check[]; events: { status: string; message: string; source: string; at: string }[]; fills: { qty: number; price: string; ltp_at_fill: string; at: string }[] };
type H = { id: number; portfolio_id: number | null; portfolio: string; reason: string; by: string; at: string; resumed_at: string | null; resumed_by: string | null };

type Tab = "orders" | "live" | "ledger" | "halts";
type SF = "all" | "working" | "FILLED" | "PARTIAL" | "closed";
const WORKING = ["OPEN", "SENT", "PENDING_SEND"];

export default function OrdersPage() {
  return <Suspense fallback={<Loading />}><Orders /></Suspense>;
}

function Orders() {
  const me = useMe();
  const params = useSearchParams();
  const [tab, setTab] = useState<Tab>((params.get("tab") as Tab) || "orders");
  const [rows, setRows] = useState<O[] | null>(null);
  const [halts, setHalts] = useState<H[]>([]);
  const [error, setError] = useState("");
  const [sf, setSf] = useState<SF>("all");
  const [q, setQ] = useState("");
  const load = useCallback(() => {
    api<O[]>("/orders").then(setRows).catch((e) => setError(e.message));
    api<H[]>("/halts").then(setHalts).catch(() => {});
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
  const hl = Number(params.get("highlight"));
  const shown = (rows ?? []).filter((o) => {
    const s = orderStatus(o);
    const okS = sf === "all" || (sf === "working" && WORKING.includes(s)) || s === sf || (sf === "closed" && ["CANCELLED", "REJECTED", "EXPIRED"].includes(s));
    return okS && (q === "" || `${o.symbol} ${o.portfolio} ${o.tag} #${o.proposal_id}`.toLowerCase().includes(q.toLowerCase()));
  });

  return (
    <>
      <PageHeader title={<>Orders & Trades <span className="badge warn" style={{ verticalAlign: "middle" }}>Paper only</span></>}
        sub="Orders come only from approved proposals and are simulated (paper): LIMIT, CNC, day validity. The trade ledger is the real record of what was bought and sold."
        actions={(me?.role === "admin" || me?.role === "fund_manager") && <button className="danger" onClick={firmHalt}>Kill switch: halt all portfolios</button>} />
      {active.map((h) => (
        <div key={h.id} className="error row" style={{ alignItems: "center", justifyContent: "space-between" }}>
          <span>Halted: {h.portfolio} — {h.reason} (by {h.by}, {when(h.at)})</span>
          <button className="secondary" onClick={() => resume(h)}>Resume</button>
        </div>))}
      {error && <div className="error">{error}</div>}
      <PageTabs value={tab} onChange={setTab} tabs={[
        { id: "orders", label: "Paper orders", count: rows?.length },
        ...(me?.role !== "client" ? [{ id: "live" as Tab, label: "Live tickets (Zerodha)" }] : []),
        ...(me?.role !== "client" ? [{ id: "ledger" as Tab, label: "Trade ledger" }] : []),
        { id: "halts", label: "Halt history", count: halts.length },
      ]} />

      {tab === "live" && <LiveTicketsTable />}
      {tab === "orders" && <Card flush title={`${shown.length} order${shown.length === 1 ? "" : "s"}`} meta="Click an order for its status timeline, fills and pre-trade checks"
        actions={<>
          <input className="search" placeholder="Search stock, portfolio, tag" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search orders" />
          <Seg label="Status" value={sf} onChange={setSf} options={[{ id: "all", label: "All" }, { id: "working", label: "Working" }, { id: "FILLED", label: "Filled" }, { id: "PARTIAL", label: "Partial" }, { id: "closed", label: "Cancelled/rejected" }]} />
        </>}>
        {!rows ? <Loading /> : <DataTable rows={shown} rowKey={(o) => o.id} initial={{ key: "id", dir: -1 }}
          rowClass={(o) => (o.id === hl ? "open" : "")}
          empty={<Empty title="No orders">Approved proposals are sent as paper orders from their proposal page.</Empty>}
          expand={(o) => <OrderDetail id={o.id} />}
          cols={[
            { key: "id", label: "#", align: "l", sort: (o) => o.id, render: (o) => o.id },
            { key: "at", label: "Created", align: "l", sort: (o) => o.created_at, render: (o) => <span className="small">{when(o.created_at)}</span> },
            { key: "pf", label: "Portfolio", align: "l", sort: (o) => o.portfolio, render: (o) => o.portfolio },
            { key: "pr", label: "Proposal", align: "l", sort: (o) => o.proposal_id, render: (o) => <Link href={`/proposals/${o.proposal_id}`} onClick={(e) => e.stopPropagation()}>#{o.proposal_id}</Link> },
            { key: "sym", label: "Stock", align: "l", sort: (o) => o.symbol, render: (o) => <span className="sym">{o.symbol}</span> },
            { key: "side", label: "Side", align: "l", sort: (o) => o.side, render: (o) => <span className={`side ${o.side}`}>{o.side}</span> },
            { key: "qty", label: "Qty", sort: (o) => o.qty, render: (o) => o.qty },
            { key: "fq", label: "Filled", sort: (o) => o.filled_qty, render: (o) => `${o.filled_qty}/${o.qty}` },
            { key: "lp", label: "Limit", sort: (o) => Number(o.limit_price), render: (o) => rupees(o.limit_price) },
            { key: "fp", label: "Avg fill", sort: (o) => (o.avg_fill_price ? Number(o.avg_fill_price) : null), render: (o) => (o.avg_fill_price ? rupees(o.avg_fill_price) : "—") },
            { key: "st", label: "Status", align: "l", sort: (o) => orderStatus(o), render: (o) => <><Badge status={orderStatus(o)} /> <span className="chip">{o.mode}</span>{o.status_message && <span className="subline">{o.status_message}</span>}</> },
            { key: "tag", label: "Tag", align: "l", render: (o) => <span className="mono">{o.tag}</span> },
            { key: "x", label: "", render: (o) => (me?.role === "fund_manager" && WORKING.includes(o.status) ? <button className="link" onClick={(e) => { e.stopPropagation(); cancel(o); }}>Cancel</button> : null) },
          ]} />}
      </Card>}

      {tab === "ledger" && <Ledger />}

      {tab === "halts" && <Card flush title="Kill-switch history">
        <DataTable rows={halts} rowKey={(h) => h.id} initial={{ key: "at", dir: -1 }} empty={<Empty title="No halts recorded" />} cols={[
          { key: "at", label: "Halted", align: "l", sort: (h) => h.at, render: (h) => when(h.at) },
          { key: "pf", label: "Scope", align: "l", render: (h) => h.portfolio },
          { key: "re", label: "Reason", align: "l", render: (h) => <span className="wrap">{h.reason}</span> },
          { key: "by", label: "By", align: "l", render: (h) => h.by },
          { key: "st", label: "Status", align: "l", render: (h) => (h.resumed_at ? <Badge status="resolved" label={`Resumed ${when(h.resumed_at)} by ${h.resumed_by}`} /> : <Badge status="failed" label="Active" />) },
        ]} />
      </Card>}
    </>
  );
}

function OrderDetail({ id }: { id: number }) {
  const [o, setO] = useState<OD | null>(null);
  useEffect(() => { api<OD>(`/orders/${id}`).then(setO).catch(() => {}); }, [id]);
  if (!o) return <Loading />;
  return (
    <div className="grid cols-3">
      <div><h3>Status timeline</h3><ul className="timeline">{o.events.map((e, i) => (
        <li key={i}><Badge status={e.status} /> <span className="muted small">{e.source}</span><div className="when">{when(e.at)}{e.message && ` · ${e.message}`}</div></li>))}</ul></div>
      <div><h3>Fills</h3>{o.fills?.length ? <div className="list-rows">{o.fills.map((f, i) => (
        <div key={i}><span>{f.qty} @ {rupees(f.price)}</span><span className="muted small">LTP {rupees(f.ltp_at_fill)} · {when(f.at)}</span></div>))}</div> : <p className="muted small">No fills.</p>}</div>
      <div><h3>Pre-trade checks at send</h3>{(o.checks ?? []).map((c, i) => (
        <div key={i} className="risk info"><Badge status={c.ok ? "ok" : "failed"} label={c.ok ? "Pass" : "Fail"} /><span>{c.name}: <span className="small muted">{c.detail}</span></span></div>))}</div>
    </div>
  );
}

function Ledger() {
  const [rows, setRows] = useState<Activity[] | null>(null);
  const [f, setF] = useState<"all" | "trade" | "cash">("all");
  const [q, setQ] = useState("");
  useEffect(() => { api<Activity[]>("/activity?limit=200").then(setRows).catch(() => setRows([])); }, []);
  const shown = (rows ?? []).filter((a) => (f === "all" || a.type === f) &&
    (q === "" || `${a.portfolio} ${a.symbol ?? ""} ${a.kind ?? ""}`.toLowerCase().includes(q.toLowerCase())));
  return (
    <Card flush title="Trade ledger" meta="Trades and cash movements across your portfolios (latest 200). Per-portfolio CSV exports are on Reports."
      actions={<>
        <input className="search" placeholder="Search stock or portfolio" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search ledger" />
        <Seg label="Type" value={f} onChange={setF} options={[{ id: "all", label: "All" }, { id: "trade", label: "Trades" }, { id: "cash", label: "Cash" }]} />
      </>}>
      {!rows ? <Loading /> : <DataTable rows={shown} rowKey={(a) => `${a.type}${a.id}`} initial={{ key: "on", dir: -1 }} empty={<Empty title="No entries" />} cols={[
        { key: "on", label: "Date", align: "l", sort: (a) => a.on, render: (a) => shortDate(a.on) },
        { key: "pf", label: "Portfolio", align: "l", sort: (a) => a.portfolio, render: (a) => <Link href={`/portfolios/${a.portfolio_id}?tab=ledger`}>{a.portfolio}</Link> },
        { key: "ty", label: "Type", align: "l", sort: (a) => a.type, render: (a) => (a.type === "trade" ? <span className={`side ${a.side}`}>{a.side}</span> : <span className="chip" style={{ textTransform: "capitalize" }}>{a.kind}</span>) },
        { key: "sym", label: "Stock", align: "l", sort: (a) => a.symbol ?? "", render: (a) => (a.symbol ? <span className="sym">{a.symbol}</span> : "—") },
        { key: "qty", label: "Qty", sort: (a) => a.qty ?? null, render: (a) => a.qty ?? "—" },
        { key: "px", label: "Price", sort: (a) => (a.price ? Number(a.price) : null), render: (a) => (a.price ? rupees(a.price) : "—") },
        { key: "amt", label: "Amount", sort: (a) => Number(a.amount), td: (a) => (a.type === "cash" ? (a.kind === "withdrawal" || a.kind === "charge" ? "neg" : "pos") : ""), render: (a) => rupees(a.amount) },
        { key: "ch", label: "Charges", render: (a) => (a.charges ? rupees(a.charges) : "—") },
        { key: "src", label: "Source", align: "l", render: (a) => (a.source ? <span className="chip">{a.source}</span> : "—") },
      ]} />}
    </Card>
  );
}

"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, type Summary } from "@/lib/api";
import { when } from "@/lib/format";
import { useMe } from "@/lib/session";
import { Badge, Kpi, PageHeader } from "@/lib/ui";

type Alert = { id: number; portfolio_id: number | null; kind: string; message: string; proposal_id: number | null; created_at: string };
type Brk = { id: number; portfolio_id: number; kind: string; symbol: string | null; expected: string; actual: string; detail: string;
  opened_at: string; resolved_by: string | null; resolved_at: string | null; resolution: string };
type Run = { id: number; portfolio_id: number; started_at: string; status: string; by: string; trades_added: number;
  trades_skipped: number; breaks: number; message: string };
type CA = { id: number; symbol: string; kind: string; ex_date: string; ratio_new: number; ratio_old: number; note: string; created_by: string };


export default function OperationsPage() {
  const me = useMe();
  const [ports, setPorts] = useState<Summary[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [breaks, setBreaks] = useState<Brk[]>([]);
  const [runs, setRuns] = useState<Run[]>([]);
  const [actions, setActions] = useState<CA[]>([]);
  const [showResolved, setShowResolved] = useState(false);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const isFM = me?.role === "fund_manager";
  const name = (id: number | null) => ports.find((p) => p.id === id)?.name ?? (id == null ? "All" : `#${id}`);

  const load = useCallback(async () => {
    try {
      const p = await api<Summary[]>("/portfolios");
      setPorts(p);
      setAlerts(await api<Alert[]>("/alerts"));
      setBreaks(await api<Brk[]>(`/recon/breaks?status=${showResolved ? "all" : "open"}`));
      setActions(await api<CA[]>("/corporate-actions"));
      const all = (await Promise.all(p.map((x) => api<Run[]>(`/portfolios/${x.id}/sync-runs`)))).flat();
      setRuns(all.sort((a, b) => b.id - a.id).slice(0, 20));
    } catch (e) { setError((e as Error).message); }
  }, [showResolved]);
  useEffect(() => { load(); }, [load]);

  async function act(fn: () => Promise<unknown>, ok?: string) {
    setError(""); setMsg("");
    try { await fn(); if (ok) setMsg(ok); load(); } catch (e) { setError((e as Error).message); }
  }
  async function syncAll() {
    setError(""); setMsg("");
    try {
      const out = await Promise.all(ports.map((p) => api<Run>(`/portfolios/${p.id}/sync`, { method: "POST" })));
      setMsg(out.map((r) => `${name(r.portfolio_id)}: ${r.status}, ${r.trades_added} trade(s) imported, ${r.breaks} new break(s)`).join(" · "));
      load();
    } catch (e) { setError((e as Error).message); }
  }

  return (
    <>
      <PageHeader title="Operations" sub="Broker sync, reconciliation against Zerodha holdings, alerts and corporate actions."
        actions={isFM && <button onClick={syncAll}>Sync with broker now</button>} />
      <div className="kpis">
        <Kpi label="Unacknowledged alerts" value={alerts.length} tone={alerts.length ? "flag" : ""} sub="From rules and sync" />
        <Kpi label="Open reconciliation breaks" value={breaks.filter((b) => !b.resolved_at).length} tone={breaks.some((b) => !b.resolved_at) ? "neg" : "pos"} sub="Each blocks new proposals" />
        <Kpi label="Last sync" value={runs[0] ? <Badge status={runs[0].status === "ok" ? "ok" : "failed"} label={runs[0].status} /> : "—"} sub={runs[0] ? `${name(runs[0].portfolio_id)} · ${when(runs[0].started_at)}` : "No syncs yet"} />
        <Kpi label="Corporate actions" value={actions.length} sub="Splits and bonuses on record" />
      </div>
      {msg && <div className="ok">{msg}</div>}
      {error && <div className="error">{error}</div>}

      <div className="panel">
        <h2>Alerts <span className="muted small">({alerts.length} unacknowledged)</span></h2>
        {alerts.length === 0 ? <p className="muted small">Nothing needs attention.</p> : (
          <table><tbody>{alerts.map((a) => (
            <tr key={a.id}><td className="l small">{when(a.created_at)}</td><td className="l"><span className="chip">{a.kind}</span></td>
              <td className="l small">{name(a.portfolio_id)}</td><td className="l" style={{ whiteSpace: "normal" }}>{a.message}
                {a.proposal_id && <> · <Link href={`/proposals/${a.proposal_id}`}>proposal #{a.proposal_id}</Link></>}</td>
              <td><button className="link" onClick={() => act(() => api(`/alerts/${a.id}/ack`, { method: "POST" }))}>Acknowledge</button></td></tr>))}</tbody></table>)}
      </div>

      <div className="panel">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h2>Reconciliation breaks</h2>
          <label className="small" style={{ margin: 0 }}><input type="checkbox" style={{ width: "auto" }} checked={showResolved} onChange={(e) => setShowResolved(e.target.checked)} /> show resolved</label>
        </div>
        <p className="muted small">An open break blocks new proposals for that portfolio. Fix the cause first (a missing trade, a corporate action), sync again, then resolve with an explanation.</p>
        {breaks.length === 0 ? <p className="muted small">No breaks.</p> : (
          <table><thead><tr><th className="l">Portfolio</th><th className="l">Kind</th><th className="l">Stock</th><th>Ledger</th><th>Zerodha</th><th className="l">Detail</th><th /></tr></thead>
            <tbody>{breaks.map((b) => (
              <tr key={b.id}><td className="l">{name(b.portfolio_id)}</td><td className="l">{b.kind}</td><td className="l">{b.symbol ?? "—"}</td>
                <td>{b.expected}</td><td>{b.actual}</td><td className="l small" style={{ whiteSpace: "normal" }}>{b.detail}
                  {b.resolved_at && <div><Badge status="resolved" /> {b.resolved_by}: {b.resolution}</div>}</td>
                <td>{isFM && !b.resolved_at && <button className="link" onClick={() => {
                  const resolution = window.prompt("How was this explained or fixed?");
                  if (resolution) act(() => api(`/recon/breaks/${b.id}/resolve`, { method: "POST", json: { resolution } }), "Resolved.");
                }}>Resolve</button>}</td></tr>))}</tbody></table>)}
      </div>

      <div className="panel">
        <h2>Recent syncs</h2>
        {runs.length === 0 ? <p className="muted small">No syncs yet. The scheduler syncs at 09:20 and every 15 minutes while the market is open.</p> : (
          <table><thead><tr><th className="l">When</th><th className="l">Portfolio</th><th className="l">Status</th><th>Trades in</th><th>Skipped</th><th>New breaks</th><th className="l">By</th><th className="l">Message</th></tr></thead>
            <tbody>{runs.map((r) => <tr key={r.id}><td className="l small">{when(r.started_at)}</td><td className="l">{name(r.portfolio_id)}</td>
              <td className="l"><Badge status={r.status === "ok" ? "ok" : "failed"} label={r.status} /></td><td>{r.trades_added}</td><td>{r.trades_skipped}</td><td>{r.breaks}</td>
              <td className="l small">{r.by}</td><td className="l small" style={{ whiteSpace: "normal" }}>{r.message}</td></tr>)}</tbody></table>)}
      </div>

      <CorporateActions actions={actions} canAdd={isFM || me?.role === "admin"} act={act} />
    </>
  );
}

function CorporateActions({ actions, canAdd, act }: { actions: CA[]; canAdd: boolean; act: (fn: () => Promise<unknown>, ok?: string) => void }) {
  const [f, setF] = useState({ symbol: "", kind: "split", ex_date: "", ratio_new: "2", ratio_old: "1", note: "" });
  const set = (k: string) => (e: { target: { value: string } }) => setF({ ...f, [k]: k === "symbol" ? e.target.value.toUpperCase() : e.target.value });
  return (
    <div className="panel">
      <h2>Corporate actions</h2>
      <p className="muted small">Splits and bonuses adjust every portfolio&apos;s lots from the ex-date: quantity changes, total cost doesn&apos;t. Bonus shares are dated the ex-date for holding-period purposes (confirm with your CA).</p>
      {actions.length > 0 && <table><thead><tr><th className="l">Ex-date</th><th className="l">Stock</th><th className="l">Kind</th><th className="l">Ratio (new:old)</th><th className="l">Note</th><th className="l">By</th></tr></thead>
        <tbody>{actions.map((a) => <tr key={a.id}><td className="l">{a.ex_date}</td><td className="l">{a.symbol}</td><td className="l">{a.kind}</td>
          <td className="l">{a.ratio_new}:{a.ratio_old}</td><td className="l small">{a.note}</td><td className="l small">{a.created_by}</td></tr>)}</tbody></table>}
      {canAdd && (
        <form className="row" style={{ marginTop: 12 }} onSubmit={(e) => {
          e.preventDefault();
          if (!window.confirm(`Apply ${f.kind} ${f.ratio_new}:${f.ratio_old} to ${f.symbol} from ${f.ex_date} in every portfolio?`)) return;
          act(() => api("/corporate-actions", { method: "POST", json: { ...f, ratio_new: Number(f.ratio_new), ratio_old: Number(f.ratio_old) } }), "Corporate action recorded.");
        }}>
          <div><label>Stock</label><input style={{ width: 120 }} required value={f.symbol} onChange={set("symbol")} /></div>
          <div><label>Kind</label><select style={{ width: 100 }} value={f.kind} onChange={set("kind")}><option value="split">split</option><option value="bonus">bonus</option></select></div>
          <div><label>Ex-date</label><input type="date" required value={f.ex_date} onChange={set("ex_date")} /></div>
          <div><label>New</label><input className="num" style={{ width: 70 }} value={f.ratio_new} onChange={set("ratio_new")} /></div>
          <div><label>Old</label><input className="num" style={{ width: 70 }} value={f.ratio_old} onChange={set("ratio_old")} /></div>
          <div><label>Note</label><input style={{ width: 220 }} value={f.note} onChange={set("note")} /></div>
          <button type="submit">Add</button>
        </form>)}
    </div>
  );
}

"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, type PropSummary, type Summary } from "@/lib/api";
import { pct, pp, rupees, tone, when } from "@/lib/format";
import { RiskList, type Impact } from "@/lib/proposal";
import { useMe } from "@/lib/session";
import { Badge, Card, Empty, Loading, PageHeader, Seg, proposalStatus } from "@/lib/ui";

type Detail = PropSummary & {
  maker: string; notes: string[]; trigger_id: number | null; actions: string[];
  lines_detail: { id: number; symbol: string; side: string; qty: number; ref_price: string; value: string; expected_realised: string; reason: string }[];
  events: { action: string; comment: string }[]; impact: Impact | null;
};
type Alert = { id: number; portfolio_id: number | null; kind: string; message: string; proposal_id: number | null; created_at: string };

const NEXT_STEP: Record<string, string> = {
  draft: "Submit for approval", submitted: "Awaiting a checker's decision", reviewed: "Awaiting approval",
  approved: "Approved: send as paper orders",
};

export default function RecommendationsPage() {
  const me = useMe();
  const [recs, setRecs] = useState<Detail[] | null>(null);
  const [ports, setPorts] = useState<Summary[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [pf, setPf] = useState("all");
  const [order, setOrder] = useState<"newest" | "value">("newest");
  const [error, setError] = useState("");

  useEffect(() => {
    (async () => {
      try {
        const open = await api<PropSummary[]>("/proposals?status=open");
        setRecs(await Promise.all(open.slice(0, 30).map((p) => api<Detail>(`/proposals/${p.id}`))));
        setPorts(await api<Summary[]>("/portfolios"));
        setAlerts(await api<Alert[]>("/alerts").catch(() => []));
      } catch (e) { setError((e as Error).message); }
    })();
  }, []);

  if (error) return <div className="error">{error}</div>;
  if (!recs) return <Loading what="Loading recommendations" />;
  const shown = recs.filter((r) => pf === "all" || String(r.portfolio_id) === pf)
    .sort((a, b) => (order === "value" ? Number(b.value) - Number(a.value) : b.id - a.id));
  const drift = ports.filter((p) => p.outside_band > 0 && !recs.some((r) => r.portfolio_id === p.id && r.kind === "rebalance"));
  const canSim = me?.role === "fund_manager" || me?.role === "analyst";

  return (
    <>
      <PageHeader title="Recommendations"
        sub="Open proposals from the simulators and rules, each with what it does, why, its effect on the portfolio and its risks. Nothing here is an order: decisions follow the maker-checker workflow."
        actions={<>
          <select className="inline" value={pf} onChange={(e) => setPf(e.target.value)} aria-label="Portfolio">
            <option value="all">All portfolios</option>{ports.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <Seg label="Sort" value={order} onChange={setOrder} options={[{ id: "newest", label: "Newest" }, { id: "value", label: "Largest" }]} />
        </>} />

      {(drift.length > 0 || alerts.length > 0) && <Card title="Signals without a proposal yet" meta="From current weights and rule alerts">
        <div className="list-rows">
          {drift.filter((p) => pf === "all" || String(p.id) === pf).map((p) => (
            <div key={p.id}><span><Badge status="open" label="Outside band" /> <b>{p.name}</b>: {p.outside_band} weight(s) beyond the rebalance band (max {Number(p.max_deviation).toFixed(2)} pp).</span>
              {canSim && <Link className="btn secondary" href={`/portfolios/${p.id}?tab=simulate`}>Run rebalance simulator</Link>}</div>))}
          {alerts.filter((a) => pf === "all" || String(a.portfolio_id) === pf).slice(0, 6).map((a) => (
            <div key={a.id}><span><span className="chip">{a.kind}</span> {a.message} <span className="muted small">· {when(a.created_at)}</span></span>
              {a.proposal_id ? <Link href={`/proposals/${a.proposal_id}`}>Proposal #{a.proposal_id}</Link> : <Link href="/operations">Operations</Link>}</div>))}
        </div>
      </Card>}

      {shown.length === 0 ? <Card><Empty title="No open recommendations">
        {canSim ? <>Use a portfolio&apos;s <b>Simulate &amp; propose</b> tab (rebalance, profit booking, withdrawal and more) or enable rules on <Link href="/rules">Risk &amp; Rules</Link>.</> : "New proposals will appear here."}
      </Empty></Card> : shown.map((r) => <Rec key={r.id} r={r} />)}
    </>
  );
}

function Rec({ r }: { r: Detail }) {
  const im = r.impact;
  const rationale = r.events.find((e) => e.action === "created")?.comment;
  const st = proposalStatus(r);
  const worst = im?.risks.some((x) => x.level === "critical") ? "critical" : im?.risks.some((x) => x.level === "warning") ? "warning" : null;
  return (
    <article className="rec">
      <div className="rec-head">
        <div>
          <h2>{r.lines_detail.map((l) => `${l.side === "BUY" ? "Buy" : "Sell"} ${l.qty} ${l.symbol}`).join(", ")}</h2>
          <div className="small muted">{r.kind_label} · <Link href={`/portfolios/${r.portfolio_id}`}>{r.portfolio}</Link> · proposed by {r.created_by} · {when(r.created_at)}</div>
        </div>
        <div className="row" style={{ alignItems: "center" }}>
          {worst && <Badge status={worst === "critical" ? "failed" : "open"} label={worst === "critical" ? "Blocking risk" : "Review risks"} />}
          <Badge status={st} />
        </div>
      </div>
      <div className="rec-body">
        <div>
          <h3>Why</h3>
          <p style={{ margin: "0 0 6px" }}>{rationale || <span className="muted">No rationale given.</span>}</p>
          <ul className="small" style={{ margin: "0 0 12px", paddingLeft: 18, color: "var(--ink-2)" }}>
            {r.lines_detail.map((l) => <li key={l.id}><b>{l.symbol}</b>: {l.reason}</li>)}
          </ul>
          <h3>Allocation now → after</h3>
          {im ? <div className="table-wrap"><table>
            <thead><tr><th className="l">Stock</th><th className="l">Action</th><th>Qty</th><th>Value</th><th>Current</th><th>Target</th><th>After</th><th>Dev. after</th></tr></thead>
            <tbody>{im.lines.map((x) => (
              <tr key={x.symbol + x.side}><td className="l"><span className="sym">{x.symbol}</span></td><td className="l"><span className={`side ${x.side}`}>{x.side}</span></td>
                <td>{x.qty}</td><td>{rupees(x.value)}</td><td>{pct(x.weight_before)}</td><td>{pct(x.target)}</td><td><b>{pct(x.weight_after)}</b></td><td>{pp(x.deviation_after)}</td></tr>))}
              <tr><td className="l">Cash</td><td /><td /><td /><td>{pct(im.cash_pct_before)}</td><td /><td><b>{pct(im.cash_pct_after)}</b></td><td /></tr>
            </tbody></table></div> : <p className="muted small">Impact is unavailable.</p>}
        </div>
        <div>
          <h3>Expected impact</h3>
          <dl className="facts">
            <dt>Trade value</dt><dd>{rupees(r.value)}</dd>
            {im && <><dt>Cash</dt><dd>{rupees(im.cash_before)} → {rupees(im.cash_after)}</dd></>}
            <dt>Realised P&amp;L</dt><dd className={tone(r.expected_realised)}>{rupees(r.expected_realised)} <span className="muted small">avg cost</span></dd>
            <dt>Estimated costs</dt><dd className="small muted">Not modelled; from the contract note.</dd>
          </dl>
          <h3 style={{ marginTop: 14 }}>Risks</h3>
          {im ? <RiskList risks={im.risks} /> : <p className="muted small">—</p>}
        </div>
      </div>
      <div className="rec-foot">
        <span className="small muted">Next step: <b>{NEXT_STEP[r.status] ?? r.status}</b>{r.expires_at && ` · expires ${when(r.expires_at)}`}</span>
        <Link className="btn" href={`/proposals/${r.id}`}>{r.actions.length || r.ready_to_send ? "Review & decide" : "Open proposal"}</Link>
      </div>
    </article>
  );
}

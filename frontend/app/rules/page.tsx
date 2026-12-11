"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, type Summary } from "@/lib/api";
import { rupees } from "@/lib/format";
import { useMe } from "@/lib/session";
import { Badge, Card, Kpi, PageHeader } from "@/lib/ui";
import type { Detail, Limits } from "@/lib/api";
import { pct, when } from "@/lib/format";

type Rule = {
  id: number; portfolio_id: number; name: string; type: string; params: Record<string, unknown>;
  version: number; enabled: boolean; created_by: string; enabled_by: string | null;
  last_evaluated_at: string | null; needs_backtest: boolean; signed_off_backtest: number | null;
  enable_blocked: string | null;
};
type BT = { id: number; rule_version: number; data_source: string; run_by: string; run_at: string;
  signed_off_by: string | null; sign_off_comment: string;
  result: { horizon: number; sessions: number; first_day: string | null; last_day: string | null;
    summary: { signals: number; judged: number; hit_rate_pct: string | null; avg_forward_in_favour_pct: string | null;
      worst_forward_in_favour_pct: string | null; baseline: Record<string, { buy_hold_pct: string; max_drawdown_pct: string }> };
    signals: { symbol: string; day: string; action: string; close: string; forward_pct?: string; in_favour_pct?: string }[] } };
type Trig = { id: number; symbol: string | null; action: string; message: string; outcome: string; outcome_detail: string;
  proposal_id: number | null; session_day: string; rule_version: number };
type RuleDetail = Rule & { backtests: BT[]; triggers: Trig[] };

const TYPES: Record<string, string> = {
  gain: "Gain from average cost → propose partial sell",
  drawdown: "Drawdown from average cost → alert only",
  band: "Outside rebalance band → propose rebalance",
  fib: "Fibonacci level on a hand-picked swing",
};

function describe(r: Rule) {
  const p = r.params as Record<string, string | null>;
  const sym = p.symbol ?? "every holding";
  switch (r.type) {
    case "gain": return `${sym}: up ≥ ${p.threshold_pct}% → sell ${Number(p.sell_fraction) * 100}%`;
    case "drawdown": return `${sym}: down ≤ ${p.threshold_pct}% → alert`;
    case "band": return "Any weight outside the band → rebalance";
    case "fib": return `${p.symbol}: swing ${p.swing_low}–${p.swing_high}, ${p.intent}`;
  }
  return "";
}

export default function RulesPage() {
  const me = useMe();
  const [ports, setPorts] = useState<Summary[]>([]);
  const [pid, setPid] = useState<number | null>(null);
  const [rules, setRules] = useState<Rule[] | null>(null);
  const [open, setOpen] = useState<RuleDetail | null>(null);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const isFM = me?.role === "fund_manager";

  useEffect(() => {
    api<Summary[]>("/portfolios").then((p) => { setPorts(p); if (p.length) setPid(p[0].id); })
      .catch((e) => setError(e.message));
  }, []);
  const load = useCallback(() => {
    if (pid == null) return;
    api<Rule[]>(`/portfolios/${pid}/rules`).then(setRules).catch((e) => setError(e.message));
  }, [pid]);
  useEffect(load, [load]);
  const reopen = (id: number) => api<RuleDetail>(`/rules/${id}`).then(setOpen);

  async function act(fn: () => Promise<unknown>, ok?: string) {
    setError(""); setMsg("");
    try { await fn(); if (ok) setMsg(ok); load(); if (open) reopen(open.id); }
    catch (e) { setError((e as Error).message); }
  }
  async function evaluate() {
    setError(""); setMsg("");
    try {
      const fired = await api<{ id: number; message: string; outcome: string; proposal_id: number | null }[]>("/rules/evaluate", { method: "POST" });
      setMsg(fired.length ? `${fired.length} trigger(s): ` + fired.map((f) => f.message).join(" · ") : "No rule fired.");
      load(); if (open) reopen(open.id);
    } catch (e) { setError((e as Error).message); }
  }

  return (
    <>
      <PageHeader title="Risk & Rules"
        sub={<>Limits that every order must pass, and rules that watch the portfolio. A rule that fires creates an alert and, where it can, a <strong>draft proposal</strong>. It never places an order.</>}
        actions={<>
          <select className="inline" value={pid ?? ""} onChange={(e) => { setPid(Number(e.target.value)); setOpen(null); }} aria-label="Portfolio">
            {ports.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <button className="secondary" onClick={() => act(() => api(`/portfolios/${pid}/candles/refresh`, { method: "POST" }), "Price history refreshed.")}>Refresh price history</button>
          <button onClick={evaluate}>Evaluate now</button>
        </>} />
      {pid != null && <RiskLimits pid={pid} />}
      {msg && <div className="ok">{msg}</div>}
      {error && <div className="error">{error}</div>}

      <div className="panel">
        <h2>Rules <span className="muted small">for this portfolio</span></h2>
        {!rules ? <p className="muted">Loading…</p> : rules.length === 0 ? <p className="muted">No rules yet.</p> : (
          <table>
            <thead><tr><th className="l">Name</th><th className="l">Condition</th><th>Version</th><th className="l">Back-test</th><th className="l">State</th><th /></tr></thead>
            <tbody>{rules.map((r) => (
              <tr key={r.id} className="click" onClick={() => open?.id === r.id ? setOpen(null) : reopen(r.id)}>
                <td className="l">{r.name}</td><td className="l small">{describe(r)}</td><td>v{r.version}</td>
                <td className="l small">{!r.needs_backtest ? <span className="muted">not required</span> : r.signed_off_backtest ? <span className="chip good">signed off #{r.signed_off_backtest}</span> : <span className="chip warn">needs sign-off</span>}</td>
                <td className="l">{r.enabled ? <Badge status="ok" label="Enabled" /> : <Badge status="cancelled" label="Disabled" />}</td>
                <td>
                  {r.enabled
                    ? <button className="link" onClick={(e) => { e.stopPropagation(); act(() => api(`/rules/${r.id}/disable`, { method: "POST" })); }}>Disable</button>
                    : isFM && <button className="link" disabled={!!r.enable_blocked} title={r.enable_blocked ?? ""}
                        onClick={(e) => { e.stopPropagation(); act(() => api(`/rules/${r.id}/enable`, { method: "POST" })); }}>Enable</button>}
                </td>
              </tr>))}</tbody>
          </table>
        )}
      </div>

      {open && <RulePanel rule={open} isFM={isFM} act={act} />}
      {pid != null && <NewRule pid={pid} onCreated={(id) => { load(); reopen(id); }} />}
      <FibCalc />
    </>
  );
}

function RulePanel({ rule, isFM, act }: { rule: RuleDetail; isFM: boolean; act: (fn: () => Promise<unknown>, ok?: string) => void }) {
  const [horizon, setHorizon] = useState("20");
  return (
    <div className="panel">
      <h2>{rule.name} <span className="muted small">v{rule.version} · {TYPES[rule.type]}</span></h2>
      {rule.enable_blocked && <div className="note">{rule.enable_blocked}</div>}
      <pre className="small" style={{ background: "#f6f7f9", padding: 8, borderRadius: 6, overflowX: "auto" }}>{JSON.stringify(rule.params, null, 2)}</pre>

      <h2 style={{ marginTop: 16 }}>Back-tests</h2>
      <p className="muted small">Measures what the price did over the next N sessions after each signal, in the direction the rule acts (a sell signal is &ldquo;in favour&rdquo; if the price then fell). Compare with simply holding. Past results don&apos;t predict future returns.</p>
      <div className="row">
        <div><label>Horizon (sessions)</label><input className="num" value={horizon} onChange={(e) => setHorizon(e.target.value)} /></div>
        <button onClick={() => act(() => api(`/rules/${rule.id}/backtest`, { method: "POST", json: { horizon: Number(horizon) } }), "Back-test finished.")}>Run back-test</button>
      </div>
      {rule.backtests.map((b) => (
        <div key={b.id} className="panel" style={{ marginTop: 12 }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <strong>#{b.id} · v{b.rule_version} · {b.result.horizon}-session horizon · {b.result.first_day} → {b.result.last_day}</strong>
            {b.data_source.includes("sample") && <span className="chip warn">sample data — not real prices</span>}
          </div>
          <table style={{ marginTop: 8 }}>
            <thead><tr><th className="l">Signals</th><th>Judged</th><th>Hit rate</th><th>Avg in favour</th><th>Worst</th><th className="l">Buy &amp; hold (per stock)</th></tr></thead>
            <tbody><tr>
              <td className="l">{b.result.summary.signals}</td><td>{b.result.summary.judged}</td>
              <td>{b.result.summary.hit_rate_pct ?? "—"}%</td><td>{b.result.summary.avg_forward_in_favour_pct ?? "—"}%</td>
              <td>{b.result.summary.worst_forward_in_favour_pct ?? "—"}%</td>
              <td className="l small">{Object.entries(b.result.summary.baseline).map(([s, v]) => `${s} ${v.buy_hold_pct}% (max DD ${v.max_drawdown_pct}%)`).join(" · ")}</td>
            </tr></tbody>
          </table>
          {b.result.signals.length > 0 && <details style={{ marginTop: 8 }}><summary className="small">Signals ({b.result.signals.length})</summary>
            <table><thead><tr><th className="l">Day</th><th className="l">Stock</th><th className="l">Action</th><th>Close</th><th>Forward</th><th>In favour</th></tr></thead>
              <tbody>{b.result.signals.map((s, i) => <tr key={i}><td className="l">{s.day}</td><td className="l">{s.symbol}</td><td className="l">{s.action}</td><td>{rupees(s.close)}</td><td>{s.forward_pct ?? "—"}%</td><td>{s.in_favour_pct ?? "—"}%</td></tr>)}</tbody></table></details>}
          <p className="small muted">Run by {b.run_by} · {new Date(b.run_at).toLocaleString("en-IN")}
            {b.signed_off_by && <> · <span className="pos">signed off by {b.signed_off_by}: &ldquo;{b.sign_off_comment}&rdquo;</span></>}</p>
          {isFM && !b.signed_off_by && b.rule_version === rule.version && (
            <button className="secondary" onClick={() => {
              const comment = window.prompt(b.data_source.includes("sample")
                ? "This back-test used SAMPLE data. Sign-off comment (why it is acceptable anyway)?"
                : "Sign-off comment?");
              if (comment) act(() => api(`/rules/${rule.id}/backtests/${b.id}/signoff`, { method: "POST", json: { comment } }), "Signed off.");
            }}>Sign off this back-test</button>)}
        </div>))}

      <h2 style={{ marginTop: 16 }}>Triggers</h2>
      {rule.triggers.length === 0 ? <p className="muted small">Not fired yet.</p> : (
        <table><thead><tr><th className="l">Session</th><th className="l">Stock</th><th className="l">Message</th><th className="l">Outcome</th><th className="l">Proposal</th></tr></thead>
          <tbody>{rule.triggers.map((t) => <tr key={t.id}><td className="l">{t.session_day}</td><td className="l">{t.symbol ?? "—"}</td>
            <td className="l small">{t.message}</td><td className="l small">{t.outcome} {t.outcome_detail}</td>
            <td className="l">{t.proposal_id ? <Link href={`/proposals/${t.proposal_id}`}>#{t.proposal_id}</Link> : "—"}</td></tr>)}</tbody></table>)}
    </div>
  );
}

function NewRule({ pid, onCreated }: { pid: number; onCreated: (id: number) => void }) {
  const [type, setType] = useState("gain");
  const [f, setF] = useState<Record<string, string>>({ name: "", symbol: "", threshold_pct: "20", sell_fraction: "0.25",
    cooldown_sessions: "5", swing_low: "", swing_high: "", intent: "profit", risk_pct: "1" });
  const [error, setError] = useState("");
  const set = (k: string) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function save(e: React.FormEvent) {
    e.preventDefault(); setError("");
    const params: Record<string, unknown> = { type, cooldown_sessions: Number(f.cooldown_sessions) };
    if (type === "gain" || type === "drawdown") {
      params.symbol = f.symbol || null; params.threshold_pct = f.threshold_pct;
      if (type === "gain") params.sell_fraction = f.sell_fraction;
    }
    if (type === "fib") Object.assign(params, { symbol: f.symbol, swing_low: f.swing_low, swing_high: f.swing_high,
      intent: f.intent, sell_fraction: f.sell_fraction, risk_pct: f.risk_pct });
    try {
      const r = await api<{ id: number }>(`/portfolios/${pid}/rules`, { method: "POST", json: { name: f.name, params } });
      onCreated(r.id);
    } catch (err) { setError((err as Error).message); }
  }

  return (
    <form className="panel" onSubmit={save}>
      <h2>New rule <span className="muted small">(created disabled)</span></h2>
      <div className="row">
        <div style={{ width: 220 }}><label>Name</label><input required value={f.name} onChange={set("name")} /></div>
        <div style={{ width: 320 }}><label>Type</label>
          <select value={type} onChange={(e) => { setType(e.target.value); if (e.target.value === "drawdown") setF({ ...f, threshold_pct: "-20" }); else if (e.target.value === "gain") setF({ ...f, threshold_pct: "20" }); }}>
            {Object.entries(TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select></div>
        {type !== "band" && <div><label>Stock{type !== "fib" && " (blank = every holding)"}</label><input style={{ width: 130 }} value={f.symbol} onChange={(e) => setF({ ...f, symbol: e.target.value.toUpperCase() })} required={type === "fib"} /></div>}
        {(type === "gain" || type === "drawdown") && <div><label>Threshold %</label><input className="num" value={f.threshold_pct} onChange={set("threshold_pct")} /></div>}
        {type === "fib" && <>
          <div><label>Swing low ₹</label><input className="num" required value={f.swing_low} onChange={set("swing_low")} /></div>
          <div><label>Swing high ₹</label><input className="num" required value={f.swing_high} onChange={set("swing_high")} /></div>
          <div><label>Intent</label><select style={{ width: 150 }} value={f.intent} onChange={set("intent")}>
            <option value="profit">profit (sell at extension)</option><option value="risk_exit">risk exit (below 78.6%)</option>
            <option value="entry">entry (in 50–61.8% zone)</option><option value="display">display only</option></select></div>
          {f.intent === "entry" && <div><label>Risk % of portfolio</label><input className="num" value={f.risk_pct} onChange={set("risk_pct")} /></div>}
        </>}
        {(type === "gain" || (type === "fib" && ["profit", "risk_exit"].includes(f.intent))) && <div><label>Sell fraction</label><input className="num" value={f.sell_fraction} onChange={set("sell_fraction")} /></div>}
        <div><label>Cooldown (sessions)</label><input className="num" value={f.cooldown_sessions} onChange={set("cooldown_sessions")} /></div>
        <button type="submit">Create</button>
      </div>
      {(type === "gain" || type === "fib") && <p className="muted small">This type needs a back-test signed off by a fund manager before it can be enabled.</p>}
      {error && <div className="error">{error}</div>}
    </form>
  );
}

function FibCalc() {
  const [low, setLow] = useState("400");
  const [high, setHigh] = useState("500");
  const [lv, setLv] = useState<Record<string, string> | null>(null);
  const [error, setError] = useState("");
  return (
    <div className="panel">
      <h2>Fibonacci levels</h2>
      <div className="row">
        <div><label>Swing low ₹</label><input className="num" value={low} onChange={(e) => setLow(e.target.value)} /></div>
        <div><label>Swing high ₹</label><input className="num" value={high} onChange={(e) => setHigh(e.target.value)} /></div>
        <button className="secondary" onClick={() => { setError(""); api<Record<string, string>>(`/fib?low=${encodeURIComponent(low)}&high=${encodeURIComponent(high)}`).then(setLv).catch((e) => setError(e.message)); }}>Calculate</button>
      </div>
      {error && <div className="error">{error}</div>}
      {lv && <table style={{ marginTop: 8, maxWidth: 400 }}><tbody>{Object.entries(lv).map(([k, v]) => <tr key={k}><td className="l">{k}</td><td>{rupees(v)}</td></tr>)}</tbody></table>}
      <p className="muted small">Levels are a technical-analysis convention, not a prediction. The swing points are your choice and are recorded with the rule.</p>
    </div>
  );
}

type Halt = { id: number; portfolio_id: number | null; portfolio: string; reason: string; by: string; at: string; resumed_at: string | null };

function RiskLimits({ pid }: { pid: number }) {
  const [lim, setLim] = useState<Limits | null>(null);
  const [d, setD] = useState<Detail | null>(null);
  const [halts, setHalts] = useState<Halt[]>([]);
  useEffect(() => {
    api<Limits>("/limits").then(setLim).catch(() => {});
    api<Detail>(`/portfolios/${pid}`).then(setD).catch(() => {});
    api<Halt[]>("/halts").then((h) => setHalts(h.filter((x) => !x.resumed_at && (x.portfolio_id == null || x.portfolio_id === pid)))).catch(() => {});
  }, [pid]);
  if (!lim || !d) return null;
  return (
    <>
      {halts.map((h) => <div key={h.id} className="error">Kill switch active ({h.portfolio}): {h.reason} — {h.by}, {when(h.at)}</div>)}
      <div className="kpis">
        <Kpi label="Order mode" value="Paper only" sub={`${lim.order_types.join(", ")} · ${lim.products.join(", ")} · day validity`} />
        <Kpi label="Per-order cap" value={rupees(lim.per_order_cap)} sub={`Daily cap ${rupees(lim.daily_cap)} per portfolio`} />
        <Kpi label="Limit-price band" value={`±${Number(lim.limit_band_pct).toFixed(2)}%`} sub="LIMIT price vs LTP at send" />
        <Kpi label="Kill switch" value={halts.length ? "Halted" : "Trading allowed"} tone={halts.length ? "neg" : "pos"} sub="Orders & Trades page to halt" />
      </div>
      <Card title={`Portfolio limits: ${d.name}`} meta="Checked in proposal risks and pre-trade checks. Change on the portfolio's Targets tab.">
        <div className="list-rows">
          <div><span>Single-stock limit</span><b>{pct(d.settings.max_stock_pct ?? null)}</b></div>
          <div><span>Cash floor</span><b>{pct(d.settings.cash_floor_pct)}</b></div>
          <div><span>Cash target</span><b>{pct(d.settings.cash_target_pct)}</b></div>
          <div><span>Rebalance band</span><b>±{Number(d.settings.rebalance_band_pp).toFixed(2)} pp</b></div>
          <div><span>Holdings outside band now</span><b className={d.outside_band ? "flag" : ""}>{d.outside_band}</b></div>
          <div><span>Open reconciliation breaks</span><b className={d.open_breaks ? "flag" : ""}>{d.open_breaks}</b></div>
        </div>
      </Card>
    </>
  );
}

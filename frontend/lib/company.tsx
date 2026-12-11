"use client";

import { useEffect, useState, type FormEvent } from "react";
import { api } from "./api";
import { rupees } from "./format";
import { SentChip, Sources, day, signed, toneN, type Sent, type Src } from "./research";
import { KindDot } from "./research";
import { Card, DataTable, Empty, Kpi, Loading, type Col } from "./ui";

export type Company = {
  symbol: string; name: string; exchange: string; country: string; sector: string; industry: string; business_model: string;
  competitive_advantages: string; key_risks: string; shares_outstanding: number | null; benchmark: string | null;
  source: string | null; source_label: string; updated_by: string; updated_at: string | null;
  segments: Record<string, { segment: string; revenue: string; source: string }[]>;
};

// ------------------------------------------------------------------ overview
export function Overview({ c, canEdit, startEditing, onSaved }: { c: Company; canEdit: boolean; startEditing: boolean; onSaved: () => void }) {
  const [edit, setEdit] = useState(startEditing && canEdit);
  const periods = Object.keys(c.segments).sort().reverse();
  const latest = periods[0];
  const segs = latest ? c.segments[latest] : [];
  const total = segs.reduce((a, s) => a + Number(s.revenue), 0);
  return (
    <div className="grid cols-2-1">
      <Card title="Business" meta={c.source ? <>Profile: <span className={`chip ${c.source === "sample" ? "warn" : ""}`}>{c.source_label}</span>{c.updated_by && ` · updated by ${c.updated_by}`}</> : "No profile yet"}
        actions={canEdit && !edit ? <button className="secondary" onClick={() => setEdit(true)}>Edit profile</button> : undefined}>
        {edit ? <ProfileForm c={c} onDone={() => { setEdit(false); onSaved(); }} onCancel={() => setEdit(false)} /> : <dl className="facts">
          <dt>Sector</dt><dd>{c.sector || "—"}{c.industry && ` · ${c.industry}`}</dd>
          <dt>Exchange</dt><dd>{c.exchange} · {c.country === "US" ? "United States" : "India"}</dd>
          <dt>Business model</dt><dd className="wrap">{c.business_model || <span className="muted">Not described yet</span>}</dd>
          <dt>Advantages (moat)</dt><dd className="wrap">{c.competitive_advantages || "—"}</dd>
          <dt>Key risks</dt><dd className="wrap">{c.key_risks || "—"}</dd>
          <dt>Shares outstanding</dt><dd>{c.shares_outstanding ? c.shares_outstanding.toLocaleString("en-IN") : <span className="flag">Not set (needed for market cap, P/B)</span>}</dd>
          <dt>Benchmark</dt><dd>{c.benchmark || <span className="muted">None: event returns are raw, not market-adjusted</span>}</dd>
        </dl>}
      </Card>
      <Card title="Revenue mix" meta={latest ? `${latest} · ₹ crore` : "No segment data"}>
        {segs.length === 0 ? <Empty title="No segment data">Add segments by CSV upload on the Companies page.</Empty> : <>
          <div className="stackbar" style={{ display: "flex", height: 12, gap: 2, borderRadius: 3, overflow: "hidden", margin: "4px 0 12px" }}>
            {segs.map((s, i) => <div key={s.segment} title={`${s.segment}: ${(Number(s.revenue) / total * 100).toFixed(1)}%`} style={{ flex: Number(s.revenue), background: `var(--c${i + 1})` }} />)}
          </div>
          <table><tbody>{segs.map((s, i) => <tr key={s.segment}>
            <td className="l"><span className="swatch" style={{ background: `var(--c${i + 1})` }} /> {s.segment}</td>
            <td>{Number(s.revenue).toLocaleString("en-IN")}</td><td>{(Number(s.revenue) / total * 100).toFixed(1)}%</td></tr>)}</tbody></table>
          <p className="small muted">Largest segment {(Math.max(...segs.map((s) => Number(s.revenue))) / total * 100).toFixed(0)}% of revenue{segs[0].source === "sample" && " · sample data"}.</p>
        </>}
      </Card>
    </div>
  );
}

function ProfileForm({ c, onDone, onCancel }: { c: Company; onDone: () => void; onCancel: () => void }) {
  const [f, setF] = useState({
    name: c.name, exchange: c.exchange, country: c.country, sector: c.sector, industry: c.industry, business_model: c.business_model,
    competitive_advantages: c.competitive_advantages, key_risks: c.key_risks, shares_outstanding: c.shares_outstanding?.toString() ?? "", benchmark: c.benchmark ?? "",
  });
  const [err, setErr] = useState("");
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  async function save(e: FormEvent) {
    e.preventDefault(); setErr("");
    try {
      await api(`/companies/${c.symbol}`, { method: "PUT", json: { ...f, shares_outstanding: f.shares_outstanding ? Number(f.shares_outstanding) : null, benchmark: f.benchmark || null } });
      onDone();
    } catch (x) { setErr((x as Error).message); }
  }
  return (
    <form onSubmit={save}>
      <div className="row">
        <div style={{ flex: 2 }}><label>Name</label><input value={f.name} onChange={set("name")} /></div>
        <div><label>Exchange</label><select value={f.exchange} onChange={set("exchange")}>{["NSE", "BSE", "NYSE", "NASDAQ"].map((x) => <option key={x}>{x}</option>)}</select></div>
        <div><label>Country</label><select value={f.country} onChange={set("country")}><option value="IN">India</option><option value="US">United States</option></select></div>
      </div>
      <div className="row">
        <div><label>Sector</label><input value={f.sector} onChange={set("sector")} /></div>
        <div><label>Industry</label><input value={f.industry} onChange={set("industry")} /></div>
        <div><label>Shares outstanding</label><input className="num" value={f.shares_outstanding} onChange={set("shares_outstanding")} /></div>
        <div><label>Benchmark symbol</label><input value={f.benchmark} onChange={(e) => setF({ ...f, benchmark: e.target.value.toUpperCase() })} placeholder="optional" /></div>
      </div>
      <label>Business model: how it makes money</label><textarea rows={3} value={f.business_model} onChange={set("business_model")} style={{ width: "100%" }} />
      <label>Competitive advantages</label><textarea rows={2} value={f.competitive_advantages} onChange={set("competitive_advantages")} style={{ width: "100%" }} />
      <label>Key risks</label><textarea rows={2} value={f.key_risks} onChange={set("key_risks")} style={{ width: "100%" }} />
      {err && <div className="error">{err}</div>}
      <div className="row" style={{ marginTop: 8 }}><button>Save profile</button><button type="button" className="secondary" onClick={onCancel}>Cancel</button></div>
    </form>
  );
}

// ------------------------------------------------------------------ fundamentals
type Ratios = Record<string, string | null | string[]> & { basis: string; missing: string[] };
type Fin = { id: number; period_end: string; period_type: string; label: string; revenue: string | null; ebitda: string | null; net_profit: string | null; eps: string | null; equity: string | null; debt: string | null; dividend_per_share: string | null; source: string };

const num = (v: string | null | undefined, suf = "") => (v == null ? "—" : `${Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 })}${suf}`);

export function Fundamentals({ symbol }: { symbol: string }) {
  const [d, setD] = useState<{ price: string | null; ratios: Ratios; financials: Fin[]; sources: Src[] } | null>(null);
  useEffect(() => { api<typeof d>(`/companies/${symbol}/fundamentals`).then(setD); }, [symbol]);
  if (!d) return <Loading />;
  const r = d.ratios;
  const cols: Col<Fin>[] = [
    { key: "p", label: "Period", align: "l", sort: (x) => x.period_end, render: (x) => <>{x.label || x.period_end} <span className="muted small">{x.period_type === "FY" ? "year" : "quarter"}</span></> },
    { key: "rev", label: "Revenue", sort: (x) => Number(x.revenue), render: (x) => num(x.revenue) },
    { key: "eb", label: "EBITDA", sort: (x) => Number(x.ebitda), render: (x) => num(x.ebitda) },
    { key: "np", label: "Net profit", sort: (x) => Number(x.net_profit), render: (x) => num(x.net_profit) },
    { key: "eps", label: "EPS (₹)", sort: (x) => Number(x.eps), render: (x) => num(x.eps) },
    { key: "eq", label: "Equity", sort: (x) => Number(x.equity), render: (x) => num(x.equity) },
    { key: "dt", label: "Debt", sort: (x) => Number(x.debt), render: (x) => num(x.debt) },
    { key: "dps", label: "DPS (₹)", sort: (x) => Number(x.dividend_per_share), render: (x) => num(x.dividend_per_share) },
  ];
  return (
    <>
      <div className="row" style={{ gap: 6, marginBottom: 10 }}><Sources items={d.sources} what="Financials" /><span className="chip">Basis: {r.basis}</span>{d.price && <span className="chip">Price {rupees(d.price)}</span>}</div>
      <div className="kpis">
        <Kpi label="P/E" value={num(r.pe as string)} sub={`Earnings yield ${num(r.earnings_yield_pct as string, "%")}`} />
        <Kpi label="P/B" value={num(r.pb as string)} sub={`Market cap ₹${num(r.market_cap_cr as string)} cr`} />
        <Kpi label="ROE" value={num(r.roe_pct as string, "%")} sub={`Debt/equity ${num(r.debt_equity as string)}`} />
        <Kpi label="Margins" value={num(r.ebitda_margin_pct as string, "%")} sub={`EBITDA · net ${num(r.net_margin_pct as string, "%")}`} />
        <Kpi label="Revenue growth" value={num(r.revenue_growth_pct as string, "%")} sub={`Latest FY · profit ${num(r.profit_growth_pct as string, "%")}`} />
        <Kpi label="Quarter revenue YoY" value={num(r.quarter_revenue_yoy_pct as string, "%")} />
        <Kpi label="Dividend yield" value={num(r.dividend_yield_pct as string, "%")} />
        <Kpi label="Missing inputs" value={r.missing.length || "None"} sub={r.missing.join(", ") || "All ratios computed"} tone={r.missing.length ? "flag" : ""} />
      </div>
      <Card title="Reported financials" flush meta="₹ crore unless stated">
        <DataTable rows={d.financials} cols={cols} rowKey={(x) => String(x.id)} initial={{ key: "p", dir: -1 }} empty={<Empty title="No financials stored">Upload a CSV on the Companies page.</Empty>} />
      </Card>
    </>
  );
}

// ------------------------------------------------------------------ technicals
type Tech = {
  as_of: string; close: number; sma20: number | null; sma50: number | null; sma200: number | null; ema20: number | null; rsi14: number | null;
  macd: number | null; macd_signal: number | null; macd_hist: number | null; volatility_20d_pct: number | null; max_drawdown_1y_pct: number | null;
  high_52w: number; low_52w: number; from_52w_high_pct: number; returns_pct: Record<string, number | null>; avg_volume_20d: number | null; signals: string[];
};

export function Technicals({ symbol }: { symbol: string }) {
  const [d, setD] = useState<{ technicals: Tech | null; sources: Src[] } | null>(null);
  useEffect(() => { api<typeof d>(`/companies/${symbol}/technicals`).then(setD); }, [symbol]);
  if (!d) return <Loading />;
  const t = d.technicals;
  if (!t) return <Empty title="No price history stored" />;
  const f = (v: number | null) => (v == null ? "—" : v.toLocaleString("en-IN", { maximumFractionDigits: 2 }));
  const pos = ((t.close - t.low_52w) / (t.high_52w - t.low_52w || 1)) * 100;
  return (
    <>
      <div className="row" style={{ gap: 6, marginBottom: 10 }}><Sources items={d.sources} what="Prices" /><span className="chip">As of {day(t.as_of)}</span></div>
      <div className="kpis">
        {Object.entries(t.returns_pct).map(([k, v]) => <Kpi key={k} label={`Return ${k.toUpperCase()}`} value={signed(v)} tone={toneN(v)} />)}
        <Kpi label="RSI (14)" value={f(t.rsi14)} sub={t.rsi14 == null ? "" : t.rsi14 >= 70 ? "Overbought zone" : t.rsi14 <= 30 ? "Oversold zone" : "Neutral zone"} />
        <Kpi label="Volatility (20d, annualised)" value={t.volatility_20d_pct == null ? "—" : `${t.volatility_20d_pct.toFixed(1)}%`} />
        <Kpi label="Max drawdown (1Y)" value={signed(t.max_drawdown_1y_pct)} tone="neg" />
        <Kpi label="Avg volume (20d)" value={t.avg_volume_20d?.toLocaleString("en-IN") ?? "—"} />
      </div>
      <div className="grid cols-2">
        <Card title="Trend and momentum">
          <dl className="facts">
            <dt>Close</dt><dd>₹{f(t.close)}</dd>
            <dt>Moving averages</dt><dd>20-day {f(t.sma20)} · 50-day {f(t.sma50)} · 200-day {f(t.sma200)}</dd>
            <dt>MACD</dt><dd>{f(t.macd)} vs signal {f(t.macd_signal)} (histogram {f(t.macd_hist)})</dd>
            <dt>52-week range</dt><dd>
              <div className="bar" style={{ margin: "6px 0 4px", maxWidth: 280 }} title={`${pos.toFixed(0)}% of the way from low to high`}>
                <div className="tick" style={{ left: `${Math.min(100, Math.max(0, pos))}%` }} /></div>
              ₹{f(t.low_52w)} – ₹{f(t.high_52w)} · {signed(t.from_52w_high_pct)} from the high</dd>
          </dl>
        </Card>
        <Card title="Observations" meta="Descriptive only; not buy or sell signals">
          <ul className="insights">{t.signals.map((x, i) => <li key={i}>{x}</li>)}</ul>
        </Card>
      </div>
    </>
  );
}

// ------------------------------------------------------------------ events & news
type Ev = { id: number; kind: string; event_date: string; title: string; detail: string; metric: string; expected: string | null; actual: string | null; url: string; source: string };
type News = { id: number; published_at: string; headline: string; summary: string; publisher: string; url: string; source: string; sentiment: Sent };

export function EventsNews({ symbol, canEdit }: { symbol: string; canEdit: boolean }) {
  const [ev, setEv] = useState<Ev[] | null>(null);
  const [news, setNews] = useState<News[] | null>(null);
  const load = () => { api<Ev[]>(`/companies/${symbol}/events`).then(setEv); api<News[]>(`/companies/${symbol}/news`).then(setNews); };
  useEffect(load, [symbol]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!ev || !news) return <Loading />;
  const del = async (path: string) => { if (confirm("Delete this item?")) { await api(path, { method: "DELETE" }); load(); } };
  const evCols: Col<Ev>[] = [
    { key: "d", label: "Date", align: "l", sort: (x) => x.event_date, render: (x) => day(x.event_date) },
    { key: "k", label: "Type", align: "l", sort: (x) => x.kind, render: (x) => <KindDot kind={x.kind} /> },
    { key: "t", label: "Event", align: "l", render: (x) => <span className="wrap" style={{ display: "block", maxWidth: 380 }}>{x.url ? <a href={x.url} target="_blank" rel="noreferrer">{x.title}</a> : x.title}</span> },
    { key: "m", label: "Expected → actual", render: (x) => (x.expected || x.actual ? `${x.metric} ${num(x.expected)} → ${num(x.actual)}` : "—") },
    { key: "s", label: "Source", align: "l", render: (x) => <span className={`chip ${x.source === "sample" ? "warn" : ""}`}>{x.source}</span> },
    ...(canEdit ? [{ key: "x", label: "", render: (x: Ev) => <button className="link small" onClick={(e) => { e.stopPropagation(); del(`/events/${x.id}`); }}>Delete</button> }] : []),
  ];
  const nCols: Col<News>[] = [
    { key: "d", label: "Published", align: "l", sort: (x) => x.published_at, render: (x) => day(x.published_at) },
    { key: "h", label: "Headline", align: "l", render: (x) => <span className="wrap" style={{ display: "block", maxWidth: 420 }}>{x.url ? <a href={x.url} target="_blank" rel="noreferrer">{x.headline}</a> : x.headline}<span className="subline">{x.publisher}</span></span> },
    { key: "s", label: "Tone (lexicon)", align: "l", sort: (x) => x.sentiment.score, render: (x) => <SentChip s={x.sentiment} /> },
    { key: "src", label: "Source", align: "l", render: (x) => <span className={`chip ${x.source === "sample" ? "warn" : ""}`}>{x.source}</span> },
    ...(canEdit ? [{ key: "x", label: "", render: (x: News) => <button className="link small" onClick={(e) => { e.stopPropagation(); del(`/news/${x.id}`); }}>Delete</button> }] : []),
  ];
  return (
    <>
      <Card title="Corporate events" flush meta="Results, dividends, guidance, ratings. Expected vs actual feeds the surprise analysis.">
        <DataTable rows={ev} cols={evCols} rowKey={(x) => String(x.id)} initial={{ key: "d", dir: -1 }} empty={<Empty title="No events" />} />
        {canEdit && <AddEvent symbol={symbol} onSaved={load} />}
      </Card>
      <Card title="News" flush meta="Not fetched from the web: entered, uploaded, or from EcoData when connected">
        <DataTable rows={news} cols={nCols} rowKey={(x) => String(x.id)} initial={{ key: "d", dir: -1 }} empty={<Empty title="No news" />} />
        {canEdit && <AddNews symbol={symbol} onSaved={load} />}
      </Card>
    </>
  );
}

function AddEvent({ symbol, onSaved }: { symbol: string; onSaved: () => void }) {
  const blank = { kind: "results", event_date: "", title: "", metric: "", expected: "", actual: "", url: "" };
  const [f, setF] = useState(blank);
  const [err, setErr] = useState("");
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  async function save(e: FormEvent) {
    e.preventDefault(); setErr("");
    try { await api(`/companies/${symbol}/events`, { method: "POST", json: { ...f, expected: f.expected || null, actual: f.actual || null } }); setF(blank); onSaved(); }
    catch (x) { setErr((x as Error).message); }
  }
  return (
    <form className="row" onSubmit={save} style={{ padding: 12 }}>
      <div><label>Type</label><select value={f.kind} onChange={set("kind")}>{["results", "dividend", "guidance", "rating", "agm", "other"].map((k) => <option key={k}>{k}</option>)}</select></div>
      <div><label>Date</label><input type="date" value={f.event_date} onChange={set("event_date")} required /></div>
      <div style={{ flex: 2, minWidth: 220 }}><label>Title</label><input value={f.title} onChange={set("title")} required /></div>
      <div><label>Metric</label><input value={f.metric} onChange={set("metric")} placeholder="eps" style={{ width: 80 }} /></div>
      <div><label>Expected</label><input className="num" value={f.expected} onChange={set("expected")} style={{ width: 90 }} /></div>
      <div><label>Actual</label><input className="num" value={f.actual} onChange={set("actual")} style={{ width: 90 }} /></div>
      <div><button>Add event</button></div>
      {err && <div className="error" style={{ flexBasis: "100%" }}>{err}</div>}
    </form>
  );
}

function AddNews({ symbol, onSaved }: { symbol: string; onSaved: () => void }) {
  const blank = { published_at: "", headline: "", publisher: "", url: "" };
  const [f, setF] = useState(blank);
  const [err, setErr] = useState("");
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  async function save(e: FormEvent) {
    e.preventDefault(); setErr("");
    try { await api(`/companies/${symbol}/news`, { method: "POST", json: f }); setF(blank); onSaved(); }
    catch (x) { setErr((x as Error).message); }
  }
  return (
    <form className="row" onSubmit={save} style={{ padding: 12 }}>
      <div><label>Published</label><input type="datetime-local" value={f.published_at} onChange={set("published_at")} required /></div>
      <div style={{ flex: 2, minWidth: 260 }}><label>Headline</label><input value={f.headline} onChange={set("headline")} required /></div>
      <div><label>Publisher</label><input value={f.publisher} onChange={set("publisher")} /></div>
      <div><label>Link</label><input value={f.url} onChange={set("url")} placeholder="https://" /></div>
      <div><button>Add news</button></div>
      {err && <div className="error" style={{ flexBasis: "100%" }}>{err}</div>}
    </form>
  );
}

"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { DataSourcesPanel } from "@/lib/readiness";
import { useMe } from "@/lib/session";
import { Card, DataTable, Empty, Loading, PageHeader, type Col } from "@/lib/ui";

type Co = {
  symbol: string; name: string; sector: string; industry: string; source: string | null; source_label: string; held_in: string[];
  counts: { financials: number; events: number; news: number; transcripts: number };
};

const TEMPLATES: Record<string, string> = {
  financials: "symbol,period_end,period_type,label,revenue,ebitda,net_profit,eps,equity,debt,dividend_per_share\nABC,2026-03-31,FY,FY26,1200,240,130,26,900,150,8",
  events: "symbol,kind,event_date,title,metric,expected,actual\nABC,results,2026-05-12,Q4 results,eps,6.1,6.8",
  news: "symbol,published_at,headline,publisher,url\nABC,2026-05-13T09:30:00,Headline text,Publisher,https://...",
  segments: "symbol,period,segment,revenue\nABC,FY26,Segment name,500",
};

export default function ResearchPage() {
  const me = useMe();
  const router = useRouter();
  const [cos, setCos] = useState<Co[] | null>(null);
  const [q, setQ] = useState("");
  const [err, setErr] = useState("");
  const load = () => api<Co[]>("/companies").then(setCos).catch((e) => setErr(e.message));
  useEffect(() => { load(); }, []);
  if (err) return <div className="error">{err}</div>;
  if (!cos || !me) return <Loading />;
  const rows = cos.filter((c) => `${c.symbol} ${c.name} ${c.sector}`.toLowerCase().includes(q.toLowerCase()));
  const cols: Col<Co>[] = [
    { key: "s", label: "Symbol", align: "l", sort: (r) => r.symbol, render: (r) => <Link href={`/research/${r.symbol}`} className="sym">{r.symbol}</Link> },
    { key: "n", label: "Company", align: "l", sort: (r) => r.name, render: (r) => r.name || <span className="muted">No profile yet</span> },
    { key: "sec", label: "Sector", align: "l", sort: (r) => r.sector, render: (r) => r.sector || "—" },
    { key: "h", label: "Held in", align: "l", sort: (r) => r.held_in.length, render: (r) => r.held_in.join(", ") || "—" },
    { key: "f", label: "Financials", sort: (r) => r.counts.financials, render: (r) => r.counts.financials },
    { key: "e", label: "Events", sort: (r) => r.counts.events, render: (r) => r.counts.events },
    { key: "nw", label: "News", sort: (r) => r.counts.news, render: (r) => r.counts.news },
    { key: "t", label: "Calls", sort: (r) => r.counts.transcripts, render: (r) => r.counts.transcripts },
    { key: "src", label: "Profile source", align: "l", sort: (r) => r.source, render: (r) => r.source ? <span className={`chip ${r.source === "sample" ? "warn" : ""}`}>{r.source_label}</span> : "—" },
  ];
  return (
    <>
      <PageHeader title="Companies" sub="Research on every stock you hold or follow: business model, financials, events, news and management calls."
        actions={<><Link href="/compare" className="btn secondary">Compare companies</Link></>} />
      <div className="info">Data comes only from what is entered, uploaded or (when connected) EcoData. Rows marked <b>Sample</b> are fictional demo data.</div>
      <Card title="Coverage" flush actions={<input className="search" placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search companies" />}>
        <DataTable rows={rows} cols={cols} rowKey={(r) => r.symbol} initial={{ key: "s", dir: 1 }} onRow={(r) => router.push(`/research/${r.symbol}`)} empty={<Empty title="No companies" />} />
      </Card>
      <div className="grid cols-2">
        <AddCompany />
        <Upload onDone={load} />
      </div>
      <DataSourcesPanel canImport />
    </>
  );
}

function AddCompany() {
  const router = useRouter();
  const [s, setS] = useState("");
  return (
    <Card title="Follow a new company" meta="Creates an empty profile you can fill in">
      <form className="row" onSubmit={(e) => { e.preventDefault(); if (s.trim()) router.push(`/research/${s.trim().toUpperCase()}?tab=overview&edit=1`); }}>
        <div><label>NSE / BSE symbol</label><input value={s} onChange={(e) => setS(e.target.value.toUpperCase())} pattern="[A-Za-z0-9&\-]{1,40}" placeholder="e.g. IIFL" /></div>
        <div><button disabled={!s.trim()}>Open</button></div>
      </form>
    </Card>
  );
}

type UpRes = { kind: string; rows: number; errors: { line: number; error: string }[]; saved: boolean; symbols: string[] };

function Upload({ onDone }: { onDone: () => void }) {
  const [kind, setKind] = useState("events");
  const [csv, setCsv] = useState("");
  const [res, setRes] = useState<UpRes | null>(null);
  const [err, setErr] = useState("");
  async function go(dry: boolean) {
    setErr("");
    try { const r = await api<UpRes>("/research/upload", { method: "POST", json: { kind, csv, dry_run: dry } }); setRes(r); if (r.saved) { setCsv(""); onDone(); } }
    catch (e) { setErr((e as Error).message); }
  }
  return (
    <Card title="Upload research data (CSV)" meta="Validated first; nothing is saved unless every row is valid. Recorded as source “Uploaded file”.">
      <div className="row">
        <div><label>Kind</label><select value={kind} onChange={(e) => { setKind(e.target.value); setRes(null); }}>
          <option value="events">Events (results, dividends…)</option><option value="news">News</option><option value="financials">Financials (₹ crore)</option><option value="segments">Revenue segments (₹ crore)</option></select></div>
        <div style={{ alignSelf: "flex-end" }}><input type="file" accept=".csv,text/csv" aria-label="CSV file" onChange={async (e) => { const f = e.target.files?.[0]; if (f) { setCsv(await f.text()); setRes(null); } }} /></div>
      </div>
      <textarea rows={4} value={csv} onChange={(e) => { setCsv(e.target.value); setRes(null); }} placeholder={TEMPLATES[kind]} aria-label="CSV text" style={{ width: "100%", marginTop: 8, fontFamily: "ui-monospace, monospace" }} />
      <div className="row" style={{ marginTop: 8 }}>
        <button className="secondary" disabled={!csv.trim()} onClick={() => go(true)}>Check</button>
        <button disabled={!res || res.saved || res.errors.length > 0 || !res.rows} onClick={() => go(false)}>Save {res && !res.saved && !res.errors.length ? `${res.rows} rows` : ""}</button>
      </div>
      {err && <div className="error">{err}</div>}
      {res?.saved && <div className="ok">Saved {res.rows} {res.kind} rows for {res.symbols.join(", ")}.</div>}
      {res && !res.saved && res.errors.length === 0 && <div className="ok">{res.rows} valid rows for {res.symbols.join(", ")}. Press Save to store them.</div>}
      {res && res.errors.length > 0 && <div className="error">{res.errors.length} problem(s):<ul style={{ margin: "4px 0 0 18px" }}>{res.errors.slice(0, 15).map((x) => <li key={x.line}>Line {x.line}: {x.error}</li>)}</ul></div>}
    </Card>
  );
}

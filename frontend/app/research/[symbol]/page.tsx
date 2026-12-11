"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { CallsTab } from "@/lib/calls";
import { EventsNews, Fundamentals, Overview, Technicals, type Company } from "@/lib/company";
import { BehaviourPanel } from "@/lib/research";
import { useMe } from "@/lib/session";
import { Card, Loading, PageHeader, PageTabs } from "@/lib/ui";

type Tab = "overview" | "behaviour" | "fundamentals" | "technicals" | "events" | "calls" | "report";
const TABS: { id: Tab; label: string }[] = [
  { id: "overview", label: "Overview" }, { id: "behaviour", label: "Investor behaviour" }, { id: "fundamentals", label: "Fundamentals" },
  { id: "technicals", label: "Technicals" }, { id: "events", label: "Events & news" }, { id: "calls", label: "Calls & commitments" }, { id: "report", label: "Report" },
];

export default function CompanyPage() {
  return <Suspense fallback={<Loading />}><CompanyView /></Suspense>;
}

function CompanyView() {
  const { symbol } = useParams<{ symbol: string }>();
  const sym = decodeURIComponent(symbol).toUpperCase();
  const params = useSearchParams();
  const router = useRouter();
  const me = useMe();
  const [c, setC] = useState<Company | null>(null);
  const [err, setErr] = useState("");
  const tab = (params.get("tab") as Tab) || "overview";
  const load = useCallback(() => { api<Company>(`/companies/${sym}`).then(setC).catch((e) => setErr(e.message)); }, [sym]);
  useEffect(load, [load]);
  if (err) return <div className="error">{err}</div>;
  if (!c || !me) return <Loading />;
  const canEdit = me.role !== "client";
  return (
    <>
      <PageHeader crumbs={<Link href="/research">Companies</Link>} title={<>{c.name || sym} <span className="muted" style={{ fontWeight: 400 }}>{sym}</span></>}
        sub={<>{c.sector || "Sector not set"}{c.industry && ` · ${c.industry}`} · {c.exchange}{c.source === "sample" && <> · <span className="chip warn">Sample company (fictional)</span></>}</>}
        actions={<><Link className="btn secondary" href={`/behaviour?symbol=${sym}`}>Portfolio behaviour</Link><Link className="btn secondary" href={`/compare?symbols=${sym}`}>Compare</Link></>} />
      <PageTabs tabs={TABS} value={tab} onChange={(t) => router.replace(`/research/${sym}?tab=${t}`)} />
      {tab === "overview" && <Overview c={c} canEdit={canEdit} startEditing={params.get("edit") === "1" || !c.source} onSaved={load} />}
      {tab === "behaviour" && <BehaviourPanel symbol={sym} />}
      {tab === "fundamentals" && <Fundamentals symbol={sym} />}
      {tab === "technicals" && <Technicals symbol={sym} />}
      {tab === "events" && <EventsNews symbol={sym} canEdit={canEdit} />}
      {tab === "calls" && <CallsTab symbol={sym} canEdit={canEdit} />}
      {tab === "report" && <Report symbol={sym} />}
    </>
  );
}

function Report({ symbol }: { symbol: string }) {
  const [md, setMd] = useState<string | null>(null);
  useEffect(() => { fetch(`/api/companies/${symbol}/report.md`, { credentials: "include" }).then((r) => r.text()).then(setMd); }, [symbol]);
  return (
    <Card title="Research note" meta="Assembled from stored data only; sections without data say so"
      actions={<a className="btn secondary" href={`/api/companies/${symbol}/report.md`} download={`${symbol}-research.md`}>Download (.md)</a>}>
      {md == null ? <Loading /> : <pre className="mdreport">{md}</pre>}
    </Card>
  );
}

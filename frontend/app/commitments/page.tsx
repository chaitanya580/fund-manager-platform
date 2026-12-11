"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { CommitmentsTable, FlagList, type CommitmentList } from "@/lib/calls";
import { useMe } from "@/lib/session";
import { Card, DataTable, Kpi, Loading, PageHeader, type Col } from "@/lib/ui";
import Link from "next/link";

type Row = { symbol: string; credibility: number | null; judged: number; open: number; candidate: number; missed: number; flags: number };

export default function CommitmentsPage() {
  const me = useMe();
  const [d, setD] = useState<CommitmentList | null>(null);
  const load = () => api<CommitmentList>("/commitments").then(setD);
  useEffect(() => { load(); }, []);
  if (!d || !me) return <Loading />;
  const rows: Row[] = Object.entries(d.scorecards).map(([symbol, c]) => ({ symbol, credibility: c.credibility_pct, judged: c.judged, open: c.counts.open ?? 0, candidate: c.counts.candidate ?? 0, missed: c.counts.missed ?? 0, flags: c.flags.length }));
  const flags = Object.values(d.scorecards).flatMap((c) => c.flags);
  const cols: Col<Row>[] = [
    { key: "s", label: "Company", align: "l", sort: (r) => r.symbol, render: (r) => <Link className="sym" href={`/research/${r.symbol}?tab=calls`}>{r.symbol}</Link> },
    { key: "c", label: "Credibility", sort: (r) => r.credibility, render: (r) => (r.credibility == null ? "—" : `${r.credibility.toFixed(0)}%`) },
    { key: "j", label: "Judged", sort: (r) => r.judged, render: (r) => r.judged },
    { key: "o", label: "Open", sort: (r) => r.open, render: (r) => r.open },
    { key: "r", label: "To review", sort: (r) => r.candidate, render: (r) => r.candidate },
    { key: "m", label: "Missed", sort: (r) => r.missed, td: (r) => (r.missed ? "flag" : ""), render: (r) => r.missed },
    { key: "f", label: "Flags", sort: (r) => r.flags, td: (r) => (r.flags ? "flag" : ""), render: (r) => r.flags },
  ];
  return (
    <>
      <PageHeader title="Management commitments" sub="Promises made on conference calls, tracked until delivered or missed. Every extracted promise is reviewed by an analyst." />
      <div className="kpis">
        <Kpi label="To review" value={d.items.filter((x) => x.status === "candidate").length} sub="Extracted from calls" />
        <Kpi label="Open" value={d.items.filter((x) => x.status === "open").length} />
        <Kpi label="Overdue" value={d.items.filter((x) => x.overdue).length} tone={d.items.some((x) => x.overdue) ? "flag" : ""} />
        <Kpi label="Inconsistencies" value={flags.filter((f) => f.kind !== "overdue").length} sub="Revised targets or moved deadlines" />
      </div>
      <div className="grid cols-2-1">
        <Card title="By company" flush><DataTable rows={rows} cols={cols} rowKey={(r) => r.symbol} initial={{ key: "f", dir: -1 }} /></Card>
        <Card title="Flags"><FlagList flags={flags} items={d.items} /></Card>
      </div>
      <Card title="All commitments" flush meta="Expand a row to review it">
        <CommitmentsTable items={d.items} canEdit={me.role !== "client"} showSymbol onChange={load} />
      </Card>
      <p className="small muted">{d.method}</p>
    </>
  );
}

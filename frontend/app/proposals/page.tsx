"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, type PropSummary } from "@/lib/api";
import { rupees, tone, when } from "@/lib/format";
import { useMe } from "@/lib/session";
import { Badge, Card, DataTable, Empty, Loading, PageHeader, PageTabs, proposalStatus } from "@/lib/ui";

export type { PropSummary } from "@/lib/api";

type F = "attention" | "draft" | "submitted" | "approved" | "executed" | "partially_filled" | "rejected" | "cancelled" | "all";
const FILTERS: { id: F; label: string; match: (s: string) => boolean }[] = [
  { id: "attention", label: "Needs action", match: (s) => ["draft", "submitted", "reviewed", "approved"].includes(s) },
  { id: "draft", label: "Draft", match: (s) => s === "draft" },
  { id: "submitted", label: "Submitted", match: (s) => s === "submitted" || s === "reviewed" },
  { id: "approved", label: "Approved", match: (s) => s === "approved" },
  { id: "executed", label: "Executed", match: (s) => s === "executed" || s === "working" },
  { id: "partially_filled", label: "Partially filled", match: (s) => s === "partially_filled" },
  { id: "rejected", label: "Rejected", match: (s) => s === "rejected" },
  { id: "cancelled", label: "Cancelled / expired", match: (s) => s === "cancelled" || s === "expired" },
  { id: "all", label: "All", match: () => true },
];

export default function ProposalsPage() {
  const me = useMe();
  const [rows, setRows] = useState<PropSummary[] | null>(null);
  const [f, setF] = useState<F>("attention");
  const [q, setQ] = useState("");
  const [error, setError] = useState("");
  useEffect(() => { api<PropSummary[]>("/proposals?status=all").then(setRows).catch((e) => setError(e.message)); }, []);

  const flt = FILTERS.find((x) => x.id === f)!;
  const shown = (rows ?? []).filter((p) => flt.match(proposalStatus(p)) &&
    (q === "" || `${p.portfolio} ${p.kind_label} ${p.created_by} #${p.id}`.toLowerCase().includes(q.toLowerCase())));
  const waiting = (rows ?? []).filter((p) => (p.status === "submitted" || p.status === "reviewed") && p.created_by !== me?.email).length;

  return (
    <>
      <PageHeader title="Proposals & Approvals"
        sub="A proposal is a set of trades for approval, never an order. A fund manager other than its maker must approve it; it is then sent as PAPER orders."
        actions={waiting > 0 ? <span className="badge info">{waiting} awaiting your decision</span> : undefined} />
      <div className="steps" aria-label="Workflow">
        <span>Draft</span><span>Submitted</span><span>Reviewed (if required)</span><span>Approved (maker ≠ checker)</span><span>Sent as paper orders</span><span>Executed / partially filled</span>
      </div>
      <div style={{ height: 16 }} />
      {error && <div className="error">{error}</div>}
      <PageTabs value={f} onChange={setF} tabs={FILTERS.map((x) => ({ id: x.id, label: x.label, count: rows ? rows.filter((p) => x.match(proposalStatus(p))).length : undefined }))} />
      <Card flush actions={<input className="search" placeholder="Search portfolio, type, maker" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search proposals" />} title={`${shown.length} proposal${shown.length === 1 ? "" : "s"}`}>
        {!rows ? <Loading /> : (
          <DataTable rows={shown} rowKey={(p) => p.id} initial={{ key: "id", dir: -1 }}
            empty={<Empty title="No proposals here">Create one from a portfolio&apos;s Simulate tab, or let a rule raise one.</Empty>}
            cols={[
              { key: "id", label: "#", align: "l", sort: (p) => p.id, render: (p) => <Link href={`/proposals/${p.id}`}>#{p.id}</Link> },
              { key: "kind", label: "Type", align: "l", sort: (p) => p.kind_label, render: (p) => <><Link href={`/proposals/${p.id}`} className="sym">{p.kind_label}</Link>{p.rationale && <span className="subline" style={{ maxWidth: 280, overflow: "hidden", textOverflow: "ellipsis" }}>{p.rationale}</span>}</> },
              { key: "pf", label: "Portfolio", align: "l", sort: (p) => p.portfolio, render: (p) => p.portfolio },
              { key: "st", label: "Status", align: "l", sort: (p) => proposalStatus(p), render: (p) => <>{<Badge status={proposalStatus(p)} />}{p.ready_to_send && <> <span className="chip good">ready to send</span></>}</> },
              { key: "lines", label: "Lines", sort: (p) => p.lines, render: (p) => p.lines },
              { key: "val", label: "Value", sort: (p) => Number(p.value), render: (p) => rupees(p.value) },
              { key: "re", label: "Realised (avg)", sort: (p) => Number(p.expected_realised), td: (p) => tone(p.expected_realised), render: (p) => rupees(p.expected_realised) },
              { key: "mk", label: "Maker", align: "l", sort: (p) => p.created_by, render: (p) => <span className="small">{p.created_by}</span> },
              { key: "at", label: "Created", align: "l", sort: (p) => p.created_at, render: (p) => <span className="small">{when(p.created_at)}</span> },
              { key: "exp", label: "Expires", align: "l", sort: (p) => p.expires_at, render: (p) => <span className="small muted">{p.expires_at ? when(p.expires_at) : "—"}</span> },
            ]} />)}
      </Card>
    </>
  );
}

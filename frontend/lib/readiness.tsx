"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { when } from "@/lib/format";
import { Badge, Card, DataTable, Kpi, Loading } from "@/lib/ui";

type Item = { area: string; label: string; status: "ok" | "warn" | "blocked" | "pending"; detail: string; action: string };
type Readiness = { items: Item[]; counts: Record<string, number>; ready: boolean; checked_at: string };
type Source = { id: string; label: string; status: string; detail: string; rows: Record<string, number>; endpoints?: string[]; kinds?: string[]; last_import_at?: string | null; last_success_at?: string | null };

const RS: Record<string, [string, string]> = {
  ok: ["ok", "Ready"], warn: ["open", "Fix before launch"], blocked: ["failed", "Blocked"], pending: ["PREPARED", "Needs sign-off"],
};
const SRC: Record<string, [string, string]> = {
  connected: ["ok", "Connected"], configured_untested: ["open", "Configured, untested"], not_configured: ["failed", "Not connected"],
  error: ["error", "Error"], in_use: ["ok", "In use"], unused: ["CANCELLED", "Not used"],
};

export function ReadinessPanel() {
  const [r, setR] = useState<Readiness | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api<Readiness>("/admin/readiness").then(setR).catch((e) => setErr(e.message)); }, []);
  if (err) return <div className="error">{err}</div>;
  if (!r) return <Loading what="Checking readiness" />;
  const order = { blocked: 0, pending: 1, warn: 2, ok: 3 };
  return (<>
    <div className="kpis">
      <Kpi label="Overall" value={r.ready ? "Ready" : "Not ready"} tone={r.ready ? "pos" : "neg"} sub={`${r.counts.ok} of ${r.items.length} items ready · checked ${when(r.checked_at)}`} />
      <Kpi label="Blocked" value={r.counts.blocked} tone={r.counts.blocked ? "neg" : ""} sub="Must be resolved" />
      <Kpi label="Needs sign-off" value={r.counts.pending} sub="Human decisions" />
      <Kpi label="Fix before launch" value={r.counts.warn} sub="Not dangerous now" />
    </div>
    <Card title="Launch checklist" meta="Computed from the running configuration and data; nothing here is self-declared" flush>
      <DataTable rows={[...r.items].sort((a, b) => order[a.status] - order[b.status])} rowKey={(i) => i.label} cols={[
        { key: "s", label: "Status", align: "l", render: (i) => <Badge status={RS[i.status][0]} label={RS[i.status][1]} /> },
        { key: "a", label: "Area", align: "l", render: (i) => i.area },
        { key: "l", label: "Item", align: "l", td: () => "wrap", render: (i) => <b>{i.label}</b> },
        { key: "d", label: "Now", align: "l", td: () => "wrap small", render: (i) => i.detail },
        { key: "x", label: "To do", align: "l", td: () => "wrap small", render: (i) => i.status === "ok" ? "—" : i.action },
      ]} />
    </Card>
  </>);
}

export function DataSourcesPanel({ canImport }: { canImport: boolean }) {
  const [d, setD] = useState<{ sources: Source[]; note: string } | null>(null);
  const [syms, setSyms] = useState("");
  const [kinds, setKinds] = useState<string[]>(["financials"]);
  const [res, setRes] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => { api<{ sources: Source[]; note: string }>("/data-sources").then(setD).catch((e) => setRes(e.message)); }, []);
  useEffect(load, [load]);
  if (!d) return <Loading what="Loading data sources" />;
  const eco = d.sources[0];
  async function run(dry: boolean) {
    setRes(""); setBusy(true);
    try {
      const r = await api<{ valid: number; saved: number; duplicates: number; errors: { symbol: string; kind: string; error: string }[] }>(
        "/data-sources/ecodata/import", { method: "POST", json: { symbols: syms.split(/[\s,]+/).filter(Boolean).map((x) => x.toUpperCase()), kinds, dry_run: dry } });
      setRes(r.errors.length ? `${r.errors.length} invalid record(s), nothing saved. First: ${r.errors[0].symbol} ${r.errors[0].kind}: ${r.errors[0].error}`
        : dry ? `${r.valid} valid record(s). Nothing saved yet.` : `Saved ${r.saved}; ${r.duplicates} already present.`);
      load();
    } catch (e) { setRes((e as Error).message); } finally { setBusy(false); }
  }
  const fmtRows = (r: Record<string, number>) => Object.entries(r).map(([k, v]) => `${v} ${k}`).join(" · ") || "—";
  return (<>
    <Card title="EcoData" meta={<Badge status={SRC[eco.status]?.[0] ?? "open"} label={SRC[eco.status]?.[1] ?? eco.status} />}>
      <p className="small" style={{ marginTop: 0 }}>{eco.detail}</p>
      <dl className="facts">
        <dt>Endpoints configured</dt><dd>{eco.endpoints?.length ? eco.endpoints.join(", ") : "None"}</dd>
        <dt>Rows from EcoData</dt><dd>{fmtRows(eco.rows)}</dd>
        <dt>Last import</dt><dd>{eco.last_import_at ? when(eco.last_import_at) : "Never"}{eco.last_success_at && ` · last success ${when(eco.last_success_at)}`}</dd>
      </dl>
      {canImport && eco.status !== "not_configured" && <div style={{ marginTop: 12 }}>
        <label htmlFor="eco-syms">Symbols (comma-separated, up to 50)</label>
        <input id="eco-syms" value={syms} onChange={(e) => setSyms(e.target.value)} placeholder="e.g. HDFCBANK, INFY" />
        <div className="row" style={{ marginTop: 8, flexWrap: "wrap" }}>
          {(eco.kinds ?? []).map((k) => <label key={k} className="small" style={{ display: "inline-flex", gap: 4, alignItems: "center", margin: 0 }}>
            <input type="checkbox" checked={kinds.includes(k)} disabled={!eco.endpoints?.includes(k)}
              onChange={(e) => setKinds(e.target.checked ? [...kinds, k] : kinds.filter((x) => x !== k))} />{k}</label>)}
        </div>
        <div className="row" style={{ marginTop: 8 }}>
          <button className="secondary" disabled={busy || !syms.trim() || !kinds.length} onClick={() => run(true)}>Check (dry run)</button>
          <button disabled={busy || !syms.trim() || !kinds.length} onClick={() => run(false)}>Import</button>
        </div>
      </div>}
      {eco.status === "not_configured" && <div className="info small">To connect, EcoData must supply its API documentation, a key and licence terms. Then set FMP_ECODATA_URL,
        FMP_ECODATA_KEY and FMP_ECODATA_ENDPOINTS on the server (see docs/ecodata-integration.md).</div>}
      {res && <div className="info small">{res}</div>}
    </Card>
    <Card title="Where the data comes from" meta={d.note} flush>
      <DataTable rows={d.sources.slice(1)} rowKey={(x) => x.id} cols={[
        { key: "l", label: "Source", align: "l", render: (x) => <b>{x.label}</b> },
        { key: "s", label: "Status", align: "l", render: (x) => <Badge status={SRC[x.status]?.[0] ?? "open"} label={SRC[x.status]?.[1] ?? x.status} /> },
        { key: "r", label: "Rows", align: "l", td: () => "wrap small", render: (x) => fmtRows(x.rows) },
      ]} />
    </Card>
  </>);
}

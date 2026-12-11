"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { api } from "./api";
import { day } from "./research";
import { Card, DataTable, Empty, Kpi, Loading, Seg, type Col } from "./ui";

export type Commitment = {
  id: number; symbol: string; transcript_id: number | null; period: string; statement: string; metric: string; baseline: string | null;
  target: string | null; unit: string; made_on: string; due_by: string | null; status: string; actual: string | null; evidence: string;
  confidence: string; extracted_by: string; reviewed_by: string | null; reviewed_at: string | null; overdue: boolean; suggested_verdict: string | null;
};
export type Flag = { kind: string; commitment_id: number; message: string; related_id: number | null };
export type Card_ = { counts: Record<string, number>; judged: number; credibility_pct: number | null; flags: Flag[] };
export type CommitmentList = { items: Commitment[]; scorecards: Record<string, Card_>; method: string };

const STATUS_LABEL: Record<string, string> = { candidate: "To review", open: "Open", achieved: "Achieved", partly: "Partly met", missed: "Missed", withdrawn: "Withdrawn" };
const STATUS_CLS: Record<string, string> = { candidate: "info", open: "", achieved: "good", partly: "warn", missed: "bad", withdrawn: "" };
const FLAG_LABEL: Record<string, string> = { overdue: "Overdue", revised: "Target revised", deadline_moved: "Deadline moved" };

const tgt = (c: { target: string | null; unit: string }) => (c.target == null ? "—" : `${Number(c.target).toLocaleString("en-IN")}${c.unit === "%" || c.unit === "x" ? c.unit : ` ${c.unit}`}`);

export function StatusChip({ s, overdue }: { s: string; overdue?: boolean }) {
  return <><span className={`chip ${STATUS_CLS[s] ?? ""}`}>{STATUS_LABEL[s] ?? s}</span>{overdue && <> <span className="chip bad">Overdue</span></>}</>;
}

export function Scorecard({ card }: { card: Card_ | undefined }) {
  if (!card) return null;
  const c = card.counts;
  return (
    <div className="kpis">
      <Kpi label="Credibility" value={card.credibility_pct == null ? "—" : `${card.credibility_pct.toFixed(0)}%`} sub={`(achieved + ½ partly) / ${card.judged} judged`} tone={card.credibility_pct != null && card.credibility_pct < 60 ? "flag" : ""} />
      <Kpi label="Open promises" value={c.open ?? 0} sub={`${c.candidate ?? 0} extracted, awaiting review`} />
      <Kpi label="Kept" value={`${c.achieved ?? 0} achieved`} sub={`${c.partly ?? 0} partly`} />
      <Kpi label="Missed" value={c.missed ?? 0} sub={`${card.flags.length} flag(s) to look at`} tone={(c.missed ?? 0) > 0 ? "flag" : ""} />
    </div>
  );
}

export function FlagList({ flags, items }: { flags: Flag[]; items: Commitment[] }) {
  if (flags.length === 0) return <p className="muted">No inconsistencies or overdue promises.</p>;
  const sym = (id: number) => items.find((x) => x.id === id)?.symbol;
  return <ul className="flag-list">{flags.map((f, i) => <li key={i}><span className={`chip ${f.kind === "overdue" ? "bad" : "warn"}`}>{FLAG_LABEL[f.kind] ?? f.kind}</span> {sym(f.commitment_id) && <b>{sym(f.commitment_id)}: </b>}{f.message}</li>)}</ul>;
}

export function CommitmentsTable({ items, canEdit, showSymbol, onChange }: { items: Commitment[]; canEdit: boolean; showSymbol?: boolean; onChange: () => void }) {
  const [filter, setFilter] = useState("live");
  const rows = items.filter((c) => filter === "all" || (filter === "live" ? ["candidate", "open"].includes(c.status) : filter === "judged" ? ["achieved", "partly", "missed"].includes(c.status) : c.status === filter));
  const cols: Col<Commitment>[] = [
    ...(showSymbol ? [{ key: "sym", label: "Company", align: "l" as const, sort: (c: Commitment) => c.symbol, render: (c: Commitment) => <Link href={`/research/${c.symbol}?tab=calls`} className="sym" onClick={(e) => e.stopPropagation()}>{c.symbol}</Link> }] : []),
    { key: "p", label: "Said on", align: "l", sort: (c) => c.made_on, render: (c) => <>{c.period || "—"}<span className="subline">{day(c.made_on)}</span></> },
    { key: "s", label: "Statement", align: "l", render: (c) => <span className="wrap" style={{ display: "block", minWidth: 260, maxWidth: 440 }}>“{c.statement}”</span> },
    { key: "m", label: "Metric", align: "l", sort: (c) => c.metric, render: (c) => c.metric || "—" },
    { key: "t", label: "Target", sort: (c) => (c.target == null ? null : Number(c.target)), render: (c) => tgt(c) },
    { key: "d", label: "Due", sort: (c) => c.due_by, td: (c) => (c.overdue ? "flag" : ""), render: (c) => day(c.due_by) },
    { key: "a", label: "Actual", render: (c) => (c.actual == null ? "—" : tgt({ target: c.actual, unit: c.unit })) },
    { key: "st", label: "Status", align: "l", sort: (c) => c.status, render: (c) => <StatusChip s={c.status} overdue={c.overdue} /> },
  ];
  return (
    <>
      <div style={{ padding: "0 12px 10px" }}><Seg label="Show" value={filter} onChange={setFilter} options={[{ id: "live", label: "Open & to review" }, { id: "candidate", label: "To review" }, { id: "judged", label: "Judged" }, { id: "all", label: "All" }]} /></div>
      <DataTable rows={rows} cols={cols} rowKey={(c) => String(c.id)} initial={{ key: "d", dir: 1 }}
        expand={(c) => <Review c={c} canEdit={canEdit} onSaved={onChange} />}
        empty={<Empty title="Nothing here" />} />
    </>
  );
}

function Review({ c, canEdit, onSaved }: { c: Commitment; canEdit: boolean; onSaved: () => void }) {
  const [f, setF] = useState({ status: c.status, metric: c.metric, target: c.target ?? "", unit: c.unit, due_by: c.due_by ?? "", actual: c.actual ?? "", evidence: c.evidence });
  const [err, setErr] = useState("");
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  async function save(e: FormEvent) {
    e.preventDefault(); setErr("");
    try {
      await api(`/commitments/${c.id}`, { method: "PATCH", json: { ...f, target: f.target || null, actual: f.actual || null, due_by: f.due_by || null } });
      onSaved();
    } catch (x) { setErr((x as Error).message); }
  }
  return (
    <div onClick={(e) => e.stopPropagation()}>
      <p className="small muted" style={{ marginTop: 0 }}>
        Extracted by {c.extracted_by === "rules" ? "rules (check the numbers against the transcript)" : c.extracted_by} · confidence {c.confidence || "—"}
        {c.reviewed_by && ` · last reviewed by ${c.reviewed_by} on ${day(c.reviewed_at)}`}
        {c.suggested_verdict && <> · numbers suggest <b>{STATUS_LABEL[c.suggested_verdict]}</b></>}
        {c.evidence && <> · evidence: {c.evidence}</>}
      </p>
      {canEdit ? <form className="row" onSubmit={save}>
        <div><label>Status</label><select value={f.status} onChange={set("status")}>{Object.entries(STATUS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
        <div><label>Metric</label><input value={f.metric} onChange={set("metric")} style={{ width: 120 }} /></div>
        <div><label>Target</label><input className="num" value={f.target} onChange={set("target")} style={{ width: 90 }} /></div>
        <div><label>Unit</label><input value={f.unit} onChange={set("unit")} style={{ width: 70 }} /></div>
        <div><label>Due by</label><input type="date" value={f.due_by} onChange={set("due_by")} /></div>
        <div><label>Actual</label><input className="num" value={f.actual} onChange={set("actual")} style={{ width: 90 }} /></div>
        <div style={{ flex: 1, minWidth: 220 }}><label>Evidence (required for a verdict)</label><input value={f.evidence} onChange={set("evidence")} placeholder="e.g. Q4 FY28 results: capacity 1.8x" /></div>
        <div><button>Save review</button></div>
        {err && <div className="error" style={{ flexBasis: "100%" }}>{err}</div>}
      </form> : <p className="muted small">Read only.</p>}
    </div>
  );
}

// ------------------------------------------------------------------ transcripts (company tab)
type T = { id: number; period: string; call_date: string; media: string; source_url: string; summary: string[]; summary_by: string; source: string; source_label: string; uploaded_by: string; chars: number };
type Stmt = { index: number; text: string; forward: boolean; commitment: boolean; metric: string; target: string | null; unit: string; due_by: string | null; deadline_text: string; confidence: string; tone: number };
type Full = T & { text: string; statements: Stmt[]; tone: { score: number; label: string; positive: number; negative: number; uncertain: number } };

export function CallsTab({ symbol, canEdit }: { symbol: string; canEdit: boolean }) {
  const [ts, setTs] = useState<T[] | null>(null);
  const [cl, setCl] = useState<CommitmentList | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const load = () => { api<T[]>(`/companies/${symbol}/transcripts`).then(setTs); api<CommitmentList>(`/commitments?symbol=${symbol}`).then(setCl); };
  useEffect(load, [symbol]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!ts || !cl) return <Loading />;
  const card = cl.scorecards[symbol];
  return (
    <>
      <Scorecard card={card} />
      <Card title="Flags" meta="Overdue promises, revised targets, moved deadlines">
        <FlagList flags={card?.flags ?? []} items={cl.items} />
      </Card>
      <Card title="Management commitments" flush meta="Forward-looking promises from calls; expand a row to review it">
        <CommitmentsTable items={cl.items} canEdit={canEdit} onChange={load} />
      </Card>
      <Card title="Conference calls" meta="Summaries are extractive (the call's own sentences), chosen by rules">
        {ts.length === 0 ? <Empty title="No transcripts uploaded" /> : ts.map((t) => (
          <div key={t.id} style={{ borderBottom: "1px solid var(--line)", padding: "10px 0" }}>
            <div className="row" style={{ justifyContent: "space-between", alignItems: "baseline" }}>
              <div style={{ flex: "1 1 240px", minWidth: 0 }}><b>{t.period}</b> <span className="muted">· {day(t.call_date)} · {t.media}</span> <span className={`chip ${t.source === "sample" ? "warn" : ""}`} style={{ whiteSpace: "normal", maxWidth: "100%" }}>{t.source_label}</span>
                {t.source_url && <> · <a href={t.source_url} target="_blank" rel="noreferrer">source</a></>}</div>
              <button className="link" onClick={() => setOpen(open === t.id ? null : t.id)}>{open === t.id ? "Hide transcript" : "Read with highlights"}</button>
            </div>
            <ul className="insights" style={{ marginTop: 6 }}>{t.summary.map((x, i) => <li key={i}>{x}</li>)}</ul>
            {open === t.id && <Viewer id={t.id} canEdit={canEdit} onDeleted={() => { setOpen(null); load(); }} />}
          </div>))}
      </Card>
      {canEdit && <UploadCall symbol={symbol} onSaved={load} />}
      <p className="small muted">{cl.method}</p>
    </>
  );
}

function Viewer({ id, canEdit, onDeleted }: { id: number; canEdit: boolean; onDeleted: () => void }) {
  const [t, setT] = useState<Full | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api<Full>(`/transcripts/${id}`).then(setT); }, [id]);
  if (!t) return <Loading />;
  async function del() {
    if (!confirm("Delete this transcript and its unreviewed candidates?")) return;
    try { await api(`/transcripts/${id}`, { method: "DELETE" }); onDeleted(); } catch (e) { setErr((e as Error).message); }
  }
  return (
    <div style={{ marginTop: 8 }}>
      <div className="legend" style={{ marginBottom: 6 }}>
        <span><span className="swatch" style={{ background: "var(--info)" }} />Forward-looking</span>
        <span><span className="swatch" style={{ background: "var(--warn)" }} />Commitment candidate (number + forward cue)</span>
        <span className="muted">Overall tone: {t.tone.label} ({t.tone.positive} positive, {t.tone.negative} negative, {t.tone.uncertain} hedging words)</span>
      </div>
      {t.statements.map((s) => (
        <div key={s.index} className={`stmt ${s.commitment ? "commit" : s.forward ? "fwd" : ""}`}>
          {s.text}
          {s.commitment && <span className="subline">{s.metric || "metric?"} → {tgt(s)}{s.due_by && ` by ${day(s.due_by)} (“${s.deadline_text}”)`} · {s.confidence} confidence</span>}
        </div>))}
      {canEdit && <div style={{ marginTop: 8 }}><button className="danger secondary" onClick={del}>Delete transcript</button></div>}
      {err && <div className="error">{err}</div>}
    </div>
  );
}

function UploadCall({ symbol, onSaved }: { symbol: string; onSaved: () => void }) {
  const blank = { period: "", call_date: "", media: "text", source_url: "", text: "" };
  const [f, setF] = useState(blank);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  async function save(e: FormEvent) {
    e.preventDefault(); setMsg(null);
    try {
      const r = await api<{ candidates: number }>(`/companies/${symbol}/transcripts`, { method: "POST", json: f });
      setF(blank); setMsg({ ok: true, text: `Saved. ${r.candidates} commitment candidate(s) extracted for review.` }); onSaved();
    } catch (x) { setMsg({ ok: false, text: (x as Error).message }); }
  }
  return (
    <Card title="Add a conference-call transcript" meta="Paste text or load a .txt file. Audio/video: paste the transcript and link the recording (where you have permission).">
      <form onSubmit={save}>
        <div className="row">
          <div><label>Period</label><input value={f.period} onChange={set("period")} placeholder="Q3 FY27" required /></div>
          <div><label>Call date</label><input type="date" value={f.call_date} onChange={set("call_date")} required /></div>
          <div><label>Original media</label><select value={f.media} onChange={set("media")}><option value="text">Text</option><option value="audio">Audio</option><option value="video">Video</option></select></div>
          <div style={{ flex: 1, minWidth: 220 }}><label>Link to source / recording</label><input value={f.source_url} onChange={set("source_url")} placeholder="https://" /></div>
          <div style={{ alignSelf: "flex-end" }}><input type="file" accept=".txt,text/plain" aria-label="Transcript file" onChange={async (e) => { const x = e.target.files?.[0]; if (x) setF({ ...f, text: await x.text() }); }} /></div>
        </div>
        <textarea rows={6} value={f.text} onChange={set("text")} placeholder="Transcript text" style={{ width: "100%", marginTop: 8 }} required minLength={20} aria-label="Transcript text" />
        <div className="row" style={{ marginTop: 8 }}><button>Save and extract</button></div>
        {msg && <div className={msg.ok ? "ok" : "error"}>{msg.text}</div>}
      </form>
    </Card>
  );
}

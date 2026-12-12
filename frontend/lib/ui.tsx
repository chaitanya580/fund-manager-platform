"use client";

import { Fragment, useMemo, useState, type ReactNode } from "react";
import { Icon, type IconName } from "./icons";

export function PageHeader({ title, sub, crumbs, actions }: { title: ReactNode; sub?: ReactNode; crumbs?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <div style={{ minWidth: 0 }}>
        {crumbs && <div className="crumbs">{crumbs}</div>}
        <h1>{title}</h1>
        {sub && <div className="sub">{sub}</div>}
      </div>
      {actions && <div className="actions">{actions}</div>}
    </div>
  );
}

export function Card({ title, meta, actions, children, flush, className = "", id }: {
  title?: ReactNode; meta?: ReactNode; actions?: ReactNode; children: ReactNode; flush?: boolean; className?: string; id?: string;
}) {
  return (
    <section className={`card ${flush ? "flush" : ""} ${className}`} id={id}>
      {(title || actions) && (
        <div className="card-head">
          <div>{title && <h2>{title}</h2>}{meta && <div className="meta">{meta}</div>}</div>
          {actions && <div className="row" style={{ alignItems: "center" }}>{actions}</div>}
        </div>)}
      {children}
    </section>
  );
}

export function Kpi({ label, value, sub, tone = "", title }: { label: ReactNode; value: ReactNode; sub?: ReactNode; tone?: string; title?: string }) {
  return (
    <div className="kpi" title={title}>
      <div className="label">{label}</div>
      <div className={`value ${tone}`}>{value}</div>
      {sub != null && <div className="sub">{sub}</div>}
    </div>
  );
}

export function Seg<T extends string>({ options, value, onChange, label }: { options: { id: T; label: ReactNode }[]; value: T; onChange: (v: T) => void; label?: string }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map((o) => <button key={o.id} type="button" className={o.id === value ? "on" : ""} aria-pressed={o.id === value} onClick={() => onChange(o.id)}>{o.label}</button>)}
    </div>
  );
}

export function PageTabs<T extends string>({ tabs, value, onChange }: { tabs: { id: T; label: ReactNode; count?: number }[]; value: T; onChange: (v: T) => void }) {
  return (
    <div className="pagetabs" role="tablist">
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={t.id === value} className={t.id === value ? "on" : ""} onClick={() => onChange(t.id)}>
          {t.label}{t.count != null && <span className="count">{t.count}</span>}
        </button>))}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="empty"><strong>{title}</strong>{children && <div className="small">{children}</div>}</div>;
}

export function Loading({ what = "Loading" }: { what?: string }) {
  return <div className="skeleton" role="status">{what}…</div>;
}

// ---------------------------------------------------------------- status badges (icon + label, never colour alone)
type Tone = "neutral" | "info" | "good" | "warn" | "bad";
const S: Record<string, [string, Tone, IconName]> = {
  draft: ["Draft", "neutral", "edit"],
  submitted: ["Submitted", "info", "clock"],
  reviewed: ["Reviewed", "info", "clock"],
  approved: ["Approved", "good", "ok"],
  rejected: ["Rejected", "bad", "x"],
  cancelled: ["Cancelled", "neutral", "x"],
  expired: ["Expired", "neutral", "clock"],
  sent: ["Sent", "info", "clock"],
  working: ["Sent · working", "info", "clock"],
  executed: ["Executed (paper)", "good", "ok"],
  partially_filled: ["Partially filled", "warn", "half"],
  OPEN: ["Open", "info", "clock"], SENT: ["Sent", "info", "clock"], PENDING_SEND: ["Pending send", "info", "clock"],
  FILLED: ["Filled", "good", "ok"], PARTIAL: ["Partially filled", "warn", "half"],
  REJECTED: ["Rejected", "bad", "x"], CANCELLED: ["Cancelled", "neutral", "x"], EXPIRED: ["Expired", "neutral", "clock"],
  ok: ["OK", "good", "ok"], error: ["Error", "bad", "alert"], failed: ["Failed", "bad", "alert"],
  open: ["Open", "warn", "alert"], resolved: ["Resolved", "good", "ok"],
  PREPARED: ["Prepared · awaiting confirmation", "warn", "clock"], SENDING: ["Sending", "info", "clock"],
  UNKNOWN: ["Unknown · check Kite", "bad", "alert"], COMPLETE: ["Executed", "good", "ok"], BLOCKED: ["Blocked", "bad", "x"],
};

export function Badge({ status, label }: { status: string; label?: string }) {
  const [text, tone, icon] = S[status] ?? [status, "neutral" as Tone, "dot" as IconName];
  return <span className={`badge ${tone}`}><Icon name={icon} size={12} />{label ?? text}</span>;
}

/** One status for a proposal, taking its paper orders into account once sent. */
export function proposalStatus(p: { status: string; execution?: string | null }): string {
  return p.status === "sent" && p.execution ? p.execution : p.status;
}

export function orderStatus(o: { status: string; qty: number; filled_qty: number }): string {
  return o.filled_qty > 0 && o.filled_qty < o.qty ? "PARTIAL" : o.status;
}

// ---------------------------------------------------------------- sortable table
export type Col<T> = {
  key: string; label: ReactNode; align?: "l" | "r"; title?: string;
  sort?: (r: T) => number | string | null; render: (r: T) => ReactNode; td?: (r: T) => string;
};

export function DataTable<T>({ rows, cols, rowKey, initial, expand, footer, empty, rowClass, onRow }: {
  rows: T[]; cols: Col<T>[]; rowKey: (r: T) => string | number; initial?: { key: string; dir: 1 | -1 };
  expand?: (r: T) => ReactNode; footer?: ReactNode; empty?: ReactNode; rowClass?: (r: T) => string; onRow?: (r: T) => void;
}) {
  const [sort, setSort] = useState(initial ?? null);
  const [open, setOpen] = useState<string | number | null>(null);
  const sorted = useMemo(() => {
    if (!sort) return rows;
    const c = cols.find((x) => x.key === sort.key);
    if (!c?.sort) return rows;
    return [...rows].sort((a, b) => {
      const x = c.sort!(a), y = c.sort!(b);
      if (x == null && y == null) return 0;
      if (x == null) return 1;
      if (y == null) return -1;
      return (x < y ? -1 : x > y ? 1 : 0) * sort.dir;
    });
  }, [rows, cols, sort]);
  const click = (c: Col<T>) => {
    if (!c.sort) return;
    setSort((s) => (s?.key === c.key ? { key: c.key, dir: (s.dir * -1) as 1 | -1 } : { key: c.key, dir: c.align === "l" ? 1 : -1 }));
  };
  if (rows.length === 0 && empty) return <>{empty}</>;
  return (
    <div className="table-wrap">
      <table>
        <thead><tr>
          {expand && <th style={{ width: 28 }} aria-label="Expand" />}
          {cols.map((c) => (
            <th key={c.key} className={`${c.align === "l" ? "l" : ""} ${c.sort ? "sortable" : ""}`} title={c.title}
              aria-sort={sort?.key === c.key ? (sort.dir === 1 ? "ascending" : "descending") : undefined}
              onClick={() => click(c)}>
              {c.label}{c.sort && <span className="arrow">{sort?.key === c.key ? (sort.dir === 1 ? "↑" : "↓") : ""}</span>}
            </th>))}
        </tr></thead>
        <tbody>
          {sorted.map((r) => {
            const k = rowKey(r);
            const isOpen = open === k;
            return (
              <Fragment key={k}>
                <tr className={`${expand || onRow ? "click" : ""} ${isOpen ? "open" : ""} ${rowClass?.(r) ?? ""}`}
                  onClick={() => { if (expand) setOpen(isOpen ? null : k); onRow?.(r); }}>
                  {expand && <td style={{ color: "var(--faint)" }} aria-expanded={isOpen}>{isOpen ? "▾" : "▸"}</td>}
                  {cols.map((c) => <td key={c.key} className={`${c.align === "l" ? "l" : ""} ${c.td?.(r) ?? ""}`}>{c.render(r)}</td>)}
                </tr>
                {isOpen && expand && <tr className="detail"><td colSpan={cols.length + 1}>{expand(r)}</td></tr>}
              </Fragment>);
          })}
          {footer}
        </tbody>
      </table>
    </div>
  );
}

export const RANGES = [
  { id: "30", label: "1M" }, { id: "90", label: "3M" }, { id: "180", label: "6M" }, { id: "365", label: "1Y" }, { id: "3650", label: "All" },
] as const;
export type RangeId = (typeof RANGES)[number]["id"];

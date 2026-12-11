"use client";

import { Icon } from "./icons";
import type { SaleTax } from "./tax";

export type Risk = { level: "info" | "warning" | "critical"; code: string; message: string; symbol: string | null };
export type Impact = {
  lines: { symbol: string; side: string; qty: number; price: string; price_basis: string; value: string; qty_before: number; qty_after: number;
    weight_before: string; weight_after: string; target: string | null; deviation_before: string | null; deviation_after: string | null;
    drift_pct: string | null; short_term_qty: number; long_term_qty: number; turns_long_soon_qty: number; fifo_realised: string | null }[];
  cash_before: string; cash_after: string; cash_pct_before: string; cash_pct_after: string; total_before: string; total_after: string;
  buys: string; sells: string; costs_note: string; risks: Risk[]; price_source: string; tax: SaleTax | null;
};

export function RiskList({ risks }: { risks: Risk[] }) {
  if (risks.length === 0) return <div className="risk info"><Icon name="ok" />No risk flags at current prices.</div>;
  const order = { critical: 0, warning: 1, info: 2 };
  return <>{[...risks].sort((a, b) => order[a.level] - order[b.level]).map((r, i) => (
    <div key={i} className={`risk ${r.level}`}><Icon name={r.level === "info" ? "info" : "alert"} />
      <span><b style={{ textTransform: "capitalize" }}>{r.level === "info" ? "Note" : r.level}:</b> {r.message}</span></div>))}</>;
}


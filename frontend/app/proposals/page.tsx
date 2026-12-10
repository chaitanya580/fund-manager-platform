"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { rupees, tone } from "@/lib/format";

export type PropSummary = {
  id: number; portfolio_id: number; portfolio: string; kind: string; kind_label: string; status: string;
  created_by: string; created_at: string; expires_at: string | null; lines: number; value: string;
  expected_realised: string; ready_to_send: boolean;
};

export default function ProposalsPage() {
  const [scope, setScope] = useState<"open" | "all">("open");
  const [rows, setRows] = useState<PropSummary[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    setRows(null);
    api<PropSummary[]>(`/proposals?status=${scope}`).then(setRows).catch((e) => setError(e.message));
  }, [scope]);

  return (
    <>
      <h1>Proposals</h1>
      <p className="muted small">Proposed trades from the simulators and rules. A proposal is not an order: it needs approval by a fund manager other than its maker, and is then sent as paper orders.</p>
      <div className="tabs">
        <button className={scope === "open" ? "on" : ""} onClick={() => setScope("open")}>Open</button>
        <button className={scope === "all" ? "on" : ""} onClick={() => setScope("all")}>All</button>
      </div>
      {error && <div className="error">{error}</div>}
      <div className="panel">
        {!rows ? <p className="muted">Loading…</p> : rows.length === 0 ? <p className="muted">No proposals.</p> : (
          <table>
            <thead><tr><th>#</th><th className="l">Portfolio</th><th className="l">Type</th><th className="l">Status</th><th>Lines</th><th>Value</th><th>Realised (avg)</th><th className="l">Maker</th><th className="l">Expires</th></tr></thead>
            <tbody>{rows.map((p) => (
              <tr key={p.id}>
                <td><Link href={`/proposals/${p.id}`}>#{p.id}</Link></td><td className="l">{p.portfolio}</td><td className="l">{p.kind_label}</td>
                <td className="l"><span className={`status ${p.status}`}>{p.status}</span>{p.ready_to_send && <span className="chip good"> ready to send</span>}</td>
                <td>{p.lines}</td><td>{rupees(p.value)}</td><td className={tone(p.expected_realised)}>{rupees(p.expected_realised)}</td>
                <td className="l small">{p.created_by}</td><td className="l small">{p.expires_at ? new Date(p.expires_at).toLocaleString("en-IN") : "—"}</td>
              </tr>))}</tbody>
          </table>
        )}
      </div>
    </>
  );
}

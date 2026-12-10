"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, type Summary } from "@/lib/api";

type Overview = {
  aum: string; unrealised: string; unrealised_pct: string; outside_band: number;
  missing_prices: number; portfolios: Summary[];
};
import { pct, rupees, tone } from "@/lib/format";

export default function Overview() {
  const [o, setO] = useState<Overview | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<Overview>("/overview").then(setO).catch((e) => setError(e.message));
  }, []);

  if (error) return <div className="error">{error}</div>;
  if (!o) return <p className="muted">Loading portfolios…</p>;
  const rows = o.portfolios;

  return (
    <>
      <h1>Firm overview</h1>
      <div className="kpis">
        <div className="kpi"><div className="label">Assets under management</div><div className="value">{rupees(o.aum)}</div></div>
        <div className="kpi"><div className="label">Unrealised P&amp;L</div><div className={`value ${tone(o.unrealised)}`}>{rupees(o.unrealised)} ({pct(o.unrealised_pct, true)})</div></div>
        <div className="kpi"><div className="label">Portfolios outside band</div><div className={`value ${o.outside_band ? "flag" : ""}`}>{o.outside_band} of {rows.length}</div></div>
        <div className="kpi"><div className="label">Missing prices</div><div className={`value ${o.missing_prices ? "flag" : ""}`}>{o.missing_prices}</div></div>
      </div>
      <div className="panel">
        <h2>Portfolios</h2>
        {rows.length === 0 ? <p className="muted">No portfolios assigned to you.</p> : (
          <table>
            <thead><tr><th>Portfolio</th><th>Value</th><th>Unrealised</th><th>Unrealised %</th><th>Cash</th><th>Max deviation</th><th className="l">Status</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td><Link href={`/portfolios/${r.id}`}>{r.name}</Link></td>
                  <td>{rupees(r.total_value)}</td>
                  <td className={tone(r.unrealised)}>{rupees(r.unrealised)}</td>
                  <td className={tone(r.unrealised_pct)}>{pct(r.unrealised_pct, true)}</td>
                  <td>{pct(r.cash_pct)}</td>
                  <td className={r.outside_band ? "flag" : ""}>{r.max_deviation == null ? "—" : `${Number(r.max_deviation).toFixed(2)} pp`}</td>
                  <td className="l">
                    {r.outside_band > 0 && <span className="chip warn">{r.outside_band} outside band</span>}{" "}
                    {r.missing_prices.length > 0 && <span className="chip warn" title={r.price_error ?? ""}>no price: {r.missing_prices.join(", ")}</span>}{" "}
                    <span className="chip">{r.price_source === "mock" ? "mock prices" : r.price_source}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}

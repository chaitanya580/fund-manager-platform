"use client";

import Link from "next/link";
import type { Overview } from "./api";
import { pct, rupees, tone } from "./format";
import { Badge, Empty } from "./ui";

export function PortfolioTable({ o }: { o: Overview }) {
  if (o.portfolios.length === 0) return <Empty title="No portfolios assigned to you" />;
  return (
    <div className="table-wrap"><table>
      <thead><tr><th className="l">Portfolio</th><th>Value</th><th>Invested</th><th>Unrealised</th><th>Return</th><th>Realised</th><th>Cash</th><th>Max deviation</th><th className="l">Status</th></tr></thead>
      <tbody>{o.portfolios.map((r) => (
        <tr key={r.id}>
          <td className="l"><Link href={`/portfolios/${r.id}`} className="sym">{r.name}</Link></td>
          <td>{rupees(r.total_value)}</td><td>{rupees(r.equity_invested)}</td>
          <td className={tone(r.unrealised)}>{rupees(r.unrealised)}</td><td className={tone(r.unrealised_pct)}>{pct(r.unrealised_pct, true)}</td>
          <td className={tone(r.realised)}>{rupees(r.realised)}</td><td>{pct(r.cash_pct)}</td>
          <td className={r.outside_band ? "flag" : ""}>{r.max_deviation == null ? "—" : `${Number(r.max_deviation).toFixed(2)} pp`}</td>
          <td className="l">
            {r.outside_band > 0 ? <Badge status="open" label={`${r.outside_band} outside band`} /> : <Badge status="ok" label="Within band" />}{" "}
            {r.missing_prices.length > 0 && <span className="chip warn" title={r.price_error ?? ""}>no price: {r.missing_prices.join(", ")}</span>}
          </td>
        </tr>))}</tbody>
    </table></div>
  );
}

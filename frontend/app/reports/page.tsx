"use client";

import { useEffect, useState } from "react";
import { api, type Summary } from "@/lib/api";
import { fyOf, rupees } from "@/lib/format";
import { Icon } from "@/lib/icons";
import { Card, Empty, Loading, PageHeader } from "@/lib/ui";

const REPORTS = [
  { kind: "holdings", title: "Holdings & weights", desc: "Every holding with quantity, average cost, price, market value, weight, target and deviation. Refused while any price is missing." },
  { kind: "trades", title: "Trade ledger", desc: "All recorded trades with date, side, quantity, price, charges and source." },
  { kind: "capital-gains", title: "Capital gains (FIFO)", desc: "Sells matched to lots oldest-first for the chosen financial year, with an indicative long/short-term split. A chartered accountant must confirm before filing." },
] as const;

export default function ReportsPage() {
  const [ports, setPorts] = useState<Summary[] | null>(null);
  const [error, setError] = useState("");
  const thisFy = fyOf();
  const [fy, setFy] = useState(String(thisFy));
  useEffect(() => { api<Summary[]>("/portfolios").then(setPorts).catch((e) => setError(e.message)); }, []);
  if (error) return <div className="error">{error}</div>;
  if (!ports) return <Loading what="Loading reports" />;
  return (
    <>
      <PageHeader title="Reports" sub="CSV exports generated from the ledger at the moment you download them."
        actions={<><label htmlFor="fy" style={{ margin: 0 }}>Financial year (capital gains)</label>
          <select id="fy" className="inline" value={fy} onChange={(e) => setFy(e.target.value)}>
            {[0, 1, 2, 3].map((k) => <option key={k} value={thisFy - k}>FY {thisFy - k}–{String(thisFy - k + 1).slice(2)}</option>)}
          </select></>} />
      <div className="grid cols-3 section-gap">
        {REPORTS.map((r) => <Card key={r.kind} title={r.title}><p className="small muted" style={{ margin: 0 }}>{r.desc}</p></Card>)}
      </div>
      <Card flush title="Download by portfolio">
        {ports.length === 0 ? <Empty title="No portfolios" /> : <div className="table-wrap"><table>
          <thead><tr><th className="l">Portfolio</th><th>Value</th><th className="l">Exports (CSV)</th></tr></thead>
          <tbody>{ports.map((p) => {
            const base = `/api/portfolios/${p.id}/reports`;
            return (
              <tr key={p.id}>
                <td className="l"><span className="sym">{p.name}</span>{p.missing_prices.length > 0 && <span className="subline flag">Holdings report unavailable: no price for {p.missing_prices.join(", ")}</span>}</td>
                <td>{rupees(p.total_value)}</td>
                <td className="l"><div className="row" style={{ gap: 6 }}>
                  <a className="btn secondary" href={`${base}/holdings.csv`}><Icon name="download" size={14} />Holdings</a>
                  <a className="btn secondary" href={`${base}/trades.csv`}><Icon name="download" size={14} />Trades</a>
                  <a className="btn secondary" href={`${base}/capital-gains.csv?fy=${fy}`}><Icon name="download" size={14} />Capital gains FY {fy}–{String(Number(fy) + 1).slice(2)}</a>
                </div></td>
              </tr>);
          })}</tbody>
        </table></div>}
      </Card>
    </>
  );
}

"use client";

import { useEffect, useState } from "react";
import { api, type Overview } from "@/lib/api";
import { pct, rupees, tone } from "@/lib/format";
import { PortfolioTable } from "@/lib/portfolio-table";
import { Card, Kpi, Loading, PageHeader } from "@/lib/ui";

export default function PortfoliosPage() {
  const [o, setO] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api<Overview>("/overview").then(setO).catch((e) => setError(e.message)); }, []);
  if (error) return <div className="error">{error}</div>;
  if (!o) return <Loading what="Loading portfolios" />;
  return (
    <>
      <PageHeader title="Portfolios" sub="Every portfolio you can access. Open one for holdings, simulators, targets and its ledger." />
      <div className="kpis">
        <Kpi label="Total AUM" value={rupees(o.aum)} sub={`${o.portfolios.length} portfolios`} />
        <Kpi label="Unrealised P&L" value={rupees(o.unrealised)} tone={tone(o.unrealised)} sub={<span className={tone(o.unrealised_pct)}>{pct(o.unrealised_pct, true)} on cost</span>} />
        <Kpi label="Outside rebalance band" value={`${o.outside_band} of ${o.portfolios.length}`} tone={o.outside_band ? "flag" : ""} sub="Portfolios with a weight beyond the band" />
        <Kpi label="Missing prices" value={o.missing_prices} tone={o.missing_prices ? "flag" : ""} sub="Portfolios valuing a holding at cost" />
      </div>
      <Card flush title="All portfolios"><PortfolioTable o={o} /></Card>
    </>
  );
}

"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { CorrMatrix } from "@/lib/research-charts";
import { KindDot, signed, toneN, type KindSum, type Src } from "@/lib/research";
import { Card, Empty, Loading, PageHeader } from "@/lib/ui";

type Item = {
  company: { symbol: string; name: string; sector: string; industry: string; business_model: string; competitive_advantages: string; key_risks: string; source: string | null };
  price: string | null; ratios: Record<string, string | null> & { basis: string; missing: string[] };
  technicals: { returns_pct: Record<string, number | null>; volatility_20d_pct: number | null; max_drawdown_1y_pct: number | null; rsi14: number | null; from_52w_high_pct: number } | null;
  behaviour: { regime: string; volume_ratio: number | null; by_kind: KindSum[]; insights: string[] };
  segments: { period: string | null; rows: { segment: string; revenue: string; share_pct: string | null }[]; largest_share_pct: string | null; count: number };
  price_sources: Src[];
};
type Cmp = { symbols: string[]; items: Item[]; correlation_120d: Record<string, Record<string, number | null>> };

export default function ComparePage() {
  return <Suspense fallback={<Loading />}><Compare /></Suspense>;
}

const n = (v: string | null | undefined, suf = "") => (v == null ? "—" : `${Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 })}${suf}`);

function Compare() {
  const params = useSearchParams();
  const router = useRouter();
  const [all, setAll] = useState<{ symbol: string; name: string }[]>([]);
  const picked = (params.get("symbols") ?? "").split(",").filter(Boolean);
  const [d, setD] = useState<Cmp | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api<{ symbol: string; name: string }[]>("/companies").then(setAll); }, []);
  useEffect(() => {
    setErr(""); setD(null);
    if (picked.length >= 2) api<Cmp>(`/compare?symbols=${picked.join(",")}`).then(setD).catch((e) => setErr(e.message));
  }, [params]); // eslint-disable-line react-hooks/exhaustive-deps
  const toggle = (s: string) => {
    const next = picked.includes(s) ? picked.filter((x) => x !== s) : [...picked, s].slice(0, 6);
    router.replace(`/compare?symbols=${next.join(",")}`);
  };
  const row = (label: ReactNode, f: (i: Item) => ReactNode, cls?: (i: Item) => string) => (
    <tr><th className="l" style={{ fontWeight: 500 }}>{label}</th>{d!.items.map((i) => <td key={i.company.symbol} className={cls?.(i) ?? ""}>{f(i)}</td>)}</tr>);
  const text = (label: string, f: (i: Item) => string) => (
    <tr><th className="l" style={{ fontWeight: 500, verticalAlign: "top" }}>{label}</th>{d!.items.map((i) => <td key={i.company.symbol} className="l wrap small" style={{ verticalAlign: "top", minWidth: 200 }}>{f(i) || "—"}</td>)}</tr>);
  const kinds = d ? Array.from(new Set(d.items.flatMap((i) => i.behaviour.by_kind.map((k) => k.kind)))) : [];
  return (
    <>
      <PageHeader crumbs={<Link href="/research">Companies</Link>} title="Compare companies" sub="Business model, revenue mix, valuation, returns and investor behaviour side by side (2 to 6 companies)." />
      <Card title="Choose companies" meta={`${picked.length} selected`}>
        <div className="row" style={{ gap: 6 }}>{all.map((c) => <button key={c.symbol} className={picked.includes(c.symbol) ? "" : "secondary"} onClick={() => toggle(c.symbol)} aria-pressed={picked.includes(c.symbol)}>{c.symbol}</button>)}</div>
      </Card>
      {err && <div className="error">{err}</div>}
      {picked.length < 2 ? <Empty title="Pick at least two companies" /> : !d ? <Loading /> : <>
        {d.items.some((i) => i.company.source === "sample") && <div className="note">Some companies here are <b>sample (fictional)</b> data for the demo.</div>}
        <Card title="Business model" flush>
          <div className="table-wrap"><table>
            <thead><tr><th className="l" />{d.items.map((i) => <th key={i.company.symbol} className="l"><Link href={`/research/${i.company.symbol}`}>{i.company.symbol}</Link><span className="subline" style={{ textTransform: "none", fontWeight: 400 }}>{i.company.name}</span></th>)}</tr></thead>
            <tbody>
              {text("Sector", (i) => [i.company.sector, i.company.industry].filter(Boolean).join(" · "))}
              {text("How it makes money", (i) => i.company.business_model)}
              {text("Advantages", (i) => i.company.competitive_advantages)}
              {text("Key risks", (i) => i.company.key_risks)}
              <tr><th className="l" style={{ fontWeight: 500, verticalAlign: "top" }}>Revenue mix</th>{d.items.map((i) => <td key={i.company.symbol} className="l small" style={{ verticalAlign: "top" }}>
                {i.segments.rows.length === 0 ? "—" : <>{i.segments.rows.map((s, j) => <div key={s.segment} className="nowrap"><span className="swatch" style={{ background: `var(--c${j + 1})` }} /> {s.segment} {n(s.share_pct, "%")}</div>)}
                  <span className="muted">{i.segments.period} · {i.segments.count} segments · largest {n(i.segments.largest_share_pct, "%")}</span></>}</td>)}</tr>
            </tbody>
          </table></div>
        </Card>
        <Card title="Valuation, quality and returns" flush>
          <div className="table-wrap"><table>
            <thead><tr><th className="l" />{d.items.map((i) => <th key={i.company.symbol}>{i.company.symbol}</th>)}</tr></thead>
            <tbody>
              {row("Market cap (₹ cr)", (i) => n(i.ratios.market_cap_cr))}
              {row("P/E", (i) => n(i.ratios.pe))}
              {row("P/B", (i) => n(i.ratios.pb))}
              {row("ROE", (i) => n(i.ratios.roe_pct, "%"))}
              {row("Debt / equity", (i) => n(i.ratios.debt_equity))}
              {row("EBITDA margin", (i) => n(i.ratios.ebitda_margin_pct, "%"))}
              {row("Revenue growth (FY)", (i) => n(i.ratios.revenue_growth_pct, "%"))}
              {row("Dividend yield", (i) => n(i.ratios.dividend_yield_pct, "%"))}
              {["1m", "3m", "6m", "1y"].map((k) => <tr key={k}><th className="l" style={{ fontWeight: 500 }}>Return {k.toUpperCase()}</th>{d.items.map((i) => { const v = i.technicals?.returns_pct[k] ?? null; return <td key={i.company.symbol} className={toneN(v)}>{signed(v)}</td>; })}</tr>)}
              {row("Volatility (20d, ann.)", (i) => (i.technicals?.volatility_20d_pct == null ? "—" : `${i.technicals.volatility_20d_pct.toFixed(1)}%`))}
              {row("Max drawdown (1Y)", (i) => signed(i.technicals?.max_drawdown_1y_pct))}
              {row("Trading activity", (i) => `${i.behaviour.regime}${i.behaviour.volume_ratio != null ? ` · ${i.behaviour.volume_ratio.toFixed(2)}×` : ""}`)}
              {row("Price data", (i) => i.price_sources.map((s) => s.label).join(", ") || "none")}
            </tbody>
          </table></div>
        </Card>
        <div className="grid cols-2">
          <Card title="How investors react, by event type" flush meta="Average move over the week after (count)">
            <div className="table-wrap"><table>
              <thead><tr><th className="l" />{d.items.map((i) => <th key={i.company.symbol}>{i.company.symbol}</th>)}</tr></thead>
              <tbody>{kinds.map((k) => <tr key={k}><th className="l" style={{ fontWeight: 500 }}><KindDot kind={k} /></th>{d.items.map((i) => { const s = i.behaviour.by_kind.find((x) => x.kind === k); return <td key={i.company.symbol} className={toneN(s?.avg_short_pct)}>{s ? <>{signed(s.avg_short_pct)} <span className="muted">({s.count})</span></> : "—"}</td>; })}</tr>)}</tbody>
            </table></div>
          </Card>
          <Card title="Return correlation" meta="Daily returns, last 120 sessions">
            <CorrMatrix symbols={d.symbols} matrix={d.symbols.map((a) => d.symbols.map((b) => d.correlation_120d[a][b]))} caption="" />
          </Card>
        </div>
      </>}
    </>
  );
}

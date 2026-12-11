"use client";

import { useEffect, useState, type FormEvent } from "react";
import { api } from "./api";
import { rupees, when } from "./format";
import { Card } from "./ui";

type Rule = {
  id: number; name: string; effective_from: string; long_term_min_days: number; stcg_rate_pct: string; ltcg_rate_pct: string;
  ltcg_exemption: string; cess_pct: string; notes: string; source_reference: string; verified_by: string | null;
  verified_at: string | null; created_by: string; created_at: string;
};

const BLANK = { name: "", effective_from: "", long_term_min_days: "365", stcg_rate_pct: "", ltcg_rate_pct: "", ltcg_exemption: "", cess_pct: "4", source_reference: "", notes: "" };

/** Versioned capital-gains rules. Fund managers add versions; only an admin records CA verification. */
export function TaxRules({ canAdd, canVerify }: { canAdd: boolean; canVerify: boolean }) {
  const [rules, setRules] = useState<Rule[]>([]);
  const [f, setF] = useState(BLANK);
  const [verifier, setVerifier] = useState<Record<number, string>>({});
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const load = () => api<Rule[]>("/tax-rules").then(setRules).catch((e) => setMsg({ ok: false, text: e.message }));
  useEffect(() => { load(); }, []);
  const set = (k: keyof typeof BLANK) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function add(e: FormEvent) {
    e.preventDefault(); setMsg(null);
    try {
      await api("/tax-rules", { method: "POST", json: { ...f, long_term_min_days: Number(f.long_term_min_days) } });
      setF(BLANK); setMsg({ ok: true, text: "Rule version added (unverified until an admin records the CA's check)." }); load();
    } catch (err) { setMsg({ ok: false, text: (err as Error).message }); }
  }
  async function verify(r: Rule) {
    setMsg(null);
    try {
      await api(`/tax-rules/${r.id}/verify`, { method: "POST", json: { verifier: verifier[r.id] ?? "" } });
      setMsg({ ok: true, text: `Recorded verification of “${r.name}”.` }); load();
    } catch (err) { setMsg({ ok: false, text: (err as Error).message }); }
  }
  const today = new Date().toISOString().slice(0, 10);
  const inForce = rules.filter((r) => r.effective_from <= today).sort((a, b) => b.effective_from.localeCompare(a.effective_from) || b.id - a.id)[0];

  return (
    <Card title="Tax rules (capital gains)" flush meta="Every estimate uses the latest rule effective on the sale date. Older versions stay for history.">
      {msg && <div className={msg.ok ? "ok" : "error"} style={{ margin: 12 }}>{msg.text}</div>}
      <div className="table-wrap"><table>
        <thead><tr><th className="l">Rule</th><th className="l">From</th><th>Long-term after</th><th>STCG</th><th>LTCG</th><th>LTCG exemption / yr</th><th>Cess</th><th className="l">Source</th><th className="l">Verification</th></tr></thead>
        <tbody>{rules.map((r) => (
          <tr key={r.id}>
            <td className="l wrap" style={{ minWidth: 240 }}>{r.name}{inForce?.id === r.id && <> <span className="chip">in force</span></>}{r.notes && <span className="subline">{r.notes}</span>}</td>
            <td className="l">{r.effective_from}</td><td>{r.long_term_min_days} days</td><td>{Number(r.stcg_rate_pct)}%</td><td>{Number(r.ltcg_rate_pct)}%</td>
            <td>{rupees(r.ltcg_exemption)}</td><td>{Number(r.cess_pct)}%</td><td className="l small wrap" style={{ maxWidth: 200 }}>{r.source_reference || "—"}</td>
            <td className="l">{r.verified_by ? <span className="small">✓ {r.verified_by}<span className="subline">{when(r.verified_at!)}</span></span>
              : canVerify ? <span className="row" style={{ gap: 6, flexWrap: "nowrap" }}>
                  <input placeholder="CA name, membership no." value={verifier[r.id] ?? ""} onChange={(e) => setVerifier({ ...verifier, [r.id]: e.target.value })} style={{ width: 190 }} />
                  <button className="secondary" onClick={() => verify(r)} disabled={(verifier[r.id] ?? "").trim().length < 3}>Record</button></span>
              : <span className="chip warn">UNVERIFIED</span>}</td>
          </tr>))}</tbody>
      </table></div>
      {canAdd && <form className="row" onSubmit={add} style={{ padding: 12 }}>
        <div><label>New version name</label><input value={f.name} onChange={set("name")} required placeholder="e.g. Finance Act 2027" /></div>
        <div><label>Effective from</label><input type="date" value={f.effective_from} onChange={set("effective_from")} required /></div>
        <div><label>Long-term after (days)</label><input className="num" value={f.long_term_min_days} onChange={set("long_term_min_days")} /></div>
        <div><label>STCG %</label><input className="num" value={f.stcg_rate_pct} onChange={set("stcg_rate_pct")} required /></div>
        <div><label>LTCG %</label><input className="num" value={f.ltcg_rate_pct} onChange={set("ltcg_rate_pct")} required /></div>
        <div><label>LTCG exemption (₹/yr)</label><input className="num" value={f.ltcg_exemption} onChange={set("ltcg_exemption")} required /></div>
        <div><label>Cess %</label><input className="num" value={f.cess_pct} onChange={set("cess_pct")} /></div>
        <div style={{ minWidth: 220 }}><label>Source (Act section / circular)</label><input value={f.source_reference} onChange={set("source_reference")} /></div>
        <div><button>Add version</button></div>
      </form>}
    </Card>
  );
}

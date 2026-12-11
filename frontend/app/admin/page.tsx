"use client";

import { PageHeader } from "@/lib/ui";
import { useEffect, useState, type FormEvent } from "react";
import { api, type Summary } from "@/lib/api";
import { ROLE_LABEL } from "@/lib/format";
import { useMe } from "@/lib/session";
import { TaxRules } from "@/lib/tax-rules";

type U = { id: number; email: string; name: string; role: string; status: string; totp_enabled: boolean; must_change_password: boolean; portfolio_ids: number[] };
type A = { id: number; at: string; actor: string; action: string; entity: string; after: unknown };
type V = { ok: boolean; rows_checked: number; broken_at_id: number | null };

export default function AdminPage() {
  const me = useMe();
  const [users, setUsers] = useState<U[]>([]);
  const [ports, setPorts] = useState<Summary[]>([]);
  const [auditRows, setAudit] = useState<A[]>([]);
  const [verify, setVerify] = useState<V | null>(null);
  const [nu, setNu] = useState({ email: "", name: "", role: "analyst", portfolio_ids: [] as number[] });
  const [np, setNp] = useState({ client_name: "", name: "" });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const load = () => {
    api<U[]>("/admin/users").then(setUsers);
    api<Summary[]>("/portfolios").then(setPorts);
    api<A[]>("/admin/audit?limit=100").then(setAudit);
  };
  useEffect(() => { if (me?.role === "admin") load(); }, [me]); // eslint-disable-line react-hooks/exhaustive-deps
  if (me?.role !== "admin") return <div className="error">Admins only.</div>;

  async function createUser(e: FormEvent) {
    e.preventDefault(); setMsg(null);
    try {
      const r = await api<U & { temporary_password: string }>("/admin/users", { method: "POST", json: nu });
      setMsg({ ok: true, text: `Created ${r.email}. Temporary password (shown once): ${r.temporary_password}` });
      setNu({ email: "", name: "", role: "analyst", portfolio_ids: [] }); load();
    } catch (err) { setMsg({ ok: false, text: (err as Error).message }); }
  }
  async function createPortfolio(e: FormEvent) {
    e.preventDefault(); setMsg(null);
    try {
      const r = await api<{ id: number }>("/admin/portfolios", { method: "POST", json: np });
      setMsg({ ok: true, text: `Created portfolio #${r.id}. Assign it to users below.` });
      setNp({ client_name: "", name: "" }); load();
    } catch (err) { setMsg({ ok: false, text: (err as Error).message }); }
  }
  async function patch(u: U, body: Partial<U> & { reset_totp?: boolean }) {
    setMsg(null);
    try { await api(`/admin/users/${u.id}`, { method: "PATCH", json: body }); load(); }
    catch (err) { setMsg({ ok: false, text: (err as Error).message }); }
  }
  const toggle = (ids: number[], id: number) => ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id];

  return (
    <>
      <PageHeader title="Admin" sub="Users, roles, portfolio access and the tamper-evident audit log." />
      {msg && <div className={msg.ok ? "ok" : "error"}>{msg.text}</div>}
      <div className="panel">
        <h2>Users</h2>
        <table>
          <thead><tr><th>Email</th><th className="l">Name</th><th className="l">Role</th><th className="l">Status</th><th className="l">2-step</th><th className="l">Portfolios</th><th /></tr></thead>
          <tbody>{users.map((u) => (
            <tr key={u.id}>
              <td>{u.email}</td><td className="l">{u.name}</td><td className="l">{ROLE_LABEL[u.role]}</td>
              <td className="l">{u.status}{u.must_change_password ? " · must change password" : ""}</td>
              <td className="l">{u.totp_enabled ? "enrolled" : "not yet"}</td>
              <td className="l">{u.role === "admin" ? <span className="muted">all</span> : ports.map((p) => (
                <label key={p.id} style={{ display: "inline", marginRight: 10, color: "inherit" }}>
                  <input type="checkbox" style={{ width: "auto" }} checked={u.portfolio_ids.includes(p.id)}
                         onChange={() => patch(u, { portfolio_ids: toggle(u.portfolio_ids, p.id) })} /> {p.name}
                </label>))}</td>
              <td className="l">
                {u.id !== me.id && <button className="link" onClick={() => patch(u, { status: u.status === "active" ? "disabled" : "active" })}>{u.status === "active" ? "Disable" : "Enable"}</button>}{" "}
                {u.totp_enabled && <button className="link" onClick={() => patch(u, { reset_totp: true })}>Reset 2-step</button>}
              </td>
            </tr>))}</tbody>
        </table>
        <form className="row" onSubmit={createUser}>
          <div><label>Email</label><input type="email" value={nu.email} onChange={(e) => setNu({ ...nu, email: e.target.value })} required /></div>
          <div><label>Name</label><input value={nu.name} onChange={(e) => setNu({ ...nu, name: e.target.value })} required /></div>
          <div><label>Role</label><select value={nu.role} onChange={(e) => setNu({ ...nu, role: e.target.value })}>
            {Object.entries(ROLE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
          <div><button>Add user</button></div>
        </form>
      </div>
      <div className="panel">
        <h2>New client portfolio</h2>
        <form className="row" onSubmit={createPortfolio}>
          <div><label>Client name</label><input value={np.client_name} onChange={(e) => setNp({ ...np, client_name: e.target.value })} required /></div>
          <div><label>Portfolio name</label><input value={np.name} onChange={(e) => setNp({ ...np, name: e.target.value })} required /></div>
          <div><button>Create</button></div>
        </form>
        <p className="small muted">One client, one Zerodha account, one portfolio, until the client confirms otherwise (PRD F3).</p>
      </div>
      <TaxRules canAdd canVerify />
      <div className="panel">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h2>Audit log</h2>
          <div className="row" style={{ alignItems: "center" }}>
            {verify && <span className={verify.ok ? "chip good" : "chip warn"}>{verify.ok ? `Chain intact (${verify.rows_checked} rows)` : `Chain broken at #${verify.broken_at_id}`}</span>}
            <button className="secondary" onClick={() => api<V>("/admin/audit/verify").then(setVerify)}>Verify chain</button>
          </div>
        </div>
        <table>
          <thead><tr><th>#</th><th className="l">When</th><th className="l">Who</th><th className="l">Action</th><th className="l">Entity</th><th className="l">Details</th></tr></thead>
          <tbody>{auditRows.map((a) => (
            <tr key={a.id}><td>{a.id}</td><td className="l">{new Date(a.at).toLocaleString("en-IN")}</td><td className="l">{a.actor}</td><td className="l">{a.action}</td><td className="l">{a.entity}</td>
              <td className="l small muted" style={{ whiteSpace: "normal" }}>{a.after ? JSON.stringify(a.after) : ""}</td></tr>))}</tbody>
        </table>
      </div>
    </>
  );
}

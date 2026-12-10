"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/lib/session";

export default function PasswordPage() {
  const me = useMe();
  const router = useRouter();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [error, setError] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    if (next !== again) return setError("The new passwords don't match.");
    try {
      await api("/auth/password", { method: "POST", json: { current_password: current, new_password: next } });
      router.replace("/");
      router.refresh();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <form className="panel" style={{ maxWidth: 420 }} onSubmit={submit}>
      <h1>Change password</h1>
      {me?.must_change_password && <div className="note">Set your own password before continuing.</div>}
      <label htmlFor="cur">Current password</label>
      <input id="cur" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required />
      <label htmlFor="new">New password (12+ characters)</label>
      <input id="new" type="password" autoComplete="new-password" minLength={12} value={next} onChange={(e) => setNext(e.target.value)} required />
      <label htmlFor="again">New password again</label>
      <input id="again" type="password" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} required />
      {error && <div className="error">{error}</div>}
      <p><button>Save</button></p>
      <p className="small muted">Saving signs you out everywhere else.</p>
    </form>
  );
}

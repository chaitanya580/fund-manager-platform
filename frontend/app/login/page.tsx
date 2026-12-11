"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { api, type Me } from "@/lib/api";

type Step = { next: "password" } | { next: "totp" } | { next: "enroll"; secret: string; otpauth_uri: string };

export default function LoginPage() {
  const router = useRouter();
  const [step, setStep] = useState<Step>({ next: "password" });
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // Demo mode needs no sign-in: go straight to the site.
  useEffect(() => {
    api<Me>("/auth/me").then((m) => { if (m.demo) router.replace("/"); }).catch(() => {});
  }, [router]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (step.next === "password") {
        setStep(await api<Step>("/auth/login", { method: "POST", json: { email, password } }));
        setPassword("");
      } else {
        const me = await api<Me>("/auth/totp", { method: "POST", json: { code } });
        router.replace(me.must_change_password ? "/account/password" : "/");
      }
    } catch (err) {
      setError((err as Error).message);
      if (step.next !== "password" && (err as { status?: number }).status === 401 &&
          (err as Error).message.includes("Session")) setStep({ next: "password" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="panel" onSubmit={submit}>
      <h1>Sign in</h1>
      <p className="muted small">Fund Manager Platform</p>
      {step.next === "password" && (
        <>
          <label htmlFor="email">Email</label>
          <input id="email" type="email" autoComplete="username" value={email}
                 onChange={(e) => setEmail(e.target.value)} required />
          <label htmlFor="pw">Password</label>
          <input id="pw" type="password" autoComplete="current-password" value={password}
                 onChange={(e) => setPassword(e.target.value)} required />
        </>
      )}
      {step.next === "enroll" && (
        <>
          <p>Two-step sign-in is required. Add this key to an authenticator app
             (Google Authenticator, Authy, 1Password) as a time-based code, then enter the 6-digit code.</p>
          <code className="secret">{step.secret.match(/.{1,4}/g)?.join(" ")}</code>
          <p className="small muted">Or open on a phone: <a href={step.otpauth_uri}>add to authenticator</a></p>
        </>
      )}
      {step.next !== "password" && (
        <>
          <label htmlFor="code">6-digit code</label>
          <input id="code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9 ]{6,7}"
                 value={code} onChange={(e) => setCode(e.target.value)} autoFocus required />
        </>
      )}
      {error && <div className="error">{error}</div>}
      <p><button disabled={busy}>{step.next === "password" ? "Continue" : "Verify"}</button></p>
    </form>
  );
}

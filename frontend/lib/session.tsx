"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, type Me } from "./api";
import { ROLE_LABEL } from "./format";

const MeContext = createContext<Me | null>(null);
export const useMe = () => useContext(MeContext);

const OPEN = ["/login"];

export function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [down, setDown] = useState(false);
  const open = OPEN.includes(path);

  useEffect(() => {
    if (open) return;
    api<Me>("/auth/me")
      .then((m) => {
        setMe(m);
        if (m.must_change_password && path !== "/account/password") router.replace("/account/password");
      })
      .catch((e) => {
        // 401 = not signed in. Anything else (404/502 from the proxy, network) = API not running.
        if (e instanceof ApiError && e.status === 401) router.replace("/login");
        else setDown(true);
      });
  }, [open, path, router]);

  if (open) return <main className="narrow">{children}</main>;
  if (down) return (
    <main className="narrow">
      <h1>Server not reachable</h1>
      <p className="muted">The website loaded, but its backend (the API that holds the data) isn&apos;t answering.
        It may be starting up (free servers sleep when idle — wait a minute and reload), or it isn&apos;t deployed yet.</p>
      <button onClick={() => window.location.reload()}>Try again</button>
    </main>);
  if (!me) return <main className="narrow muted">Loading…</main>;

  async function logout() {
    await api("/auth/logout", { method: "POST" }).catch(() => {});
    router.replace("/login");
  }

  return (
    <MeContext.Provider value={me}>
      <header className="top">
        <Link href="/" className="brand">Fund Manager Platform</Link>
        <nav>
          <Link href="/" className={path === "/" ? "on" : ""}>Overview</Link>
          <Link href="/proposals" className={path.startsWith("/proposals") ? "on" : ""}>Proposals</Link>
          {me.role !== "client" && <Link href="/orders" className={path === "/orders" ? "on" : ""}>Orders</Link>}
          {(me.role === "fund_manager" || me.role === "analyst") && <Link href="/rules" className={path === "/rules" ? "on" : ""}>Rules</Link>}
          {me.role !== "client" && <Link href="/operations" className={path === "/operations" ? "on" : ""}>Operations</Link>}
          {me.role === "admin" && <Link href="/admin" className={path === "/admin" ? "on" : ""}>Admin</Link>}
        </nav>
        <span className="who">
          {me.name} · {ROLE_LABEL[me.role] ?? me.role}
          {!me.demo && <Link href="/account/password">Password</Link>}
          {!me.demo && <button className="link" onClick={logout}>Log out</button>}
        </span>
      </header>
      {me.demo && <div className="banner" style={{ background: "#fff6e5", color: "#a15c00" }}>Demo mode: no sign-in, sample data, everyone acts as the fund manager.</div>}
      <div className="banner">Recommendation-first. Approved proposals become PAPER orders only; nothing here can place a real order.</div>
      <main>{children}</main>
    </MeContext.Provider>
  );
}

"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, type Me } from "./api";
import { ROLE_LABEL } from "./format";
import { Icon, type IconName } from "./icons";

const MeContext = createContext<Me | null>(null);
export const useMe = () => useContext(MeContext);

const OPEN = ["/login"];

type NavItem = { href: string; label: string; icon: IconName; match: (p: string) => boolean; show: (role: string) => boolean };
const STAFF = (r: string) => r !== "client";
const NAV: { group: string; items: NavItem[] }[] = [
  { group: "Portfolio", items: [
    { href: "/", label: "Dashboard", icon: "dashboard", match: (p) => p === "/", show: () => true },
    { href: "/portfolios", label: "Portfolios", icon: "portfolio", match: (p) => p.startsWith("/portfolios"), show: () => true },
    { href: "/analytics", label: "Analytics", icon: "chart", match: (p) => p.startsWith("/analytics"), show: () => true },
  ] },
  { group: "Research", items: [
    { href: "/behaviour", label: "Behaviour", icon: "pulse", match: (p) => p.startsWith("/behaviour"), show: STAFF },
    { href: "/research", label: "Companies", icon: "building", match: (p) => p.startsWith("/research"), show: STAFF },
    { href: "/compare", label: "Compare", icon: "columns", match: (p) => p.startsWith("/compare"), show: STAFF },
    { href: "/commitments", label: "Commitments", icon: "flag", match: (p) => p.startsWith("/commitments"), show: STAFF },
  ] },
  { group: "Decisions", items: [
    { href: "/recommendations", label: "Recommendations", icon: "spark", match: (p) => p.startsWith("/recommendations"), show: STAFF },
    { href: "/proposals", label: "Proposals & Approvals", icon: "check", match: (p) => p.startsWith("/proposals"), show: () => true },
    { href: "/orders", label: "Orders & Trades", icon: "orders", match: (p) => p.startsWith("/orders"), show: STAFF },
  ] },
  { group: "Control", items: [
    { href: "/rules", label: "Risk & Rules", icon: "shield", match: (p) => p.startsWith("/rules"), show: (r) => r === "fund_manager" || r === "analyst" },
    { href: "/operations", label: "Operations", icon: "sync", match: (p) => p.startsWith("/operations"), show: STAFF },
    { href: "/readiness", label: "Launch readiness", icon: "rocket", match: (p) => p.startsWith("/readiness"), show: (r) => r === "admin" || r === "fund_manager" },
    { href: "/reports", label: "Reports", icon: "file", match: (p) => p.startsWith("/reports"), show: () => true },
    { href: "/admin", label: "Admin", icon: "users", match: (p) => p.startsWith("/admin"), show: (r) => r === "admin" },
  ] },
];

export function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [down, setDown] = useState(false);
  const [menu, setMenu] = useState(false);
  const [pending, setPending] = useState(0);
  const [liveOn, setLiveOn] = useState(false);
  useEffect(() => { api<{ live_orders: boolean }>("/health").then((h) => setLiveOn(!!h.live_orders)).catch(() => {}); }, []);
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

  useEffect(() => { setMenu(false); }, [path]);
  useEffect(() => {
    if (!me || me.role === "client") return;
    api<{ status: string }[]>("/proposals?status=open")
      .then((r) => setPending(r.filter((p) => p.status === "submitted" || p.status === "reviewed").length))
      .catch(() => {});
  }, [me, path]);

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
  const current = NAV.flatMap((g) => g.items).find((i) => i.match(path));

  return (
    <MeContext.Provider value={me}>
      <div className={`app ${menu ? "menu-open" : ""}`}>
        <aside className="sidebar" aria-label="Main navigation">
          <Link href="/" className="brand" style={{ textDecoration: "none" }}><span className="brand-mark">FM</span>Fund Manager</Link>
          <nav>
            {NAV.map((g) => {
              const items = g.items.filter((i) => i.show(me.role));
              if (!items.length) return null;
              return (
                <div key={g.group} style={{ display: "contents" }}>
                  <div className="nav-label">{g.group}</div>
                  {items.map((i) => (
                    <Link key={i.href} href={i.href} className={i.match(path) ? "on" : ""} aria-current={i.match(path) ? "page" : undefined}>
                      <Icon name={i.icon} />{i.label}
                      {i.href === "/proposals" && pending > 0 && <span className="count" title="Awaiting approval">{pending}</span>}
                    </Link>))}
                </div>);
            })}
          </nav>
          {liveOn
            ? <div className="safety"><b>Live sending is ON.</b> Approved proposals can become Zerodha orders after a typed confirmation by an authorised person.</div>
            : <div className="safety"><b>Paper trading only.</b> Live Zerodha sending is switched off; approved proposals become paper orders.</div>}
          <div className="user">
            <strong>{me.name}</strong>{ROLE_LABEL[me.role] ?? me.role}
            {!me.demo && <div style={{ marginTop: 6, display: "flex", gap: 12 }}>
              <Link href="/account/password">Password</Link>
              <button className="link" onClick={logout}>Log out</button>
            </div>}
          </div>
        </aside>
        <div className="scrim" onClick={() => setMenu(false)} />
        <div className="content">
          <div className="topbar">
            <button aria-label="Open menu" onClick={() => setMenu(true)}><Icon name="menu" /></button>
            <span className="title">{current?.label ?? "Fund Manager"}</span>
          </div>
          {me.demo && <div className="banner demo">Demo mode: no sign-in, sample data, everyone acts as the fund manager.</div>}
          <main>{children}</main>
        </div>
      </div>
    </MeContext.Provider>
  );
}

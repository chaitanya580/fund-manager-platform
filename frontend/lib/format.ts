const inr = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

// Values arrive as decimal strings; formatting only, never arithmetic on money in the browser.
export function rupees(v: string | null | undefined): string {
  if (v == null) return "—";
  const n = Number(v);
  return (n < 0 ? "−₹" : "₹") + inr.format(Math.abs(n));
}

export function pct(v: string | null | undefined, signed = false): string {
  if (v == null) return "—";
  const n = Number(v);
  return (signed && n > 0 ? "+" : "") + n.toFixed(2) + "%";
}

export function pp(v: string | null | undefined): string {
  if (v == null) return "—";
  const n = Number(v);
  return (n > 0 ? "+" : "") + n.toFixed(2) + " pp";
}

export function tone(v: string | null | undefined): string {
  if (v == null) return "";
  const n = Number(v);
  return n > 0 ? "pos" : n < 0 ? "neg" : "";
}

export const ROLE_LABEL: Record<string, string> = {
  admin: "Admin", fund_manager: "Fund manager", analyst: "Analyst", client: "Client",
};

/** Compact rupees for chart axes only (₹3.50L, ₹1.20Cr). Tables use rupees(). */
export function compactINR(n: number): string {
  const a = Math.abs(n), sign = n < 0 ? "−" : "";
  if (a >= 1e7) return `${sign}₹${(a / 1e7).toFixed(2)}Cr`;
  if (a >= 1e5) return `${sign}₹${(a / 1e5).toFixed(2)}L`;
  if (a >= 1e3) return `${sign}₹${(a / 1e3).toFixed(1)}k`;
  return `${sign}₹${a.toFixed(0)}`;
}

export function shortDate(iso: string): string {
  return new Date(iso + (iso.length === 10 ? "T00:00:00" : "")).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "2-digit" });
}

export function when(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

/** Indian financial year label for a date: FY 2026-27 starts 1 Apr 2026. */
export function fyOf(d = new Date()): number {
  return d.getMonth() >= 3 ? d.getFullYear() : d.getFullYear() - 1;
}

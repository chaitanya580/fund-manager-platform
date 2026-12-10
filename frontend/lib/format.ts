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

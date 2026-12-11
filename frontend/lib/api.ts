// All calls go to /api, which next.config.ts rewrites to the FastAPI backend.
// The session lives in an HttpOnly cookie; nothing secret is stored in the browser.

export class ApiError extends Error {
  constructor(public status: number, message: string, public detail?: unknown) {
    super(message);
  }
}

export async function api<T = unknown>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, ...rest } = init;
  const res = await fetch(`/api${path}`, {
    credentials: "same-origin",
    ...rest,
    headers: { ...(json !== undefined ? { "Content-Type": "application/json" } : {}), ...rest.headers },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = (body as { detail?: unknown }).detail;
    const msg = typeof d === "string" ? d
      : Array.isArray(d) ? d.map((e) => `${(e.loc ?? []).slice(-1)[0] ?? ""}: ${e.msg}`).join("; ")
      : d && typeof d === "object" && "message" in d ? String((d as { message: unknown }).message)
      : res.statusText;
    if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth/")) {
      window.location.href = "/login";
    }
    if (res.status === 403 && msg === "password_change_required" && typeof window !== "undefined") {
      window.location.href = "/account/password";
    }
    throw new ApiError(res.status, msg, d);
  }
  return body as T;
}

export type Me = { id: number; email: string; name: string; role: string; must_change_password: boolean; demo?: boolean };

export type Row = {
  symbol: string; qty: number; avg_price: string; invested: string; ltp: string | null;
  market_value: string; unrealised: string; unrealised_pct: string; realised: string;
  weight: string; target: string | null; deviation: string | null; outside_band: boolean;
};

export type Summary = {
  id: number; name: string; total_value: string; unrealised: string; unrealised_pct: string;
  cash_pct: string; max_deviation: string | null; outside_band: number; missing_prices: string[];
  price_source: string; price_error: string | null;
};

export type Detail = Summary & {
  book: "real" | "paper"; paper_fills: number; halted: boolean; halt_reason: string | null; open_breaks: number;
  settings: { cash_floor_pct: string; cash_target_pct: string; rebalance_band_pp: string };
  target_version: number; broker_status: string; priced_at: string; can_edit: boolean;
  valuation: {
    rows: Row[]; cash: Row; total_value: string; equity_invested: string; equity_value: string;
    unrealised: string; unrealised_pct: string; realised: string; band_pp: string; missing_prices: string[];
  };
};

export type Fifo = { realised: string; long_term_qty: number; short_term_qty: number; turns_long_soon_qty: number };

export type Check = { name: string; ok: boolean; detail: string; symbol: string | null };

export type Preview = {
  lines: { symbol: string; side: string; qty: number; price: string; value: string; expected_realised: string; reason: string; fifo: Fifo | null }[];
  cash_before: string; cash_after: string; cash_raised: string; realised: string; total_value: string;
  post_weights: Record<string, string>; notes: string[];
};

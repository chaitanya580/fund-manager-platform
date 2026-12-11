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
  cash?: string; equity_invested?: string; equity_value?: string; realised?: string;
};

export type FirmHolding = {
  symbol: string; qty: number; invested: string; avg_price: string; ltp: string | null; market_value: string;
  unrealised: string; unrealised_pct: string; realised: string; weight: string; portfolios: number;
};

export type Overview = {
  aum: string; unrealised: string; unrealised_pct: string; equity_invested: string; equity_value: string;
  realised: string; cash: string; cash_pct: string; outside_band: number; missing_prices: number;
  portfolios: Summary[]; holdings: FirmHolding[];
};

export type PerfSummary = {
  start_day: string | null; end_day: string | null; start_value: string | null; end_value: string | null;
  change: string | null; twr_pct: string | null; daily_return_pct: string | null; daily_change: string | null;
  overall_return_pct: string | null; contributions: string | null;
};
export type Perf = {
  points: { day: string; value: string; equity: string; cash: string; contributions: string; flow: string }[];
  summary: PerfSummary; sources: string[];
};

export type Activity = {
  type: "trade" | "cash"; id: number; portfolio_id: number; portfolio: string; on: string;
  symbol?: string; side?: string; qty?: number; price?: string; amount: string; charges?: string; source?: string; kind?: string;
};

export type Limits = { per_order_cap: string; daily_cap: string; limit_band_pct: string; broker: string; order_mode: string; order_types: string[]; products: string[] };

export type Detail = Summary & {
  book: "real" | "paper"; paper_fills: number; halted: boolean; halt_reason: string | null; open_breaks: number;
  settings: { cash_floor_pct: string; cash_target_pct: string; rebalance_band_pp: string; max_stock_pct?: string };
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

export type PropSummary = {
  id: number; portfolio_id: number; portfolio: string; kind: string; kind_label: string; status: string;
  created_by: string; created_at: string; expires_at: string | null; lines: number; value: string;
  expected_realised: string; ready_to_send: boolean; execution?: string | null; rationale?: string;
};

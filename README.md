# Fund Manager Portfolio Platform

**New here or continuing in a new Claude session? Start with [`docs/HANDOFF.md`](docs/HANDOFF.md).**

Recommendation-first portfolio platform for an Indian investment manager, on Zerodha Kite Connect.
Built from the PRD & Architecture spec of 23 Nov 2026.

**No live orders by default.** Simulators and rules produce *proposals*. An approved proposal becomes
**paper** orders (the `orders` table has a database CHECK `mode = 'paper'`). A guarded live path
exists (`app/live.py`, separate `live_orders` table), but it refuses to send unless
`FMP_LIVE_ORDERS_ENABLED=true`, which is **off by default**. The server won't start with it on unless
the broker is Zerodha, demo mode is off, and named confirmers are configured. It has **not** been
exercised against a real Zerodha account and must not be enabled before that validation and
compliance sign-off.

## Run it

Backend (FastAPI, Python 3.12+), on port 8010:

```bash
cd backend
python -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env            # defaults: mock broker, SQLite file backend/fmp.db
.venv/bin/python -m app.seed    # demo data; prints one-time passwords
.venv/bin/uvicorn app.main:app --port 8010
```

Frontend (Next.js), on port 3010; it proxies `/api` to the backend:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3010 and sign in as `fm@example.test` with the printed password. The first
sign-in shows a key for an authenticator app (TOTP is required for every user), then asks you to
set your own password. Seeded users: `admin`, `fm`, `fm2` (a second fund manager, so one can
approve the other's proposals), `analyst`, `client`, all `@example.test`.

Background jobs (IST schedule: token check 08:45, sync 09:20 then every 15 min while the market
is open and 16:30, paper matching every minute, rules 15:35, closing valuations 15:45, price
history 18:00):

```bash
cd backend
.venv/bin/python -m app.jobs run          # scheduler loop
.venv/bin/python -m app.jobs once sync    # one job now: token_check|sync|paper|rules|valuations|candles
```

Paper orders only fill during market hours (09:15–15:30 IST, weekdays). For a demo outside those
hours set `FMP_PAPER_IGNORE_MARKET_HOURS=true`; never set it in production.

### PostgreSQL

SQLite creates its tables automatically. Any other database is migrated with Alembic:

```bash
cd backend
export FMP_DATABASE_URL=postgresql+psycopg://user:pass@host/fmp
.venv/bin/alembic upgrade head
.venv/bin/python -m app.seed      # optional demo data
```

After changing `app/models.py`: `alembic revision --autogenerate -m "..."`, read the generated
file, then `alembic upgrade head`. `alembic check` fails if models and migrations disagree.

### Tests

```bash
cd backend && .venv/bin/python -m pytest          # 180 tests, SQLite
FMP_TEST_DATABASE_URL=postgresql+psycopg://...@host/fmp_test .venv/bin/python -m pytest
```

The second form runs the suite on an **empty, throwaway** PostgreSQL database (every test drops
all tables). Both pass on PostgreSQL 16.

## Deploy (demo): Netlify + Render

1. **Backend on Render:** New → Blueprint → this repo. `render.yaml` creates the API (`fmp-api`)
   and a PostgreSQL database. When asked, set `FMP_FRONTEND_ORIGIN` to your Netlify address.
   The first start migrates the database and seeds demo users: copy their one-time passwords
   from the service's **Logs** (shown once). To choose the fund manager's starting password
   instead, fill in `FMP_SEED_FM_PASSWORD` (12+ characters) before the first deploy. The scheduler worker is commented out (Render has
   no free worker plan).
2. **Frontend on Netlify:** import this repo; `netlify.toml` builds `frontend/`. Under Site
   configuration → Environment variables set `FMP_API_URL` to the Render API address
   (e.g. `https://fmp-api.onrender.com`, no trailing slash), then redeploy.

Both stay on the mock broker and paper orders. `render.yaml` turns on **demo mode**
(`FMP_DEMO_NO_LOGIN=true`): no sign-in, every visitor acts as the sample fund manager. Turn it
off before the deployment ever holds real client data. Free Render services sleep when idle, so the
first sign-in after a while can take about a minute.

## What's built (PRD milestones)

| PRD | Status |
| --- | --- |
| M1 Auth, roles, audit, admin | Done: password + mandatory TOTP, lockout, 30-min idle / 12-h sessions, 4 roles with per-portfolio access, hash-chained audit log with verify |
| M2 Kite login and token store | Done, **not yet tried against a real Kite app**: login with anti-forgery state, `/session/token`, token encrypted (Fernet), expiry 06:00 IST |
| M3 Sync | Done: imports today's Kite trades (deduplicated; skips exact matches of hand-entered trades), snapshots holdings incl. T1 |
| M4 Ledger | Done: FIFO lots and average cost side by side, charges switch, splits and bonuses as corporate actions |
| M5 Dashboard | Done: overview, portfolio detail, allocation vs target with bands, lots, versioned targets, manual trades and cash |
| M6 Live ticks | Not built: prices are polled LTP (`/quote/ltp`, max 1 request/s), not WebSocket |
| M7 Simulators | Done: rebalance, profit booking P1–P4, withdrawal, averaging down, partial sell, position size; FIFO tax view per sell |
| M8 Rules & Fibonacci | Done: gain, drawdown, band and Fibonacci rules (manual swing); cooldown in sessions; gain/fib need a back-test signed off for the current version before enabling |
| M9 Proposals & approval | Done: draft → submitted → (reviewed) → approved (+ client consent if required); approver ≠ maker; expire at the 15:30 close; open recon breaks block new proposals |
| M10 Paper OMS | Done: all-or-nothing pre-trade checks (kill switch, hours, price drift ±2%, caps, cash floor, concentration, quantity), idempotent sends, LIMIT/CNC, match engine, kill switch; paper fills kept out of the real ledger ("paper book" view) |
| M11 Reconciliation | Done for quantity and average price (₹0.05 tolerance). Cash not reconciled yet (needs `/user/margins`) |
| M12 Reports & alerts | Done: CSV holdings, trades and FIFO capital gains by financial year; in-app alerts. Email/WhatsApp alerts not built |
| M13 Live orders | Built behind `FMP_LIVE_ORDERS_ENABLED` (default off); **not validated on a real account**. See "Phases 6-8" below |

## Interface (UI/UX redesign)

Navy sidebar with nine sections: Dashboard, Portfolios, Analytics, Recommendations, Proposals & Approvals,
Orders & Trades, Risk & Rules, Operations, Reports (plus Admin for admins). It collapses to a drawer on phones.
The typeface is Inter (bundled with `@fontsource-variable/inter`, so there is no font CDN). Charts are hand-written SVG
(`frontend/lib/charts.tsx`) and use a categorical palette checked for colour-blind safety.
Shared building blocks are in `frontend/lib/ui.tsx`: a sortable table, status badges (each has an icon and a label),
KPI tiles, tabs and empty states.

New read-only endpoints (all tested in `backend/tests/test_performance*.py`):

| Endpoint | What it returns |
|---|---|
| `GET /api/portfolios/{id}/performance?days=` | Daily value series rebuilt from the ledger (trades, cash movements, corporate actions) and the stored daily closes. Also time-weighted, daily and overall return (`app/domain/performance.py`). |
| `GET /api/performance?days=` | The same, combined across every portfolio the user can see. |
| `GET /api/activity?limit=` | Recent trades and cash movements across portfolios (staff only). |
| `GET /api/limits` | Firm order limits from config: per-order cap, daily cap, LIMIT band. Paper/LIMIT/CNC only. |

**Other additions to existing endpoints**
- `/api/overview` now includes realised P&L, cash and market value, and holdings summed across portfolios.
- Proposal detail now includes `impact` (`app/domain/impact.py`): weight before and after each trade, cash before and after, FIFO short/long-term quantity, and risk flags (concentration, cash floor, band, price drift, oversell). Trading costs are deliberately **not** modelled; the screen says they come from the contract note.
- Proposal summaries now include `execution` (executed / partially filled / working / cancelled), derived from the proposal's paper orders.

**Data caveats**
- Under the mock broker, price history is the broker's generated *sample* series. Every chart that uses it is labelled "Sample prices (simulated)".
- Sector allocation shows **Unclassified**, because no sector data source is configured. Sectors are not guessed.

## Management upgrade (Phases 1-5 of `docs/upgrade-plan.md`)

The plan, feature inventory, gap analysis and priority matrix are in `docs/upgrade-plan.md`.

**Allocation and profit booking (Phase 2)**
- Holdings flag **▲ Over / ▼ Under** when a weight is outside the rebalance band. *Book profit* opens a preview that sells (weight − target) / weight of the holding. *Top up* buys the gap as a % of portfolio value.
- The simulator has a **Buy/sell by %** tool: several stocks, % of the holding or % of portfolio value. Sells run first, and buys are capped by the cash floor.
- **Tax** (`app/domain/tax.py`): FIFO short-term/long-term gains, short-term losses set against long-term gains, the yearly LTCG exemption applied once, and cess. Every simulator preview and proposal shows the extra tax of its sells and what waiting for long-term would save. The portfolio Tax tab adds the financial-year summary and a per-lot sale estimator.
- Tax rates are **rows in `tax_rules`**, versioned by effective date. Fund managers add versions and only an admin records a chartered accountant's verification. The seeded defaults are marked UNVERIFIED. Surcharge, STT and grandfathering are not modelled.
- `POST /api/portfolios/{id}/trades/import`: CSV import of past trades. It runs a dry run first and saves all rows or none, re-books everything through FIFO and is audited. It records history only and never places an order.

**Research and behavioural analytics (Phases 3-5)**. Sidebar group *Research*: Behaviour, Companies, Compare, Commitments.
- `app/domain/behaviour.py` covers volume spikes (≥ 2σ over the prior 20 days) and the volume regime (20 vs 120 days). For each event it measures the week before, the day, the week after, the volume multiple and the surprise against expectations. It also gives a lexicon sentiment with the matched words and plain-language insights. Returns are raw unless the company has a benchmark. The text says "coincided with", never "caused".
- `app/domain/technical.py` (SMA/EMA/RSI/MACD, volatility, drawdown, 52-week range) and `app/domain/fundamentals.py` (TTM P/E, P/B, ROE, D/E, margins, growth, yield; it lists any missing inputs).
- `app/domain/transcripts.py` finds forward-looking sentences and extracts commitment candidates with metric, target and deadline (for example "double capacity in two years" → capacity, 2x, call date + 2 years). It flags overdue promises, revised targets and moved deadlines, and computes credibility = (achieved + ½ partly) / judged. An analyst confirms every candidate, and a verdict needs evidence.
- Endpoints: `/api/companies[/{symbol}]`, `/prices`, `/behaviour`, `/technicals`, `/fundamentals`, `/events`, `/news`, `/transcripts`, `/report.md`, `/api/compare`, `/api/portfolios/{id}/behaviour`, `/api/commitments`, and `/api/research/upload` (CSV for financials, events, news and segments; dry run first).
- **Data:** nothing is fetched from the web. Research data comes from manual entry, CSV upload, or (later) EcoData. Every row has a `source`. The demo symbols STOCKA–C come with **fictional sample research** (`app/sample_research.py`, source `sample`, names ending "(sample)"), and every screen labels it.

## Phases 6-8: EcoData, Zerodha, launch readiness

**EcoData (Phase 6), built but not connected.** `app/ecodata.py` is a configurable client with no assumed EcoData endpoints. `POST /api/data-sources/ecodata/import` validates records like the CSV upload, saves all or none, and labels them `ecodata`. `GET /api/data-sources` reports the status. Connecting needs EcoData's API documentation, a key and licence terms: see [`docs/ecodata-integration.md`](docs/ecodata-integration.md).

**Zerodha (Phase 7), built and tested with mocked HTTP; never run on a real account.**
- Reads: `GET /api/portfolios/{id}/broker/positions|orders|margins`. Each response carries its source and the time it was read; under the mock broker they are empty and say so. Shown on the portfolio **Broker** tab.
- Live order tickets (`app/live.py`):
  1. A fund manager prepares one LIMIT/CNC/DAY ticket per line of an approved proposal. The proposal must not already have been sent as paper orders; paper and live exclude each other.
  2. A *different* person listed in `FMP_LIVE_AUTHORISED_USERS` confirms by typing the exact order phrase (e.g. `SELL 7 STOCKA AT 1320.00`).
  3. With `FMP_LIVE_ORDERS_ENABLED` off (default), confirmation is refused, recorded and audited; nothing is sent.
  4. When on, fresh pre-trade checks run (kill switch, hours, drift, caps, quantity, cash floor, Kite funds for buys). The ticket is committed as SENDING before `POST /orders/regular`, and Kite's order id is recorded.
- A timeout or 502/503/504 is **UNKNOWN**. The order is never re-sent; refresh (`GET /orders`) looks it up by tag.
- Kite routes and field names were checked against PRD §4 and Zerodha's official `pykiteconnect` client and `kiteconnect-mocks` samples.
- Tickets are shown on the proposal page and under Orders → Live tickets.

**Launch readiness (Phase 8).** `GET /api/admin/readiness` and the **Launch readiness** page compute a checklist from the running system:
- demo mode, secure cookies, encryption key, audit-chain integrity, database;
- Kite configuration, real-account validation (sign-off), live switch, SEBI/compliance (sign-off);
- order limits, reconciliation breaks, sync freshness;
- CA-verified tax rules, EcoData connection, leftover sample data.

The demo deployment is, correctly, "Not ready". Every response also carries security headers: `nosniff`, `DENY` framing, `no-referrer`, `no-store`, and HSTS behind HTTPS.

## Decisions and deviations

- **Cash floor is enforced in rebalancing.** The PRD's §3.3 example buys 33 B and leaves cash at
  4.11%, under its own 5% floor. This build buys 26 and says so. With a 0% floor it reproduces
  the PRD's 7 / 33 exactly (tested).
- **Withdrawal example:** STOCKC is also overweight in the PRD sample, so step 2 sells A12 and
  C4 (the PRD lists only A).
- **Simulators refuse to run without a price** for every held or targeted stock.
- **Average price is reconciled without charges**, because Kite's `average_price` excludes them.
- **Back-tests in mock mode use generated sample prices**, labelled "sample" everywhere; signing
  one off asks for a reason. Use real history (`FMP_BROKER=kite`) before relying on a rule.
- **Capital gains** are FIFO with an indicative long/short split (held > 365 days); a chartered
  accountant must confirm. Bonus shares are dated the ex-date.
- Money is `Decimal` / `NUMERIC(20,4)` end to end; the API sends amounts as strings.
- **Exchange holidays aren't modelled**: weekends only. Load the NSE holiday list yearly.

## Still assumed, pending the client (PRD §14)

Cash counts in weights; charges go into cost; one client = one Zerodha account = one portfolio;
one Kite Connect app serves all accounts (not confirmed by Zerodha); `collateral_quantity` is part
of `quantity` when computing free quantity; the 2% price-drift band, ₹5,00,000 per-order and
₹10,00,000 daily caps are placeholders (`FMP_LIMIT_BAND_PCT`, `FMP_PER_ORDER_CAP`, `FMP_DAILY_CAP`).

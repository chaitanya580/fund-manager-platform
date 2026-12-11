# Fund Manager Portfolio Platform

**New here or continuing in a new Claude session? Start with [`docs/HANDOFF.md`](docs/HANDOFF.md).**

Recommendation-first portfolio platform for an Indian investment manager, on Zerodha Kite Connect.
Built from the PRD & Architecture spec of 23 Nov 2026.

**No live orders.** Simulators and rules produce *proposals*. An approved proposal can only become
**paper** orders: the `orders` table has a database CHECK (`mode = 'paper'`) and there is no code
path to Kite's order endpoints. Going live needs a separate, reviewed change (PRD M13).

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
cd backend && .venv/bin/python -m pytest          # 152 tests, SQLite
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
| M13 Live orders | Deliberately not built |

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

Not done yet (Phases 6–8): the EcoData adapter (no API documentation or credentials yet), Zerodha positions/orders reads, and any live order path. Orders remain paper-only.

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

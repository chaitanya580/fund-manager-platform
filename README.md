# Fund Manager Portfolio Platform

Read-only, recommendation-first portfolio platform for an Indian investment manager, on Zerodha
Kite Connect. Built from the PRD & Architecture spec of 23 Nov 2026.

**No live orders.** There is no order endpoint anywhere in the code. Every simulator returns a
preview; nothing is saved or sent to a broker.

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
sign-in shows a key to add to an authenticator app (TOTP is required for every user), then asks
you to set your own password.

Tests: `cd backend && .venv/bin/python -m pytest` (39 tests).

## What's built (PRD milestones)

| PRD | Status |
| --- | --- |
| M1 Auth, roles, audit, admin | Done: email + password + TOTP (enrolled at first sign-in), lockout after 5 failures, 30-min idle / 12-h sessions, 4 roles with per-portfolio access, hash-chained audit log with a verify check, admin screens for users, access and portfolios |
| M2 Kite login and token store | Done, not yet tried against a real Kite app: login URL with anti-forgery state, `/session/token` exchange, token encrypted with Fernet, expiry at 06:00 IST, status card with "Log in to Zerodha" |
| M3 Sync | Partly: Kite `ltp` and `holdings` in the adapter; no scheduled sync job or holdings snapshot yet |
| M4 Ledger | Done: lots, FIFO and average cost side by side, never short, charges switch, cash from deposits and trades. Corporate actions not yet |
| M5 Dashboard | Done: firm overview, portfolio detail, allocation vs target with band flags, lot drill-down, versioned target editor, manual trade and cash entry |
| M7 Simulators | Rebalance (threshold) and profit booking P1–P4. Withdrawal, averaging down, partial sell and position sizing not yet |
| M6, M8–M12 | Not started (live ticks, rules and Fibonacci, proposals and approvals, paper OMS, reconciliation, reports) |

## Decisions and deviations

- **Cash floor is enforced in rebalancing.** The PRD's §3.3 example buys 33 B and leaves cash at
  4.11%, under its own 5% floor. This build cuts the buy to 26 shares and says so in the preview.
  With a 0% floor it reproduces the PRD's 7 / 33 exactly (tested).
- **Simulators refuse to run without live prices** for every held or targeted stock, instead of
  valuing at cost and proposing trades from wrong weights.
- **Mock prices** are the PRD's sample LTPs (STOCKA 1,320, STOCKB 450, STOCKC 2,160), so the demo
  reproduces the PRD's numbers. Set `FMP_BROKER=kite` to use Kite.
- Money is `Decimal` / `NUMERIC(20,4)` end to end; the API sends amounts as strings.
- SQLite with `create_all` for development. PostgreSQL works through `FMP_DATABASE_URL`, but
  migrations (Alembic) aren't set up yet.

## Still assumed, pending the client (PRD §14)

Cash counts in weights; charges go into cost; one client = one Zerodha account = one portfolio;
one Kite Connect app (`FMP_KITE_API_KEY`) serves all accounts, which Zerodha has not yet confirmed;
`collateral_quantity` is part of `quantity` when computing free quantity.

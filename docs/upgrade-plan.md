# Fund Manager Platform: management-feedback upgrade

Audit, gap analysis and plan for the IWS Finserv requirements (fund launch planned Jan–Feb 2027).
Each statement below is labelled as **[Verified]** (checked in code, a test or vendor documentation already cited in the PRD), **[Assumption]**, or **[Recommendation]**.

## 1. Existing feature inventory (audited December 2026)

| Area | What exists | State |
|---|---|---|
| Ledger | Trades, cash movements, FIFO tax lots plus average cost side by side, splits and bonuses (`domain/ledger.py`) | Working, tested |
| Valuation | Weights including cash, target vs current, deviation in percentage points, ±band flag (`domain/valuation.py`) | Working |
| Targets | Versioned target allocation, cash floor and target, rebalance band, single-stock limit | Working |
| Simulators | Rebalance, profit booking (P1–P4), withdrawal, partial sell, average down, risk-aware buy (`domain/tools.py`) | Working. Previews only |
| Proposals | Maker-checker approval, analyst review, client consent, expiry, audit trail, impact and risks | Working |
| Orders | Paper OMS with 11 pre-trade checks, idempotency key, kill switch, DB constraint `mode='paper'` | Paper only **[Verified]** |
| Zerodha | Login and token exchange, holdings, LTP, trades, daily candles (`broker/kite.py`) | Code and unit tests with mocked HTTP. **Never run against a real account** |
| Sync and reconciliation | Imports broker trades, compares holdings, records breaks that block new proposals | Working against the mock broker |
| Rules | Gain, drawdown, band and Fibonacci rules; back-tests with sign-off; alerts | Working on stored candles |
| Performance | Daily value rebuilt from the ledger and closes; TWR and overall return | Working. Closes are *sample* data under the mock broker |
| Reports | Holdings, trades and capital-gains (FIFO) CSV | Working |
| Security | scrypt passwords, mandatory TOTP, roles, hash-chained audit log, encrypted broker tokens | Working. Demo mode bypasses sign-in |

**Mocked or simulated today:** prices and candles (mock broker), order fills (paper), sync against Zerodha (mock only). Sectors are absent ("Unclassified"). Trading costs are not modelled. Tax is only a long/short split by quantity; no rates are applied.

## 2. Gap analysis against management's requirements

| Req | Requirement | Gap | Data needed |
|---|---|---|---|
| A | Portfolio upload | Trades are entered one at a time; no bulk upload | CSV in the platform's trade format |
| A | Overweight/underweight, drift vs original allocation | Deviation exists but is not labelled; no "original allocation" baseline | Target version 1, or a chosen baseline |
| A | Buy/sell % for one or many holdings | Missing | — |
| A | Allocation updates after confirmed trades | Real ledger updates via sync or manual entry; paper fills update the paper book | — |
| B | Zerodha positions and orders, order preparation, confirmed execution | Positions and orders are not fetched; live placement is not built | Kite Connect app keys, a test account |
| C | Behavioural analytics | Missing | Daily OHLCV (have), corporate events, news, expectations |
| D | Conference-call intelligence | Missing | Transcripts (text). Audio/video needs a speech-to-text service |
| E | News intelligence and research reports | Missing | A news feed (EcoData or vendor) |
| F | Business-model comparison | Missing | Company profiles and segment revenue |
| G | Fundamentals, valuation, technicals | Only price-based rules | Financial statements, shares outstanding |
| H | Tax estimate before selling, tax-aware scenarios | Only a long/short quantity split | Tax rules (rates, exemption, holding period), verified by a CA |
| §3 | EcoData integration | **No EcoData code, API documentation or credentials were available in this workspace.** | EcoData API spec, base URL, keys, licensing terms |

## 3. Priority matrix

| Priority | Item | Value to management | Effort | Blocked by |
|---|---|---|---|---|
| P0 | Behavioural analytics (C) | Explicit first analytics priority | M | Events and news data (manual/CSV now, EcoData later) |
| P0 | Allocation drift, % trades, tax-aware profit booking (A, H) | Daily use by the fund manager | M | CA sign-off on tax rules |
| P1 | Conference-call commitments (D) | Differentiator | M | Transcript supply |
| P1 | Fundamentals, valuation, technicals, comparisons (F, G) | Research depth | M | Financial statements (EcoData) |
| P1 | Zerodha positions/orders read; live order path behind a switch (B) | Needed before launch | M | Kite app keys, test account, compliance approval |
| P2 | News intelligence and research reports (E) | Research depth | S–M | News source |
| P2 | EcoData adapter (§3) | Single data source | S (adapter), M (mapping) | EcoData API documentation |
| P3 | Audio/video transcript analysis | Convenience | M | Licensed speech-to-text; permission to process recordings |

## 4. Implementation plan

1. **Research data layer.** New tables for companies, segment revenue, financial statements, corporate events (dividends, results, news-driven events with *expected* vs *actual* values), news, transcripts, commitments and versioned tax rules. Data arrives three ways:
   - (a) manual entry or CSV upload in the platform;
   - (b) an EcoData adapter when its API is known;
   - (c) a clearly labelled **sample (fictional)** dataset for the demo companies STOCKA–C.

   Every row carries a `source` so the screen can say where a number came from.
2. **Analytics as pure, tested functions.** All of these are deterministic and explainable, with no black-box scores:
   - `domain/behaviour.py`: volume shocks, event studies, sentiment, expectation surprises, regime changes.
   - `domain/technical.py`: SMA/EMA, RSI, MACD, volatility, drawdown, returns.
   - `domain/fundamentals.py`: valuation ratios, growth, margins.
   - `domain/transcripts.py`: forward-looking statement and commitment extraction.
   - `domain/tax.py`: STCG/LTCG under configurable rules.
3. **AI summaries are optional.** When `FMP_ANTHROPIC_API_KEY` is set, transcript and research summaries can use Claude. Without it, the rule-based extraction runs alone. AI output is labelled as AI-generated and needs human review.
4. **Zerodha.**
   - Add positions and orders reads; these endpoints are listed in the PRD's Kite section **[Verified]**.
   - Live order placement (`POST /orders/regular`, LIMIT/CNC/DAY, tag) is built behind `FMP_LIVE_ORDERS_ENABLED` (default **off**).
   - Live sending requires an approved proposal (maker ≠ checker), a fresh pre-trade check, and a separate typed confirmation by an authorised fund manager.
   - It must not be enabled until it has been validated against a real Zerodha account with compliance sign-off. That validation has **not** been done.
5. **EcoData.** A `DataSource` interface with `manual`, `sample` and `ecodata` implementations. The EcoData client reads `FMP_ECODATA_URL` / `FMP_ECODATA_KEY`. Its endpoint mapping is a placeholder that must be filled in from EcoData's API documentation; the status screen shows "not connected" until then.

## 5. Database and API changes

**New tables (Alembic revision `b7e1research01`):**
- `companies`, `company_segments`, `financials`
- `corporate_events`, `news_items`
- `transcripts`, `commitments`
- `tax_rules`

`orders.mode` stays `'paper'` in this revision. Allowing `'live'` is a separate migration, to be applied only when live trading is approved.

**New APIs** (all read endpoints follow portfolio access rules; writes are fund-manager or analyst only):
- `GET/PUT /api/companies/{symbol}`, `GET /api/companies` — profile and segments
- `POST /api/research/upload/{kind}` — CSV upload for financials, events, news, segments
- `GET /api/companies/{symbol}/fundamentals`, `/technicals`, `/behaviour`, `/news`, `/report.md`
- `GET /api/compare?symbols=A,B` — business-model and metric comparison
- `GET /api/portfolios/{id}/behaviour` — portfolio-level behavioural dashboard
- `POST /api/companies/{symbol}/transcripts`, `GET /api/transcripts/{id}`, `GET/POST/PUT /api/commitments`
- `GET/POST /api/tax-rules`; `GET /api/portfolios/{id}/tax?symbol=&qty=` — tax estimate; tax scenarios added to the profit-booking preview
- New simulator kind `percent_trade` (buy/sell % of holding or % of portfolio, for one or many holdings)
- `GET /api/portfolios/{id}/broker/positions`, `/broker/orders`
- `GET /api/data-sources` — status of the manual, sample and EcoData sources

## 6. Open decisions for management

- **EcoData:** API documentation, credentials, and whether the platform may cache EcoData data (licensing).
- **Tax:** a CA must verify the default rules: STCG 20% (s.111A), LTCG 12.5% above ₹1.25 lakh per FY (s.112A), long-term after 12 months, 4% cess, surcharge not modelled. These rates were in force from 23 July 2024 as far as this build knows; they are editable and versioned. Grandfathering for pre-2018 purchases is not modelled.
- **Transcripts and news:** source and licence (EcoData, a vendor, or company IR sites).
- **Live trading:** compliance approval, the authorised-signatory list, and a test account for validation.

## 7. Status (12 Dec 2026)

| Phase | Status |
|---|---|
| 1 Audit and gap analysis | Done (this document) |
| 2 Allocation, % trades, tax-aware profit booking, CSV trade import | Done, tested. Tax defaults UNVERIFIED until a CA signs them off |
| 3 Behavioural analytics | Done, tested. Runs on stored data; demo uses labelled sample data |
| 4 Conference calls and commitments | Done (rule-based extraction plus analyst review). No AI summaries; audio/video stored as links with a pasted transcript |
| 5 Research, news, valuation, technicals, comparison, report | Done. News and transcripts are entered or uploaded; no external feed |
| 6 EcoData integration | Connector, import and status built and tested against a fake server. **Not connected**: needs EcoData's API documentation, credentials and licence terms (`docs/ecodata-integration.md`) |
| 7 Zerodha reads and live execution | Positions/orders/funds reads and guarded live tickets built, tested with mocked HTTP. **Live sending off by default; never run against a real account.** Validation (PRD Gate 2) and compliance sign-off outstanding |
| 8 Hardening, production readiness | Launch-readiness checklist, start-up guards, security headers; 180 backend tests, build, end-to-end and responsive checks pass. Not deployed (owner's instruction) |

**Still needed from people, not code:** EcoData API access; a Kite Connect app and staging account; a chartered accountant to verify tax rules; SEBI/compliance sign-off; the firm's real order limits.

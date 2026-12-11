# Fund Manager Portfolio Platform — PRD & Architecture

Nov 23, 2026 · @Chaitu

## Summary

Build a read-only, recommendation-first portfolio platform on Kite Connect; add trading only as human-approved order tickets after paper trading and a compliance sign-off. Kite Connect supplies the holdings, positions, quotes, streaming, historical candles and order APIs this needs, for ₹500 per month per app. Since April 2026, Zerodha has required orders sent through the API to come from a static IP registered on the developer account. The biggest open question is regulatory: managing and trading other people's money in India needs the right SEBI registration, so that must be settled before any client-facing trading feature ships.

**Scope.** A standalone web platform for one investment-management business. It tracks many portfolios, reads live data from Zerodha, computes allocation and P&L, proposes profit booking and rebalancing, and, from a later phase, places orders only after a person approves them.

**Out of scope for the MVP.** Automatic live execution, F&O and commodity trading, brokers other than Zerodha, tax filing, client onboarding/KYC.

**How to read this doc.** Every claim carries one of four labels:

| Label | Meaning |
| --- | --- |
| **\[Verified\]** | Read on an official or primary page on 23 Nov 2026; the source is linked in Sources |
| **\[Secondary\]** | Read on a Zerodha staff forum post, not the regulator's own text |
| **\[Assumption\]** | Our working guess; needs the client's confirmation |
| **\[Recommendation\]** | Our proposal |

## 1. Functional specification

The platform has ten modules; the MVP ships the first six read-only, and order execution waits for Phase 3. Priorities: **P0** = MVP, **P1** = Phase 2, **P2** = later.

| ID | Module | Requirement | Priority |
| --- | --- | --- | --- |
| F1 | Identity & access | Email + password + TOTP login; roles: Admin, Fund Manager, Analyst, Client (read-only); every action audited | P0 |
| F2 | Broker connections | Link one Zerodha account per client via Kite login; store access token encrypted; show token status (valid until 6 AM next day) and prompt a daily re-login | P0 |
| F3 | Portfolio registry | Create portfolios, each tied to one broker account; a broker account may be split into several *model* portfolios by tagging holdings (Assumption: confirm with client) | P0 |
| F4 | Holdings & P&L | Daily and on-demand sync of holdings, positions, trades; compute invested value, market value, unrealised and realised P&L (FIFO), day change | P0 |
| F5 | Target allocation | Set target weight per stock or sector per portfolio, with a tolerance band; show current weight and deviation | P0 |
| F6 | Recommendation engine | Rules for profit booking, target withdrawal, rebalancing, averaging down, partial sell, risk-aware buy (section 3); output a *proposal*, never an order | P0 |
| F7 | Trigger engine | Optional price triggers: % gain, % drawdown, Fibonacci retracement levels (section 5); trigger raises a proposal and an alert | P1 |
| F8 | Approval & order tickets | Proposal → Analyst review → Fund Manager approval (two people) → order ticket; pre-trade risk checks; paper mode first | P1 (paper) / P2 (live) |
| F9 | Reconciliation & reporting | End-of-day match of platform book vs broker holdings/trades; client statements (PDF); performance (XIRR, TWR) | P1 |
| F10 | Alerts & audit | Email/WhatsApp alerts for triggers, token expiry, reconciliation breaks; immutable audit log | P0 (audit) / P1 (alerts) |

**Non-functional requirements \[Recommendation\]**

- All money in `NUMERIC(20,4)` paise-safe decimals, never floats.
- Market-hours dashboard refresh within 2 seconds of a tick; P&L recompute within 5 seconds.
- 99.5% uptime during 9:00–15:45 IST trading days.
- Data hosted in India (AWS Mumbai or equivalent).
- Every number on screen traceable to its source sync and calculation version.

## 2. Core portfolio concepts, worked

One sample portfolio of ₹3,50,000 runs through every example in this doc. Stock names are placeholders; prices are illustrative.

**Lots bought (the trade history)**

| Stock | Lot | Date | Qty | Buy price (₹) | Cost (₹) |
| --- | --- | --- | --- | --- | --- |
| A | 1 | Jan 2026 | 50 | 1,000 | 50,000 |
| A | 2 | Apr 2026 | 50 | 1,200 | 60,000 |
| B | 1 | Feb 2026 | 200 | 500 | 1,00,000 |
| C | 1 | Mar 2026 | 50 | 1,800 | 90,000 |

**Holdings today (LTP = last traded price)**

| Stock | Qty | Avg buy price (₹) | Investment cost (₹) | LTP (₹) | Market value (₹) | Unrealised P&L (₹) | Unrealised % | Current weight | Target weight | Deviation (pp) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | 100 | 1,100 | 1,10,000 | 1,320 | 1,32,000 | +22,000 | +20.0% | 37.71% | 35% | +2.71 |
| B | 200 | 500 | 1,00,000 | 450 | 90,000 | −10,000 | −10.0% | 25.71% | 30% | −4.29 |
| C | 50 | 1,800 | 90,000 | 2,160 | 1,08,000 | +18,000 | +20.0% | 30.86% | 30% | +0.86 |
| Cash | — | — | 20,000 | — | 20,000 | — | — | 5.71% | 5% | +0.71 |
| **Total** |  |  | **3,20,000** |  | **3,50,000** | **+30,000** | **+10.0%** on ₹3,00,000 equity cost | 100% | 100% |  |

**Definitions and formulas**

- **Quantity**: shares held. Kite's holdings include `quantity` plus `t1_quantity` (bought, not yet settled) \[Verified\]. The platform must add both, or the weights will be wrong the day after a buy.
- **Average buy price**: total cost ÷ quantity. A = (50,000 + 60,000) ÷ 100 = ₹1,100. Kite returns this as `average_price` \[Verified\]; the platform recomputes its own from trades to support FIFO.
- **Investment cost**: quantity × average buy price (we suggest including brokerage and charges; client to confirm).
- **Current market value**: quantity × LTP.
- **Unrealised P&L**: market value − investment cost, on shares still held.
- **Realised P&L**: profit locked in by a sale (worked below).
- **Current allocation (weight)**: market value ÷ total portfolio value, with cash counted (Assumption: confirm whether cash counts).
- **Allocation deviation**: current weight − target weight, in percentage points (pp). A relative view is also useful: A is 2.71 ÷ 35 = 7.8% over target.

```latex
\text{weight}_i = \frac{q_i \, P_i}{\sum_j q_j P_j + \text{cash}} \qquad \text{deviation}_i = \text{weight}_i - \text{target}_i
```

**Realised P&L: the cost method changes the answer.** Sell 20 shares of A at ₹1,320:

| Method | Cost of 20 shares sold (₹) | Realised P&L (₹) | Remaining 80 shares' cost (₹) |
| --- | --- | --- | --- |
| Average cost (how Kite shows `average_price`) | 20 × 1,100 = 22,000 | +4,400 | 88,000 (avg stays 1,100) |
| FIFO (oldest lot first) | 20 × 1,000 = 20,000 | +6,400 | 90,000 (avg becomes 1,125) |

Indian capital-gains reporting for demat shares is generally done FIFO; a chartered accountant must confirm. \[Recommendation\] Store every lot, compute both, show average cost in the dashboard and FIFO in tax reports. Kite's holdings do not return a realised P&L field \[Verified\]; positions return `realised` for the day only. Realised P&L therefore has to be built from the platform's own trade ledger.

## 3. Algorithms and their possible meanings

"Book profits proportionately" has at least four valid meanings that sell very different amounts; the client must pick one before any of this is coded. Every algorithm below outputs a *proposal* (list of sell/buy lines with quantities, reasons and expected P&L), never an order. All use the section 2 portfolio, whole shares only, charges ignored.

### 3.1 Proportional profit booking: four interpretations

Goal used for the comparison: "take ₹10,000 out of profits". Gainers are A (+₹22,000) and C (+₹18,000).

| # | Interpretation | Rule | A | C | Cash raised (₹) | Profit realised (₹) |
| --- | --- | --- | --- | --- | --- | --- |
| P1 | Realise ₹10k of *profit*, split by each stock's share of total gains | A 55%, C 45% of ₹10k; shares = profit ÷ gain per share | 25 sh (₹220 gain each) | 12 sh (₹360 each) | 58,920 | 9,820 |
| P2 | Raise ₹10k of *cash*, split by gainers' market value | A 132/240 = 55%, C 45% | 4 sh | 2 sh | 9,600 | 1,600 |
| P3 | "Sell the gain, keep the principal" per stock | sell shares worth the unrealised gain | 16 sh | 8 sh | 38,400 | 6,400 |
| P4 | Same % of every holding (pro-rata trim) | trim each stock by 10k ÷ 3.3L = 3.03% | 3 sh | 1 sh (+ 6 sh of B at a loss) | 8,820 | 720 net |

P1 realises the stated profit but sells almost six times as much stock; P2 raises the stated cash but books little profit. P3 leaves each position worth about its cost (A: 84 sh × 1,320 = ₹1,10,880 vs ₹1,10,000 cost).

**Pseudocode (P1, recommended default if the client means "profit")**

```
gainers = holdings where unrealised_pnl > 0 and not locked
total_gain = sum(g.unrealised_pnl)
for g in gainers:
    share = g.unrealised_pnl / total_gain
    gain_per_share = g.ltp - g.cost_basis_per_share(method)
    qty = floor(target_profit * share / gain_per_share)
    qty = min(qty, g.free_quantity)          # exclude t1, pledged, used
    emit SELL(g, qty, reason="proportional profit booking")
redistribute any rounding shortfall to the largest gainer
```

### 3.2 Target profit withdrawal

The client asks for a fixed cash amount (say ₹25,000 a month). Proposed order of sourcing:

1. Free cash above the cash floor (cash 20,000 − floor 5% × 3.5L = ₹2,500).
2. Sell from overweight stocks first, down to target (A is ₹9,500 over → 7 sh = ₹9,240).
3. Remaining ₹13,260 by the chosen profit-booking rule (P1–P4).
4. Tax preference: lots held > 12 months (long-term) before short-term; never sell a lot that turns long-term within N days (client sets N).
5. Stop if the withdrawal would push any stock over its max weight or cash under its floor; flag for manual decision.

### 3.3 Rebalancing

Three trigger styles: **calendar** (e.g. quarterly), **threshold** (any stock ± X pp from target), **hybrid** (check on a calendar, trade only outside the band). With a ±2 pp band:

| Stock | Target value (₹) | Current (₹) | Gap (₹) | Outside band? | Proposal |
| --- | --- | --- | --- | --- | --- |
| A | 1,22,500 | 1,32,000 | −9,500 | Yes (+2.71 pp) | Sell 7 sh = ₹9,240 |
| B | 1,05,000 | 90,000 | +15,000 | Yes (−4.29 pp) | Buy 33 sh = ₹14,850 |
| C | 1,05,000 | 1,08,000 | −3,000 | No (+0.86 pp) | Hold |
| Cash | 17,500 | 20,000 | −2,500 | No | Ends at ₹14,390 (4.11%) |

Rules to make explicit: sells settle before buys can use the money (Zerodha credits sale proceeds for same-day buying, but confirm); whole shares leave a residual; skip trades below a minimum ticket (e.g. ₹5,000) so charges do not eat the benefit.

### 3.4 Averaging down

Buying more of a falling stock lowers the average but raises concentration in a loser, so it needs hard limits. Buying 33 sh of B at ₹450: new average = (1,00,000 + 14,850) ÷ 233 = ₹492.92.

Proposed guard rails (client to set values): analyst marks the thesis "intact"; fixed tranche levels (e.g. −10%, −20%); at most N adds per stock; post-buy weight ≤ max weight; optional trend filter (no add while price is below its 200-day average).

### 3.5 Partial selling (scale-out)

Sell a fixed fraction at preset gain levels, e.g. 25% at +20%, 25% at +35%, hold the rest with a trailing stop. A sits at +20%, so the rule proposes 25 sh of 100. Alternative meanings to confirm: fraction of *quantity* vs fraction of *value*; levels measured from average cost vs from the last sale.

### 3.6 Risk-aware buying (position sizing)

Buy quantity = the smallest of four caps:

```latex
q = \min\left(\frac{\text{target gap}}{P},\; \frac{\text{risk budget}}{P - \text{stop}},\; \frac{\text{cash} - \text{floor}}{P},\; \text{liquidity cap}\right)
```

Example for B at ₹450, stop ₹405, risk budget 1% of 3.5L = ₹3,500: target gap 33 sh, risk cap 77 sh, cash cap (2,500 ÷ 450) = 5 sh before any sells, liquidity cap (e.g. ≤ 5% of 20-day average volume) not binding. Result: 5 sh now, or 33 sh if the A sale proceeds are counted. Sector caps and a per-portfolio max-stocks rule apply on top.

## 4. Zerodha Kite Connect integration plan

Kite Connect v3 covers every read the MVP needs and the order flow for later phases; the constraints that shape the design are the daily login, a static IP for orders, and per-key rate limits. Facts below are \[Verified\] from the official docs unless marked; endpoint paths are quoted exactly as documented.

### 4.1 Authentication \[Verified\]

1. Redirect the user to `https://kite.zerodha.com/connect/login?v=3&api_key=xxx` (optional `redirect_params` echoed back).
2. Zerodha redirects to the app's registered URL with a `request_token`, valid only "a few minutes".
3. Backend POSTs `/session/token` with `api_key`, `request_token`, `checksum` = SHA-256(api\_key + request\_token + api\_secret).
4. Response holds `access_token` (plus `public_token`, user profile). Sign later calls with header `Authorization: token api_key:access_token`.
5. The token expires at 6 AM the next day (stated as a regulatory requirement), or earlier on API logout or a master logout from Kite web. `refresh_token` is only for "certain approved platforms".
6. Logout: `DELETE /session/token`.

The account needs 2FA TOTP on. API endpoints are not CORS-enabled and `api_secret` must stay server-side, so every call goes through our backend.

**Design consequence:** each linked client (or the fund manager on their behalf, if permitted) logs in once per trading day. The platform cannot store Zerodha passwords or TOTP seeds to automate that; doing so would breach the security rules in section 6 and likely Zerodha's terms.

### 4.2 Endpoints the platform will use \[Verified\]

| Need | Endpoint | Notes |
| --- | --- | --- |
| Profile | `GET /user/profile` | user id, enabled exchanges/products |
| Funds | `GET /user/margins`, `GET /user/margins/:segment` | cash and collateral for buy sizing |
| Holdings | `GET /portfolio/holdings` | `quantity`, `t1_quantity`, `used_quantity`, `average_price`, `last_price`, `close_price`, `pnl`, `day_change`, `isin`, `collateral_quantity`; no realised P&L field |
| Positions | `GET /portfolio/positions` | `net` and `day`; includes `realised`, `unrealised`, `m2m` |
| Instrument master | `GET /instruments`, `/instruments/:exchange` | gzipped CSV, built once a day; fetch around 08:30 |
| Quotes | `GET /quote` (500 instruments), `/quote/ohlc` and `/quote/ltp` (1,000 each) | key format `NSE:INFY` |
| Historical candles | `GET /instruments/historical/:instrument_token/:interval` | intervals `minute`, `3minute`, `5minute`, `10minute`, `15minute`, `30minute`, `60minute`, `day`; max days per request not stated on the page |
| Orders | `POST /orders/:variety`, `PUT` and `DELETE /orders/:variety/:order_id`, `GET /orders`, `GET /orders/:order_id`, `GET /trades`, `GET /orders/:order_id/trades` | varieties `regular`, `amo`, `co`, `iceberg`, `auction` |
| Pre-trade checks | `POST /margins/orders`, `/margins/basket`, `/charges/orders` | margin and itemised charges before approval |
| GTT | `POST/GET /gtt/triggers`, `GET/PUT/DELETE /gtt/triggers/:id` | `single` and `two-leg` (OCO); LIMIT orders |

Order parameters: `order_type` MARKET, LIMIT, SL, SL-M; `product` CNC (delivery), MIS, NRML, MTF; `validity` DAY, IOC, TTL; `tag` up to 20 alphanumeric characters, which we use as our idempotency reference; `market_protection` 1–100% or −1 (automatic). A successful API response does not mean the order executed.

### 4.3 Streaming and order updates \[Verified\]

- WebSocket `wss://ws.kite.trade?api_key=xxx&access_token=xxxx`; up to 3,000 instruments per connection, up to 3 connections per api\_key.
- Modes: `ltp` (8 bytes), `quote` (44 bytes), `full` (184 bytes, with 5-level depth). Ticks are binary; prices in paise (÷100).
- Order updates arrive on the same socket as text JSON `{"type":"order","data":{...}}`, or as HTTP postbacks to a registered `postback_url` with statuses COMPLETE, REJECTED, CANCELLED, UPDATE. Postbacks cover only orders placed with our own api\_key and work even when the user is logged out. Verify the postback checksum (the docs give two slightly different formulas; test which one Zerodha actually sends).

### 4.4 Limits \[Verified\]

| Limit | Value |
| --- | --- |
| Quote endpoints | 1 request/second |
| Historical candles | 3 requests/second |
| Order placement | 10 requests/second; 400 orders/minute; 5,000 orders/day per user or API key |
| Other endpoints | 10 requests/second |
| Modifications | 25 per order, then cancel and re-place |
| Auto-slice | max 10 slices per order |
| Iceberg | 2–50 legs |
| Token expiry | 6 AM next day |

### 4.5 Static IP, market protection and the 2026 rules \[Secondary\]

Zerodha staff posts on the Kite developer forum (March–April 2026) state that, from 1 April 2026:

- All API order requests from an IP not registered under "IP Whitelist" on the developer profile are rejected, at any order frequency. Only order endpoints are checked (a forum reply, author role unclear, says GTT calls are not).
- One IP applies across all apps on the account; NSE allows one backup IP. IP sharing is allowed only between family members (spouse, dependent children, dependent parents).
- Strict 10 orders/second; above that the strategy must be registered with the exchange.
- Market and SL-M orders must carry non-zero market protection.

**Design consequence:** order placement runs from a dedicated egress with a fixed IP (e.g. a NAT gateway with an Elastic IP), plus one backup. If one platform sends orders for many unrelated clients, whether one IP may serve them all is an open question (section 10).

### 4.6 Pricing and multi-client set-up

&#91;Verified\] The Zerodha API page lists **Personal** (free: orders, GTT, alerts, portfolio, margins) and **Connect** (₹500/month: full APIs with WebSocket streaming and historical candles). The page does not say whether Personal includes live quotes; we assume it does not.

&#91;Not verified\] Whether one Connect app (one api\_key) may be used by many different Zerodha clients, and whether Zerodha must approve the business as a platform, is not stated on the pages read. Ask Zerodha's Kite Connect team in writing before building. Options: (a) one app per client, each paying ₹500/month, (b) one business app approved for multi-user use, (c) a different integration path offered by Zerodha to registered entities.

&#91;Recommendation\] Use the official `pykiteconnect` (Python) client library, wrap it in our own Broker Adapter interface so a second broker can be added later, and keep a recorded-response mock of Kite for tests.

## 5. Fibonacci retracement as an optional trigger engine

Fibonacci retracement can be a configurable alert source that raises proposals, never orders; how the client wants to use it is unknown, so we build it as one pluggable trigger type and ask. It is a charting convention, not a proven edge: we found no source we can cite here showing it predicts Indian equity prices, so any rule must be back-tested on the client's own universe before it is switched on.

**What it is.** After a price swing from a low L to a high H, traders watch fixed fractions of the move as possible pull-back levels. In an up-swing:

```latex
\text{Level}(r) = H - (H - L) \times r, \qquad r \in \{0.236,\ 0.382,\ 0.5,\ 0.618,\ 0.786\}
```

(0.5 is not a Fibonacci ratio but is conventionally included.) Extensions above H use r = 1.272 and 1.618: Level = L + (H − L) × r.

**Example, stock A** with swing low ₹1,000 and swing high ₹1,400 (range ₹400):

| Ratio | Retracement level (₹) | Possible use (client to choose) |
| --- | --- | --- |
| 23.6% | 1,305.60 | shallow pull-back: no action |
| 38.2% | 1,247.20 | start of "buy zone" alert |
| 50% | 1,200.00 | buy zone |
| 61.8% | 1,152.80 | end of buy zone |
| 78.6% | 1,085.60 | invalidation: swing considered broken |
| 127.2% ext. | 1,508.80 | profit-booking alert |
| 161.8% ext. | 1,647.20 | second profit-booking alert |

**Possible client intents (do not assume one)**

1. **Entry timing**: only propose new buys or averaging-down when price is inside a retracement zone of a confirmed up-swing.
2. **Profit booking**: propose partial sells at extension levels.
3. **Risk exit**: propose an exit when price closes below the 78.6% level.
4. **Display only**: draw levels on charts for the analyst; no triggers.

**Engine design \[Recommendation\]**

- **Swing selection** decides everything. Offer three methods: analyst picks L and H by hand (default, auditable); zig-zag with a % reversal threshold; N-bar pivot high/low. Store the chosen L, H, dates and method with every trigger.
- **Data**: daily candles from the Kite historical endpoint, cached in our database; intraday ticks only for display.
- **Confirmation**: fire on a daily *close* in the zone, not an intraday touch, plus a cooldown (e.g. 5 sessions) to avoid repeats.
- **Output**: an alert plus a draft proposal routed through the normal approval flow and risk checks.
- **Back-test harness**: replay historical candles through the same rule code; report hit rate, average forward return and drawdown versus a buy-and-hold baseline. No rule goes live without a back-test report signed off by the fund manager.

## 6. System architecture

A modular monolith (one FastAPI codebase, one PostgreSQL database) with separate worker processes is enough for tens of portfolios and hundreds of holdings; split into services only when load proves it. \[Recommendation\]

```
All Zerodha traffic goes through backend workers; orders leave from one static IP

            [ Web app · Next.js ]  (Admin, fund manager, analyst, client)
                     | HTTPS
[ Backend API · FastAPI: Auth & RBAC | Portfolio & P&L | Rules engine | Approvals & OMS ]
                     | read / write, enqueue jobs
[ PostgreSQL (ledger) | Redis (queue, tick cache) | Object storage (reports) | Audit log (append-only) ]
                     ^ write snapshots, take jobs
[ Workers · Celery: Broker sync | Tick streamer | Scheduler | ORDER SENDER (static IP egress) ]
                     | REST, WebSocket, postbacks
[ Zerodha Kite Connect (external) ]
```

The browser only talks to our API. Workers own every call to Zerodha, and only the order sender, on a fixed-IP egress, may call order endpoints.

**Components**

- **Frontend**: Next.js (React, TypeScript) dashboard; server-sent events or a WebSocket from our API for live prices.
- **Backend API**: FastAPI; domain modules for auth, portfolios, P&L, rules, approvals, orders, reports. Pydantic schemas double as the API contract (OpenAPI).
- **Broker adapter**: one interface (`get_holdings`, `get_positions`, `get_trades`, `place_order`, `stream_ticks`) with a Kite implementation and a mock for tests and paper trading.
- **Data**: PostgreSQL for everything transactional; TimescaleDB extension (optional) for candles; Redis for the job queue and the latest-tick cache; S3-compatible storage for PDFs.

**Background jobs**

| Job | Schedule (IST) | Does |
| --- | --- | --- |
| Instrument master | 08:30 daily | download `/instruments`, upsert tokens, flag symbol changes |
| Token check | 08:45 daily | list accounts with no valid token; alert client to log in |
| Holdings/positions sync | 09:20, then every 15 min, plus on demand | snapshot to `holding_snapshots` |
| Tick streamer | 09:15–15:30 | subscribe all held instruments in `quote` mode; update cache |
| Rule evaluation | every 5 min in market hours, and 15:35 | evaluate triggers, create proposals and alerts |
| Order status | on each postback/WebSocket update; poll fallback every 30 s | update order state machine |
| End-of-day reconciliation | 16:30 | compare our ledger vs Kite holdings and trades; open breaks |
| Candle back-fill | 18:00 | daily candles for all instruments held or watched |
| Corporate actions | 18:30 | apply splits, bonuses, dividends (source to be decided) |

**Security \[Recommendation\]**

- Kite `api_secret` and access tokens in a secrets manager / KMS-encrypted columns; never in logs, never sent to the browser.
- Never store client Zerodha passwords or TOTP seeds.
- TOTP mandatory for all staff; session timeout 30 min; IP allow-list for admin.
- Row-level authorisation: every query filtered by the user's allowed portfolios.
- Postback endpoint verifies the SHA-256 checksum and rejects unknown order ids.
- TLS everywhere; database encrypted at rest; daily backups with a tested restore.
- Penetration test before any live-order release.

**Audit log**: append-only table, each row holding actor, action, entity, before/after JSON, IP, timestamp and a hash of the previous row (tamper-evident chain). Database role used by the app has INSERT only on it.

## 7. Database schema

Twenty-eight PostgreSQL tables in eight groups; the trade ledger (`trades` + `tax_lots`) is the source of truth for P&L, and broker snapshots are only used to check it. All ids are UUIDs, all money `NUMERIC(20,4)`, all times `TIMESTAMPTZ`, and every table has `created_at`, `updated_at`.

| Group | Table | Key columns | Relationships |
| --- | --- | --- | --- |
| Identity | `users` | email, name, totp\_secret\_enc, status |  |
| Identity | `roles`, `user_roles` | role (admin, fund\_manager, analyst, client) | user ↔ role many-to-many |
| Identity | `portfolio_access` | user\_id, portfolio\_id, permission (view, propose, approve) | per-portfolio rights |
| Clients | `clients` | name, PAN (encrypted), risk\_profile, mandate\_doc\_url | 1 client → many broker accounts |
| Clients | `broker_accounts` | client\_id, broker (`zerodha`), broker\_user\_id, api\_app\_id, status |  |
| Clients | `broker_sessions` | broker\_account\_id, access\_token\_enc, valid\_until, login\_at | 1 account → many sessions (one live) |
| Portfolios | `portfolios` | client\_id, broker\_account\_id, name, base\_ccy, cash\_floor\_pct, rebalance\_band\_pp, strategy |  |
| Portfolios | `instruments` | instrument\_token, exchange, tradingsymbol, isin, lot\_size, tick\_size, sector | refreshed daily from `/instruments` |
| Portfolios | `target_allocations` | portfolio\_id, instrument\_id or sector, target\_pct, min\_pct, max\_pct, effective\_from | versioned, never overwritten |
| Portfolios | `holding_snapshots` | portfolio\_id, instrument\_id, qty, t1\_qty, avg\_price, ltp, taken\_at, source | from Kite sync |
| Ledger | `trades` | portfolio\_id, instrument\_id, side, qty, price, charges, trade\_time, broker\_trade\_id (unique), order\_id |  |
| Ledger | `tax_lots` | trade\_id, open\_qty, cost\_per\_share, opened\_at, closed\_at | lots consumed FIFO by sells |
| Ledger | `lot_matches` | sell\_trade\_id, lot\_id, qty, realised\_pnl, holding\_days | realised P&L per lot |
| Ledger | `cash_movements` | portfolio\_id, type (deposit, withdrawal, dividend, charge), amount, date |  |
| Ledger | `corporate_actions` | instrument\_id, type, ratio, ex\_date, applied\_at | adjusts lots |
| Market data | `candles` | instrument\_id, interval, ts, o, h, l, c, v | Timescale hypertable (optional) |
| Decisions | `rules` | portfolio\_id, type (profit\_booking, rebalance, fib, …), params JSONB, version, enabled |  |
| Decisions | `triggers` | rule\_id, instrument\_id, fired\_at, inputs JSONB | rule → many triggers |
| Decisions | `proposals` | portfolio\_id, trigger\_id, status, created\_by, rationale, expected\_pnl, expires\_at |  |
| Decisions | `proposal_lines` | proposal\_id, instrument\_id, side, qty, limit\_price, risk\_check JSONB |  |
| Decisions | `approvals` | proposal\_id, approver\_id, decision, comment, decided\_at | two needed; approver ≠ creator |
| Execution | `orders` | proposal\_line\_id, idempotency\_key (unique), broker\_order\_id, tag, status, mode (paper, live), attempts |  |
| Execution | `order_events` | order\_id, status, payload JSONB, received\_at, source (postback, ws, poll) |  |
| Ops | `reconciliation_runs`, `reconciliation_breaks` | run date; break type, expected, actual, resolved\_by |  |
| Ops | `alerts`, `audit_log` | channel, recipient, status; actor, action, entity, before, after, prev\_hash | audit is append-only |

**Core DDL excerpt**

```sql
CREATE TABLE orders (
  id                uuid PRIMARY KEY,
  proposal_line_id  uuid NOT NULL REFERENCES proposal_lines(id),
  idempotency_key   text NOT NULL UNIQUE,      -- hash(proposal_line_id, attempt_group)
  kite_tag          varchar(20) NOT NULL,      -- Kite tag max 20 chars
  broker_order_id   text UNIQUE,
  mode              text NOT NULL CHECK (mode IN ('paper','live')),
  status            text NOT NULL,             -- state machine, section 9
  qty               integer NOT NULL CHECK (qty > 0),
  limit_price       numeric(20,4),
  created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE tax_lots (
  id              uuid PRIMARY KEY,
  portfolio_id    uuid NOT NULL REFERENCES portfolios(id),
  instrument_id   uuid NOT NULL REFERENCES instruments(id),
  buy_trade_id    uuid NOT NULL REFERENCES trades(id),
  open_qty        integer NOT NULL CHECK (open_qty >= 0),
  cost_per_share  numeric(20,4) NOT NULL,
  opened_at       date NOT NULL
);
```

## 8. Dashboard, screens, user journeys and roles

Sixteen screens cover the MVP and Phase 2; the fund manager's day starts on the Firm Overview and ends on the Approvals queue.

### 8.1 Screen list

| # | Screen | Main content | Roles | Phase |
| --- | --- | --- | --- | --- |
| S1 | Login + TOTP | email, password, 6-digit code | all | MVP |
| S2 | Firm overview | total AUM, day P&L, unrealised/realised P&L, portfolios out of band, pending approvals, broker token status, reconciliation breaks | Admin, FM | MVP |
| S3 | Portfolio list | table: client, value, day %, unrealised %, max deviation, cash %, last sync | Admin, FM, Analyst | MVP |
| S4 | Portfolio detail | holdings table (section 2 columns), allocation donut vs target, sector split, P&L over time, cash | all with access | MVP |
| S5 | Holding drill-down | lots, trade history, FIFO vs average P&L, price chart with optional Fibonacci levels | FM, Analyst | MVP |
| S6 | Target allocation editor | weights, min/max, band, cash floor; versioned with effective date | FM | MVP |
| S7 | Rebalance / profit-booking simulator | pick algorithm and parameters → preview proposal lines, charges, P&L impact, post-trade weights | FM, Analyst | MVP |
| S8 | Rules and triggers | create/edit rules, back-test results, enable toggle | FM, Analyst (draft) | Phase 2 |
| S9 | Proposals inbox | open proposals with rationale and expiry | FM, Analyst | MVP |
| S10 | Approval screen | side-by-side before/after, risk-check results, approve/reject with comment | FM | Phase 2 |
| S11 | Order blotter | orders, status timeline, fills, failures, retry/cancel | FM, Admin | Phase 2 |
| S12 | Reconciliation | daily breaks, cause, resolve | Admin, FM | Phase 2 |
| S13 | Broker connections | per-account token status, "Log in to Zerodha" button | Admin, Client | MVP |
| S14 | Client portal | own portfolio value, P&L, statements (read-only) | Client | Phase 2 |
| S15 | Reports | statements, P&L, capital-gains (FIFO) exports to PDF/CSV | FM, Admin, Client (own) | Phase 2 |
| S16 | Admin | users, roles, portfolio access, audit log viewer, system health | Admin | MVP |

### 8.2 Key journeys

**Morning (fund manager)**

1. 08:45 alert lists accounts without a valid Zerodha token; FM asks those clients to log in (or logs in where the mandate permits).
2. Opens S2: AUM, overnight changes, portfolios outside their band.
3. Opens a flagged portfolio in S4, runs S7 to preview a rebalance, saves it as a proposal.
4. Analyst reviews and adds notes; FM approves in S10 (Phase 2); orders go out as LIMIT orders; fills appear in S11.

**Profit-withdrawal request**

1. FM enters "withdraw ₹25,000 from portfolio X" in S7.
2. System sources cash per section 3.2 and shows realised P&L and tax category per lot.
3. Proposal → approval → orders → the cash movement is recorded once sells settle.

**Client (read-only)**

1. Logs in, links Zerodha (S13), sees value and P&L (S14), downloads a statement (S15).

### 8.3 Role-based access

| Capability | Admin | Fund manager | Analyst | Client |
| --- | --- | --- | --- | --- |
| Manage users and roles | Yes | No | No | No |
| View portfolios | All | Assigned | Assigned | Own only |
| Edit target allocations | No | Yes | Propose | No |
| Create rules / proposals | No | Yes | Yes | No |
| Approve proposals | No | Yes (not own) | No | Consent only, if mandate requires |
| Send live orders | No | Via approval only | No | No |
| Kill switch (stop all orders) | Yes | Yes | No | No |
| View audit log | Yes | Own portfolios | No | No |
| Download statements | Yes | Yes | Yes | Own |

Admins administer the system but cannot trade, so no single role can both change controls and send orders. \[Recommendation\]

## 9. Risk controls, approval, idempotency and reconciliation

No order leaves the platform unless a second person approved it, every pre-trade check passed, and the system can prove it was not sent before. All of this is built and tested in paper mode first. \[Recommendation\]

### 9.1 Pre-trade risk checks (each blocks the order on failure)

| Check | Rule (values set by client) |
| --- | --- |
| Instrument allow-list | NSE/BSE cash equities only; no F&O, MCX in MVP |
| Product | CNC (delivery) only |
| Order type | LIMIT only; price within ±X% of LTP (e.g. 2%); MARKET disabled |
| Quantity | ≤ free quantity for sells (excludes `t1_quantity`, `used_quantity`, pledged); never short |
| Order value | ≤ per-order cap (e.g. ₹5 lakh) and ≤ daily cap per portfolio |
| Concentration | post-trade weight ≤ stock max; sector ≤ sector max |
| Cash | buy value + charges ≤ available cash from `/user/margins` minus cash floor |
| Circuit limits | price inside `lower_circuit_limit`–`upper_circuit_limit` from `/quote` |
| Liquidity | qty ≤ Y% of 20-day average volume |
| Freshness | quote < 60 s old; holdings snapshot < 15 min old |
| Rate | below 10 orders/s and 400/min per account (Kite) with our own margin, e.g. 5/s |
| Market hours | 09:15–15:30 IST trading days only; AMO disabled in MVP |
| Kill switch | global and per-portfolio stop flag checked on every send |

### 9.2 Approval flow

1. Proposal created (by rule or person) with expiry, e.g. 30 minutes or market close.
2. Analyst review (optional per portfolio).
3. Fund manager approves; approver must differ from creator (maker-checker).
4. If the mandate needs client consent, the client confirms in the portal or via a signed link.
5. Risk checks re-run at send time with fresh prices; if the price moved beyond tolerance, the proposal returns for re-approval.

### 9.3 Idempotency

- Each proposal line gets one `idempotency_key`; `orders.idempotency_key` is UNIQUE, so a double-click or worker retry cannot insert a second row.
- The order row is written as `PENDING_SEND` *before* calling Kite, inside a DB transaction with a row lock.
- A short reference derived from the key goes into Kite's `tag` (≤ 20 alphanumeric chars).
- After a timeout or network error the sender never blindly re-sends: it first lists today's orders (`GET /orders`) and looks for the tag. Found → adopt that `order_id`; not found after a grace period → one retry, then mark `UNKNOWN` and alert a human.

### 9.4 Order state machine and failure handling

| Our state | Entered when | Next |
| --- | --- | --- |
| PENDING\_SEND | approved, checks passed | SENT, SEND\_FAILED, UNKNOWN |
| SENT | Kite returned `order_id` | OPEN, REJECTED |
| OPEN / PARTIAL | broker status OPEN, or UPDATE with fills | FILLED, CANCELLED, EXPIRED |
| FILLED | broker COMPLETE | terminal; trades booked to ledger |
| REJECTED | broker REJECTED (store `status_message`) | terminal; proposal flagged |
| SEND\_FAILED | 4xx from Kite (e.g. InputException, MarginException, 428 holdings authorisation) | terminal; human decides |
| UNKNOWN | timeout / 5xx with no order found | reconciled by job, then human |

| Failure | Handling |
| --- | --- |
| 403 TokenException | stop all sends for that account; alert to re-login; never auto-retry |
| 429 rate limit | back off with jitter, re-queue; never exceed limits by retrying |
| 428 holdings authorisation (CDSL TPIN/DDPI) | surface to client to authorise; order not retried until done |
| 502/503/504 | treat as UNKNOWN; check `GET /orders` before any retry |
| Partial fill at close | remainder expires (DAY validity); proposal shows filled vs unfilled; new proposal needed for rest |
| Postback missed | WebSocket order updates + 30 s polling of `GET /orders/:order_id` as fallbacks |
| Price moved | re-approval required if LTP drifts beyond tolerance before send |

### 9.5 Reconciliation

Daily at 16:30 and on demand:

1. Trades: our `orders`/`trades` vs `GET /trades` (match on `order_id`); missing or extra fills open a break.
2. Holdings: our ledger quantity per ISIN vs `GET /portfolio/holdings` (`quantity` + `t1_quantity`); any difference opens a break.
3. Average price: ours vs Kite's `average_price`; differences beyond ₹0.05 flagged (often corporate actions or off-platform trades).
4. Cash: expected vs `/user/margins`.
5. Off-platform trades (client trading in Kite directly) are imported as `source = broker` and must be acknowledged.
6. No new proposals for a portfolio with an open break.

## 10. Indian regulation and compliance: questions for professionals

The client's SEBI registration status decides what the platform may legally do; a SEBI-registered compliance officer or securities lawyer must answer the questions below before Phase 3 (live orders). Nothing in this section is legal advice. Only the two circulars marked \[Verified\] were read at source; the SEBI page bodies did not load, so even their contents are unconfirmed.

| Area | What we know | Status | Question for the professional |
| --- | --- | --- | --- |
| Who may manage or trade clients' money | Managing client portfolios for a fee is generally regulated under the SEBI (Portfolio Managers) Regulations, 2020; advice alone under the SEBI (Investment Advisers) Regulations, 2013. Zerodha states it "has not authorized anyone to trade on behalf of others". | From memory, not verified; Zerodha quote \[Verified\] | Is the client a registered Portfolio Manager, Investment Adviser, or neither? Which model (discretionary, non-discretionary, advisory) applies, and may staff place orders in clients' own demat accounts? |
| PMS thresholds | Minimum client investment and PM net-worth thresholds exist. | Not verified | What are the current minimum ticket size and net-worth requirement, and do they apply to this business? |
| Retail algo framework | SEBI circular SEBI/HO/MIRSD/MIRSD-PoD/P/CIR/2025/0000013, 4 Feb 2025, "Safer participation of retail investors in Algorithmic trading"; timeline extended by circular …/2025/108 of 29 Jul 2025. | Titles and dates \[Verified\]; contents not read | Does an approval-gated rebalancing tool count as an "algo"? Does it need an exchange-registered strategy ID even below 10 orders/second? Must the platform provider be empanelled with the exchange or the broker? |
| Static IP for many clients | Zerodha allows IP sharing only within a family. | \[Secondary\] | Can one registered entity send orders for many clients from one IP, or does each client need their own IP and API app? |
| Kite Connect terms | Not read. | Unknown | Do Zerodha's developer terms allow one app to serve many unrelated end-clients? Is a platform/partner agreement needed? |
| Client consent and records | Orders on a client's behalf typically need written mandates and order records. | Not verified | What consent (per trade, per mandate) and record retention period apply? Are voice/written order logs required? |
| Data protection | Digital Personal Data Protection Act, 2023 applies to client personal data (PAN, holdings, contact). | From memory | Consent notices, retention, breach reporting; is India-only hosting required? |
| Cyber security | SEBI has a cyber-security framework for regulated entities. | From memory, not verified | Does it apply to this business, and what audits does it require? |
| KYC / AML | KYC is done by the broker; PMLA duties may apply to the manager. | From memory | Does the business need its own KYC/AML process on top of Zerodha's? |
| Tax | Capital gains computed lot-wise; FIFO commonly used for demat shares; STT and charges affect cost. | From memory | Confirm cost method, treatment of charges, and the statement format the client's CA needs. |
| Fees | Performance or advisory fees may attract GST and fee caps. | From memory | How are fees charged and disclosed; does the platform need to compute them? |
| Marketing claims | Back-test and performance displays can be regulated as advertisement. | From memory | What disclaimers must the client portal and reports carry? |

## 11. Technology stack

Recommended: **Python (FastAPI + Celery) + PostgreSQL + Redis + Next.js, on AWS Mumbai**, because the maths, back-testing and Zerodha's own client library are strongest in Python. \[Recommendation\]

| Option | Backend | Strengths | Weaknesses | Fit |
| --- | --- | --- | --- | --- |
| **A. Python stack** (recommended) | FastAPI, SQLAlchemy, Celery, pandas/NumPy | Zerodha's official `pykiteconnect`; pandas for P&L, back-tests, Fibonacci; one language for API and quant code | Needs discipline on typing and async; slower than Go/Java at extreme load (not a concern here) | High |
| B. TypeScript stack | NestJS, Prisma, BullMQ | One language front to back; strong typing | Weaker numeric/back-testing libraries; Zerodha's JS client is less central to its docs | Medium |
| C. Java/Kotlin stack | Spring Boot, Quartz | Mature for banking; strong transactions | Slower to build with a small team; heavier ops | Medium (larger firms) |
| D. Low-code / Supabase + edge functions | Postgres + serverless | Very fast prototype | Static-IP egress, long-running WebSocket workers and strict audit are awkward | Prototype only |

**Recommended components**

| Layer | Choice | Why |
| --- | --- | --- |
| Frontend | Next.js + TypeScript, TanStack Table, Apache ECharts or Recharts | dense financial tables and charts |
| API | FastAPI + Pydantic v2 | typed contracts, auto OpenAPI |
| Jobs | Celery + Redis (beat for schedules) | proven, simple |
| Database | PostgreSQL 16 (+ TimescaleDB optional) | ACID, `NUMERIC`, row-level security |
| Numbers | Python `Decimal` for money, pandas only for analytics | no float rounding in the ledger |
| Auth | own auth with TOTP (pyotp) or a hosted IdP with MFA | MFA is mandatory |
| Hosting | AWS ap-south-1 (Mumbai): ECS Fargate or EC2, RDS, ElastiCache, NAT gateway with Elastic IP | India data residency; fixed egress IP for orders |
| Observability | OpenTelemetry, Sentry, CloudWatch/Grafana | trace every order |
| CI/CD | GitHub Actions, Docker, Terraform | reproducible staging and prod |

## 12. MVP roadmap, testing and deployment

A read-only MVP in about 10 weeks and a gated live-order pilot from about week 17, assuming a team of 2 backend, 1 frontend, 0.5 QA and a part-time product owner. \[Assumption\] Estimates are ±30% until Phase 0 answers the client questions.

```
Live orders start only after three gates, around week 17

Phase 0 Discovery (wk 1-2)   -> GATE 1: compliance sign-off
Phase 1 Read-only MVP (wk 3-10) -> GATE 2: numbers match Kite for 20 days
Phase 2 Paper trading (wk 11-16) -> GATE 3: 4 weeks paper trading + pen test
Phase 3 Live pilot (wk 17-22): approved LIMIT orders, 1-2 pilot portfolios, low caps, static IP live
```

Each gate is a hard stop: if compliance, reconciliation or the paper run is not clean, the next phase waits.

### 12.1 Milestones

| # | Milestone | Complexity | Depends on |
| --- | --- | --- | --- |
| M1 | Auth, roles, audit log, admin screens | Medium | — |
| M2 | Kite login flow, token store, daily token alerts | Medium | Kite app, Zerodha multi-user answer |
| M3 | Instrument master, holdings/positions/trades sync | Medium | M2 |
| M4 | Ledger: lots, FIFO and average cost, cash, corporate actions | High | M3 |
| M5 | Portfolio dashboard, allocation vs target, P&L | Medium | M4 |
| M6 | Live prices via WebSocket to UI | Medium | M3 |
| M7 | Simulator for rebalancing and profit booking (section 3) | High | M4, client choice of interpretations |
| M8 | Rules, triggers, Fibonacci, back-test harness | High | M7, candles |
| M9 | Proposals, maker-checker approval | Medium | M7 |
| M10 | Paper OMS, order state machine, blotter | High | M9 |
| M11 | Reconciliation and reports (PDF, capital gains) | High | M4 |
| M12 | Live order sender with static IP, kill switch | High | Gates 1–3 |

### 12.2 Testing strategy

- **Unit**: every formula in sections 2–3 has golden tests using the sample portfolio; property-based tests (Hypothesis) for lot matching (quantities never negative, P&L sums match).
- **Contract**: recorded Kite responses replayed against the adapter; alerts if a live response gains or loses fields.
- **Integration**: full sync → ledger → dashboard on a staging Zerodha account with a few small real holdings, read-only.
- **Back-test**: rule engine on 5+ years of daily candles; results reviewed by the fund manager.
- **Paper trading**: 4 weeks of approved proposals executed against live quotes in paper mode, fills simulated at LIMIT when touched.
- **Failure drills**: forced token expiry, 429, 5xx, duplicate clicks, worker crash mid-send, missed postback.
- **Security**: dependency scanning, OWASP checks, external penetration test before Gate 3.
- **UAT**: fund manager signs off each screen against this PRD.

### 12.3 Deployment plan

- Environments: local (mock Kite), staging (real Kite, read-only key), production.
- Infrastructure as code (Terraform) in AWS Mumbai; blue-green deploys of API and web; workers drained before deploy, never during market hours.
- Change freeze 09:00–15:45 IST on trading days.
- Live orders behind a feature flag per portfolio, default off.
- Daily database backups, point-in-time recovery, quarterly restore test; runbook for "Kite down" and "token expired for all".

## 13. Risks, unknowns, costs and dependencies

The two risks that could stop the project are regulatory (who may trade for clients) and Zerodha's multi-client terms; both are cheap to resolve in Phase 0 and expensive to discover later.

### 13.1 Risks

| Risk | Impact | Likelihood | Mitigation |
| --- | --- | --- | --- |
| Client lacks the SEBI registration needed to trade for others | Live trading cannot ship | Unknown | Gate 1; keep product advisory/read-only until resolved |
| Zerodha does not allow one app for many clients | Per-client apps, ₹500 each, more ops | Unknown | Ask Kite Connect team in Phase 0; design adapter for per-account keys |
| Daily login friction (token expires 6 AM) | Stale data, missed proposals | High | 08:45 alerts, one-tap login link, dashboard shows data age |
| Static IP rules for many clients | Orders rejected | Medium | Dedicated egress IP + backup; legal answer on sharing |
| Duplicate or lost orders | Financial loss | Low with controls | Section 9 idempotency, tag lookup, reconciliation |
| Wrong P&L from missed corporate actions or off-platform trades | Wrong advice, client distrust | Medium | Daily reconciliation, corporate-action job, break blocks proposals |
| API changes or outages at Zerodha | Sync or orders stop | Medium | Contract tests, graceful degradation, manual fallback in Kite |
| Strategy rules (e.g. Fibonacci) lose money | Client losses | Medium | Back-test, human approval, caps; platform never auto-trades |
| Data breach (PAN, holdings, tokens) | Legal and reputational | Low–Medium | Encryption, least privilege, pen test, DPDP compliance |

### 13.2 Running costs (estimate)

| Item | Cost | Source / basis |
| --- | --- | --- |
| Kite Connect | ₹500/month per app \[Verified\]; × number of apps if one per client | Zerodha API page |
| Static IP | Elastic IP + NAT gateway, roughly US$35–50/month on AWS | estimate, check AWS pricing |
| Hosting (staging + prod) | roughly ₹15,000–40,000/month at this scale | estimate |
| Email/WhatsApp alerts | WhatsApp Business per-conversation fees; email negligible | provider pricing to confirm |
| Exchange strategy registration | only if > 10 orders/s; Zerodha says exchange charges are passed on, amount not stated | \[Secondary\] |
| Pen test | one-off, typically a few lakh rupees | estimate |
| Corporate-actions / fundamentals data | depends on vendor, if Zerodha data is insufficient | to decide |
| Brokerage and statutory charges on trades | per Zerodha tariff; shown per order via `/charges/orders` | \[Verified\] endpoint |

### 13.3 Third-party dependencies

- Zerodha Kite Connect (REST, WebSocket, postbacks) and its daily instrument file.
- Zerodha's `pykiteconnect` library.
- AWS (or another India-region cloud) for hosting and the fixed egress IP.
- Alert channels: email provider, WhatsApp Business API.
- Optional: corporate-actions data vendor; PDF generation library.

### 13.4 Known unknowns

- Max days per historical request per interval (not on the docs page).
- Postback retry behaviour and the exact checksum formula (docs disagree).
- Whether the free Personal plan includes live quotes.
- Whether SEBI's retail-algo rules treat an approval-gated tool as an algo.
- Exact SEBI and NSE circular text (bodies did not load during research).

## 14. Questions for the client

The first five decide whether and how trading can ship; the rest set the algorithm parameters.

**Business and regulation**

- [ ] Is the business SEBI-registered (Portfolio Manager, Investment Adviser, other), and under which registration will this platform operate?
- [ ] Are clients' money held in each client's own Zerodha account, or in one account?
- [ ] Who may place orders: the fund manager on behalf of clients, or each client clicking "confirm"?
- [ ] Will you contact Zerodha about one API app serving many clients, or should we?
- [ ] Is automatic execution ever a goal, or will a human always approve?
- [ ] How many clients, portfolios and stocks at launch and in 2 years?

**Portfolio model**

- [ ] Is one portfolio = one Zerodha account, or can one account hold several model portfolios?
- [ ] Does cash count in allocation weights? Is there a cash floor?
- [ ] Are targets set per stock, per sector, or both? Same model for all clients or per client?
- [ ] Should cost include brokerage and taxes? Average cost or FIFO on screen?
- [ ] Instruments in scope: only NSE/BSE equities? ETFs, mutual funds, F&O, bonds?

**Algorithms**

- [ ] "Proportional profit booking": which of P1–P4 in section 3.1 (profit amount, cash amount, sell-the-gain, pro-rata trim)? Proportional to what: gain, value, weight?
- [ ] Profit withdrawal: fixed amount, % of profit, or % of portfolio? How often? Tax preference (long-term lots first)?
- [ ] Rebalancing: calendar, threshold or hybrid? Band size? Minimum trade size?
- [ ] Averaging down: allowed? Tranche levels, max adds, max weight, trend filter?
- [ ] Partial selling: fixed fractions at which gain levels? Trailing stop?
- [ ] Risk-aware buying: risk per trade (% of portfolio), stop-loss method, liquidity and sector caps?
- [ ] Fibonacci: entry timing, profit booking, risk exit, or display only? Who picks the swing high and low? Which timeframe?

**Operations**

- [ ] Who logs in to Zerodha each morning for each account?
- [ ] What reports do clients receive, how often, and in what format?
- [ ] Which alert channels (email, WhatsApp, SMS)?
- [ ] Budget and target date for the read-only MVP?

## Sources

Opened on 23 Nov 2026.

- [Kite Connect v3 — introduction](https://kite.trade/docs/connect/v3/)
- [User and login flow](https://kite.trade/docs/connect/v3/user/)
- [Portfolio (holdings, positions)](https://kite.trade/docs/connect/v3/portfolio/)
- [Orders](https://kite.trade/docs/connect/v3/orders/)
- [Market quotes and instruments](https://kite.trade/docs/connect/v3/market-quotes/)
- [WebSocket streaming](https://kite.trade/docs/connect/v3/websocket/)
- [Historical candle data](https://kite.trade/docs/connect/v3/historical/)
- [Postbacks](https://kite.trade/docs/connect/v3/postbacks/)
- [Exceptions and rate limits](https://kite.trade/docs/connect/v3/exceptions/)
- [GTT](https://kite.trade/docs/connect/v3/gtt/)
- [Margin and charges calculation](https://kite.trade/docs/connect/v3/margins/)
- [Zerodha API pricing](https://zerodha.com/products/api/)
- [SEBI circular: Safer participation of retail investors in Algorithmic trading, 4 Feb 2025](https://www.sebi.gov.in/legal/circulars/feb-2025/safer-participation-of-retail-investors-in-algorithmic-trading_91614.html) (title and date only)
- [SEBI circular: extension of timeline, 29 Jul 2025](https://www.sebi.gov.in/legal/circulars/jul-2025/extension-of-timeline-for-implementation-of-sebi-circular-sebi-ho-mirsd-mirsd-pod-p-cir-2025-0000013-dated-february-04-2025_95677.html) (title and date only)
- [Kite forum: preparing to comply with SEBI's retail algo rules (Zerodha staff, Mar 2026)](https://kite.trade/forum/discussion/15912/preparing-to-comply-with-sebis-retail-algo-rules-static-ip-ratelimits-order-types)
- [Kite forum: notes on the NSE circular for API usage (Zerodha staff, Jul 2025)](https://kite.trade/forum/discussion/15350/notes-on-the-nse-circular-prescribing-operating-procedures-for-api-usage)
- [Kite forum: GTT and static IP clarification](https://kite.trade/forum/discussion/16332/clarification-on-gtt-api-static-ip-and-closing-price-requirements)
- [Zerodha support: market price protection](https://support.zerodha.com/category/trading-and-markets/charts-and-orders/order/articles/market-price-protection-on-the-order-window)

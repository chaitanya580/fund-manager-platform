# EcoData integration (Phase 6)

**Status (12 Dec 2026): connector built and tested against a fake server; NOT connected.** No EcoData API documentation, base URL, credentials or licence terms were available. Nothing about EcoData's API is assumed in code.

## What exists

- `backend/app/ecodata.py`: a configurable HTTP client. It holds no hard-coded EcoData paths.
- `GET /api/data-sources` reports EcoData's status and how many rows each source supplied:
  - `not_configured`;
  - `configured_untested`;
  - `connected` (the last import succeeded);
  - `error` (with the reason).
- `POST /api/data-sources/ecodata/import` with body `{symbols, kinds, dry_run=true}`:
  - It validates every record with the same rules as the CSV research upload.
  - It saves all records or none, labels every saved row `source = "ecodata"`, and skips exact duplicates. Every run is audited.
- The screens are **Launch readiness → Data sources** and the bottom of **Companies**.
- Analytics read stored rows, so EcoData data flows into behaviour, fundamentals, technicals, comparisons and reports with no further change.

## What EcoData needs to provide

1. API documentation, covering endpoints, authentication, rate limits and response formats.
2. A base URL and an API key for staging and production.
3. Licence terms: whether the platform may store a working copy of the data, and for how long. See the next section.
4. Coverage confirmation: NSE/BSE symbols and, if wanted, US listings (NYSE/NASDAQ). It should also say which datasets exist: profiles, financial statements, corporate actions and results, news, segment revenue, and daily prices.

## Configuration

```
FMP_ECODATA_URL=https://<ecodata host>
FMP_ECODATA_KEY=<key>                      # secret store only, never in git
FMP_ECODATA_AUTH_HEADER=Authorization      # default
FMP_ECODATA_AUTH_SCHEME=Bearer             # sent as "Bearer <key>"; empty = key alone
FMP_ECODATA_ENDPOINTS={"financials": "/<path>/{symbol}/financials", "prices": "/<path>/{symbol}/eod", ...}
```

The kinds are `profile`, `financials`, `events`, `news`, `segments` and `prices`. Each path must contain `{symbol}`, which is URL-encoded when the request is made.

## Record format the importer accepts

Each endpoint may return a list of records, `{"data": [...]}`, or a single object. A 404 means "nothing for this symbol". The fields are the research upload's:

| Kind | Fields |
|---|---|
| profile | name, exchange (NSE/BSE/NYSE/NASDAQ), country (IN/US), sector, industry, business_model, competitive_advantages, key_risks, shares_outstanding, benchmark |
| financials | period_end, period_type (Q/FY), label, revenue, ebitda, net_profit, eps, total_assets, equity, debt, operating_cash_flow, dividend_per_share (₹ crore except per-share values) |
| events | kind (results/dividend/guidance/news/agm/rating/other), event_date, title, detail, metric, expected, actual, url |
| news | published_at, headline, summary, publisher, url |
| segments | period, segment, revenue |
| prices | day, open, high, low, close, volume |

[Assumption] EcoData's own format will differ. When its documentation arrives, add one mapping function per kind in `MAPPERS` (`app/ecodata.py`). No other code changes. Records that don't validate are reported and never guessed at.

## Avoiding duplicate storage

[Recommendation] The platform keeps a working copy of imported rows for three reasons:
- The analytics need history (event studies, TTM ratios).
- Every number on a report must be reproducible for audit.
- Fetching on every page view would multiply API calls.

If EcoData's licence forbids caching, or EcoData offers a query API fast enough for on-demand reads, a read-through mode can replace the import. That decision belongs to management, under the licence terms.

## Tests

`backend/tests/test_ecodata.py` covers:
- configuration problems;
- auth header and URL encoding;
- 401, 404 and 500 handling;
- dry run, save and de-duplication;
- all-or-nothing behaviour on an invalid record;
- role checks.

No test uses the network.

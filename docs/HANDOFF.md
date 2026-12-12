# Handoff: continuing the Fund Manager Platform in a new Claude session

Written 11 Dec 2026, updated 12 Dec 2026. Read this file first, then `README.md` and `docs/upgrade-plan.md`.

## 1. What is in this repo

| Path | What it is |
|---|---|
| `README.md` | How to run, test and deploy; what is built against each PRD milestone; decisions and deviations |
| `docs/ecodata-integration.md` | What EcoData must provide and how the connector is configured |
| `docs/upgrade-plan.md` | Management-feedback upgrade: audit, gap analysis, priority matrix, plan, open decisions, **status by phase** |
| `docs/source/PRD-Architecture.md` / `.pdf` | The original PRD and architecture spec (researched 23 Nov 2026). The Markdown is easier for Claude to read |
| `docs/source/Study-Guide.pdf` | Study guide for the platform |
| `docs/source/prompt-original-research.md` | The first research prompt that produced the PRD |
| `docs/source/prompt-ui-redesign.md` | The UI/UX transformation brief (done, commit `7cc74ef`) |
| `docs/source/prompt-boss-feedback-upgrade.md` | The "Boss feedback & product upgrade" brief for IWS Finserv (Phases 1–8; status in `docs/upgrade-plan.md` §7) |
| `backend/` | FastAPI + SQLAlchemy 2 + Alembic. `app/domain/` holds the pure, tested financial logic |
| `frontend/` | Next.js 15 / React 19. Shared UI in `lib/ui.tsx`, SVG charts in `lib/charts.tsx` and `lib/research-charts.tsx` |
| `render.yaml`, `netlify.toml` | Deployment config (Render API + Postgres, Netlify frontend) |

## 2. Rules the owner set (keep them)

- **No automatic live execution. Never place real trades during development.** Every algorithm outputs a *proposal*, never an order. Orders are paper-only, enforced by a DB CHECK `orders.mode = 'paper'`. A paper-trading action must never execute a live trade.
- Never turn on `FMP_LIVE_ORDERS_ENABLED` (live Zerodha sending) without the owner's explicit approval, a real-account validation and compliance sign-off.
- LIMIT and CNC orders only. Maker-checker: approver ≠ creator.
- Money is `Decimal` / `NUMERIC(20,4)`, never float; the API sends amounts as strings.
- Don't invent Kite endpoints. Don't claim a real broker connection without actual integration.
- Keep verified facts, assumptions and recommendations separate.
- Never store client Zerodha passwords or TOTP seeds.
- Do not invent financial data or present sample data as real (sample rows have `source = "sample"` and are labelled on screen). Don't hardcode production financial values.
- Tax uses configurable, versioned rules (`tax_rules` table); defaults stay UNVERIFIED until a CA signs off.
- Don't break existing APIs, remove modules, or change FIFO calculations without tests. Add tests for any financial logic you modify.
- Don't mark incomplete integrations as completed. Upgrade the existing app; don't rebuild it.
- `*.db` files hold secrets and stay out of git (`.gitignore` covers them).
- **Don't deploy until the owner says so.** The last instruction was "don't deploy it yet, just update GitHub".

## 3. Status

- Backend: 180 tests pass (`cd backend && .venv/bin/python -m pytest -q`). `npx tsc --noEmit` and `next build` clean.
- All eight upgrade phases have code in place; see `docs/upgrade-plan.md` §7 for the exact state of each.
- **EcoData (Phase 6):** connector built, **not connected**. It needs EcoData's API documentation, credentials and licence terms (`docs/ecodata-integration.md`).
- **Zerodha (Phase 7):** reads and guarded live tickets built. **Live sending is off by default (`FMP_LIVE_ORDERS_ENABLED=false`) and has never been run against a real account.**
- **Phase 8:** the Launch readiness page lists what's left.
- The upgrade is **not deployed**. The live demo still runs the earlier UI-redesign build.

## 4. Deployments (demo)

- **Netlify** site `fundnetlifyapp` (site id `fa4f5109-bd95-4151-a7c8-d2ff84dcdef6`); env `FMP_API_URL=https://fmp-api-3wgp.onrender.com`.
- **Render** web service `srv-dcdo4n0473hc739b1r2g` (`fmp-api`) and Postgres `dpg-dcdo4bg473hc739b0710-a`; mock broker; demo mode `FMP_DEMO_NO_LOGIN=true` (no sign-in).
- Auto-deploy on push did not fire in the past; deploys were triggered manually.
- Free Render Postgres expires 30 days after creation; upgrade it to keep the data.

## 5. Moving to a new Claude account

1. **GitHub:** the repo `chaitanya580/fund-manager-platform` is private. In the new account connect the same GitHub user (claude.ai → Settings → Connectors → GitHub), or add the new GitHub user as a collaborator under the repo's Settings → Collaborators.
2. **Netlify / Render:** reconnect them as connectors in the new account if you want Claude to deploy. The services keep running; nothing is tied to the old Claude account.
3. **Secrets are not in this repo** (the Fernet key, database URL, seeded passwords). They live in Render's environment settings; get them from the Render dashboard if needed.
4. Start a Claude Code session on the repo and paste the prompt below.

## 6. Prompt to start the new session

> I'm continuing the Fund Manager Platform (IWS Finserv, fund launch Jan–Feb 2027) from an earlier Claude session. Read `docs/HANDOFF.md`, `README.md` and `docs/upgrade-plan.md` first, then `docs/source/prompt-boss-feedback-upgrade.md` (the requirements) and `docs/source/PRD-Architecture.md` (the original spec). Follow every rule in HANDOFF section 2. Phases 1–8 have code in place (EcoData not connected, live Zerodha sending off); set up the backend venv and frontend, run the tests to confirm a clean start, then tell me what you'd do next. Don't deploy without asking me.

## 7. Local setup in a fresh container

```bash
cd backend && python -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env && .venv/bin/python -m app.seed && .venv/bin/python -m pytest -q
cd ../frontend && npm install && npx tsc --noEmit
```

Demo without sign-in: start the API with `FMP_DEMO_NO_LOGIN=true .venv/bin/uvicorn app.main:app --port 8010`, then in `frontend/` run `FMP_API_URL=http://localhost:8010 npm run dev`.

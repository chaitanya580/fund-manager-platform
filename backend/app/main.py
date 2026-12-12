from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import admin, auth, broker, datasources, live, ops, orders, portfolios, proposals, research, rules, tax
from app.config import get_settings
from app.db import prepare_dev_schema


def create_app() -> FastAPI:
    app = FastAPI(title="Fund Manager Platform", version="0.1.0")
    app.add_middleware(CORSMiddleware, allow_origins=[get_settings().frontend_origin],
                       allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
    # live.router first: /proposals/{id}/live-tickets must win over /proposals/{id}/{action}
    for r in (live.router, auth.router, portfolios.overview_router, portfolios.router, admin.router,
              broker.router, orders.router, proposals.router, rules.router, ops.router, tax.router,
              research.router, datasources.router):
        app.include_router(r)

    @app.middleware("http")
    async def security_headers(request, call_next):
        resp = await call_next(request)
        h = resp.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Referrer-Policy", "no-referrer")
        h.setdefault("Cache-Control", "no-store")  # portfolio data must not sit in caches
        if get_settings().cookie_secure:
            h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return resp

    @app.get("/api/health")
    def health():
        s = get_settings()
        return {"ok": True, "broker": s.broker,
                "live_orders": s.live_orders_enabled and s.broker == "kite",
                "demo": s.demo_no_login}

    return app


prepare_dev_schema()  # SQLite only; PostgreSQL uses `alembic upgrade head`
app = create_app()

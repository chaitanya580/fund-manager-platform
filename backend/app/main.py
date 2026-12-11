from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import admin, auth, broker, ops, orders, portfolios, proposals, research, rules, tax
from app.config import get_settings
from app.db import prepare_dev_schema


def create_app() -> FastAPI:
    app = FastAPI(title="Fund Manager Platform", version="0.1.0")
    app.add_middleware(CORSMiddleware, allow_origins=[get_settings().frontend_origin],
                       allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
    for r in (auth.router, portfolios.overview_router, portfolios.router, admin.router,
              broker.router, orders.router, proposals.router, rules.router, ops.router, tax.router,
              research.router):
        app.include_router(r)

    @app.get("/api/health")
    def health():
        s = get_settings()
        return {"ok": True, "broker": s.broker, "live_orders": False, "demo": s.demo_no_login}

    return app


prepare_dev_schema()  # SQLite only; PostgreSQL uses `alembic upgrade head`
app = create_app()

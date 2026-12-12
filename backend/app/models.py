"""ORM models, following PRD §7 (simplified where noted).

Money is Numeric(20,4) -> Decimal everywhere (PRD §1). Datetimes are naive UTC.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

Money = Numeric(20, 4, asdecimal=True)


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


# ---------------------------------------------------------------- identity
class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))  # admin | fund_manager | analyst | client
    password_hash: Mapped[str] = mapped_column(String(200))
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    totp_secret: Mapped[str | None] = mapped_column(String(64))
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    totp_last_step: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="active")
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    stage: Mapped[str] = mapped_column(String(10))  # pending (password ok, TOTP due) | active
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    ip: Mapped[str | None] = mapped_column(String(64))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class UserPortfolio(Base):
    __tablename__ = "user_portfolios"
    __table_args__ = (UniqueConstraint("user_id", "portfolio_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id"))


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    actor: Mapped[str] = mapped_column(String(100))
    action: Mapped[str] = mapped_column(String(100))
    entity: Mapped[str] = mapped_column(String(100))
    before: Mapped[Any] = mapped_column(JSON, nullable=True)
    after: Mapped[Any] = mapped_column(JSON, nullable=True)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


# ---------------------------------------------------------------- clients & brokers
class Client(Base):
    __tablename__ = "clients"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    risk_profile: Mapped[str] = mapped_column(String(50), default="unspecified")


class BrokerAccount(Base):
    __tablename__ = "broker_accounts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"))
    broker: Mapped[str] = mapped_column(String(20), default="zerodha")
    broker_user_id: Mapped[str | None] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), default="not_linked")


class BrokerSession(Base):
    __tablename__ = "broker_sessions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    broker_account_id: Mapped[int] = mapped_column(ForeignKey("broker_accounts.id"))
    access_token_enc: Mapped[str] = mapped_column(Text)
    valid_until: Mapped[datetime] = mapped_column(DateTime)
    login_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    kite_user_id: Mapped[str | None] = mapped_column(String(50))
    linked_by: Mapped[str | None] = mapped_column(String(200))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class KiteLinkState(Base):
    __tablename__ = "kite_link_states"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    state_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id"))
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used: Mapped[bool] = mapped_column(Boolean, default=False)


# ---------------------------------------------------------------- portfolios
class Portfolio(Base):
    __tablename__ = "portfolios"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"))
    broker_account_id: Mapped[int | None] = mapped_column(ForeignKey("broker_accounts.id"))
    name: Mapped[str] = mapped_column(String(200))
    cash_floor_pct: Mapped[Decimal] = mapped_column(Money, default=Decimal("5"))
    cash_target_pct: Mapped[Decimal] = mapped_column(Money, default=Decimal("5"))
    rebalance_band_pp: Mapped[Decimal] = mapped_column(Money, default=Decimal("2"))
    analyst_review_required: Mapped[bool] = mapped_column(Boolean, default=False)
    client_consent_required: Mapped[bool] = mapped_column(Boolean, default=False)
    max_stock_pct: Mapped[Decimal] = mapped_column(Money, default=Decimal("40"))


class TargetAllocation(Base):
    """Versioned: a change writes a new version; old rows are never overwritten (PRD §7)."""

    __tablename__ = "target_allocations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id"))
    version: Mapped[int] = mapped_column(Integer)
    symbol: Mapped[str] = mapped_column(String(40))
    target_pct: Mapped[Decimal] = mapped_column(Money)
    effective_from: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Trade(Base):
    __tablename__ = "trades"
    __table_args__ = (UniqueConstraint("portfolio_id", "broker_trade_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id"))
    broker_trade_id: Mapped[str] = mapped_column(String(64))
    symbol: Mapped[str] = mapped_column(String(40))
    exchange: Mapped[str] = mapped_column(String(10), default="NSE")
    side: Mapped[str] = mapped_column(String(4))
    qty: Mapped[int] = mapped_column(Integer)
    price: Mapped[Decimal] = mapped_column(Money)
    charges: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    trade_date: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual | import | broker | paper


class CashMovement(Base):
    __tablename__ = "cash_movements"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id"))
    kind: Mapped[str] = mapped_column(String(20))  # deposit | withdrawal | dividend | charge
    amount: Mapped[Decimal] = mapped_column(Money)
    on: Mapped[date] = mapped_column("on", Date)


class SyncRun(Base):
    __tablename__ = "sync_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    status: Mapped[str] = mapped_column(String(20))
    by: Mapped[str] = mapped_column("by", String(200))
    trades_added: Mapped[int] = mapped_column(Integer, default=0)
    trades_skipped: Mapped[int] = mapped_column(Integer, default=0)
    breaks: Mapped[int] = mapped_column(Integer, default=0)
    broker_cash: Mapped[Decimal | None] = mapped_column(Money)
    message: Mapped[str] = mapped_column(Text, default="")


class HoldingSnapshot(Base):
    __tablename__ = "holding_snapshots"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sync_run_id: Mapped[int] = mapped_column(ForeignKey("sync_runs.id"), index=True)
    symbol: Mapped[str] = mapped_column(String(40))
    exchange: Mapped[str] = mapped_column(String(10))
    isin: Mapped[str] = mapped_column(String(20))
    quantity: Mapped[int] = mapped_column(Integer)
    t1_quantity: Mapped[int] = mapped_column(Integer)
    free_quantity: Mapped[int] = mapped_column(Integer)
    average_price: Mapped[Decimal] = mapped_column(Money)
    last_price: Mapped[Decimal] = mapped_column(Money)


class PortfolioValuation(Base):
    __tablename__ = "portfolio_valuations"
    __table_args__ = (UniqueConstraint("portfolio_id", "day"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id"), index=True)
    day: Mapped[date] = mapped_column(Date)
    total_value: Mapped[Decimal] = mapped_column(Money)
    equity_cost: Mapped[Decimal] = mapped_column(Money)
    cash: Mapped[Decimal] = mapped_column(Money)
    price_kind: Mapped[str] = mapped_column(String(10))
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Candle(Base):
    __tablename__ = "candles"
    __table_args__ = (UniqueConstraint("symbol", "day"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(40), index=True)
    exchange: Mapped[str] = mapped_column(String(10))
    day: Mapped[date] = mapped_column(Date)
    open: Mapped[Decimal] = mapped_column(Money)
    high: Mapped[Decimal] = mapped_column(Money)
    low: Mapped[Decimal] = mapped_column(Money)
    close: Mapped[Decimal] = mapped_column(Money)
    volume: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(10))


# ---------------------------------------------------------------- decisions
class Rule(Base):
    __tablename__ = "rules"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    type: Mapped[str] = mapped_column(String(20))
    params: Mapped[Any] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, default=1)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_by: Mapped[str] = mapped_column(String(100))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    enabled_by: Mapped[str | None] = mapped_column(String(100))
    enabled_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_evaluated_at: Mapped[datetime | None] = mapped_column(DateTime)


class RuleBacktest(Base):
    __tablename__ = "rule_backtests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rule_id: Mapped[int] = mapped_column(ForeignKey("rules.id"), index=True)
    rule_version: Mapped[int] = mapped_column(Integer)
    params: Mapped[Any] = mapped_column(JSON)
    data_source: Mapped[str] = mapped_column(String(20))
    result: Mapped[Any] = mapped_column(JSON)
    run_by: Mapped[str] = mapped_column(String(100))
    run_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    signed_off_by: Mapped[str | None] = mapped_column(String(100))
    signed_off_at: Mapped[datetime | None] = mapped_column(DateTime)
    sign_off_comment: Mapped[str] = mapped_column(Text, default="")


class TriggerEvent(Base):
    __tablename__ = "triggers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rule_id: Mapped[int] = mapped_column(ForeignKey("rules.id"), index=True)
    rule_version: Mapped[int] = mapped_column(Integer)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id"))
    symbol: Mapped[str | None] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(Text)
    inputs: Mapped[Any] = mapped_column(JSON)
    session_day: Mapped[date] = mapped_column(Date)
    fired_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    outcome: Mapped[str] = mapped_column(String(20))
    outcome_detail: Mapped[str] = mapped_column(Text, default="")
    proposal_id: Mapped[int | None] = mapped_column(Integer)


class Proposal(Base):
    __tablename__ = "proposals"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id"))
    kind: Mapped[str] = mapped_column(String(50))
    params: Mapped[Any] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    notes: Mapped[Any] = mapped_column(JSON, default=list)
    trigger_id: Mapped[int | None] = mapped_column(ForeignKey("triggers.id"))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    decided_by: Mapped[str | None] = mapped_column(String(100))


class ProposalLine(Base):
    __tablename__ = "proposal_lines"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposals.id"))
    symbol: Mapped[str] = mapped_column(String(40))
    side: Mapped[str] = mapped_column(String(4))
    qty: Mapped[int] = mapped_column(Integer)
    ref_price: Mapped[Decimal] = mapped_column(Money)
    reason: Mapped[str] = mapped_column(Text)
    expected_realised: Mapped[Decimal] = mapped_column(Money)


class ProposalEvent(Base):
    __tablename__ = "proposal_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposals.id"), index=True)
    action: Mapped[str] = mapped_column(String(30))
    actor: Mapped[str] = mapped_column(String(100))
    actor_role: Mapped[str] = mapped_column(String(20))
    comment: Mapped[str] = mapped_column(Text, default="")
    checks: Mapped[Any] = mapped_column(JSON, nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    portfolio_id: Mapped[int | None] = mapped_column(ForeignKey("portfolios.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(Text)
    trigger_id: Mapped[int | None] = mapped_column(ForeignKey("triggers.id"))
    proposal_id: Mapped[int | None] = mapped_column(Integer)
    channel: Mapped[str] = mapped_column(String(20), default="in_app")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    ack_by: Mapped[str | None] = mapped_column(String(100))
    ack_at: Mapped[datetime | None] = mapped_column(DateTime)


# ---------------------------------------------------------------- execution (paper only)
class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("mode = 'paper'", name="orders_paper_only"),
        CheckConstraint("qty > 0", name="orders_qty_positive"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id"), index=True)
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposals.id"), index=True)
    proposal_line_id: Mapped[int] = mapped_column(ForeignKey("proposal_lines.id"))
    idempotency_key: Mapped[str] = mapped_column(String(80), unique=True)
    tag: Mapped[str] = mapped_column(String(20))
    broker_order_id: Mapped[str | None] = mapped_column(String(40), unique=True)
    mode: Mapped[str] = mapped_column(String(10), default="paper")
    status: Mapped[str] = mapped_column(String(20))
    symbol: Mapped[str] = mapped_column(String(40))
    exchange: Mapped[str] = mapped_column(String(10))
    side: Mapped[str] = mapped_column(String(4))
    qty: Mapped[int] = mapped_column(Integer)
    filled_qty: Mapped[int] = mapped_column(Integer, default=0)
    order_type: Mapped[str] = mapped_column(String(10), default="LIMIT")
    product: Mapped[str] = mapped_column(String(10), default="CNC")
    validity: Mapped[str] = mapped_column(String(10), default="DAY")
    limit_price: Mapped[Decimal] = mapped_column(Money)
    avg_fill_price: Mapped[Decimal | None] = mapped_column(Money)
    checks: Mapped[Any] = mapped_column(JSON, nullable=True)
    status_message: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class OrderEvent(Base):
    __tablename__ = "order_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    status: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(20))
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class LiveOrder(Base):
    """A live Zerodha order ticket (Phase 7), kept apart from the paper-only `orders` table.

    PREPARED from an approved proposal line -> confirmed by an authorised person with a typed
    phrase -> SENDING (row committed before the request) -> SENT / UNKNOWN / REJECTED -> broker
    states (OPEN, COMPLETE, CANCELLED, REJECTED). Sending is refused unless
    FMP_LIVE_ORDERS_ENABLED is on (it is off by default)."""

    __tablename__ = "live_orders"
    __table_args__ = (
        CheckConstraint("order_type = 'LIMIT'", name="live_orders_limit_only"),
        CheckConstraint("product = 'CNC'", name="live_orders_cnc_only"),
        CheckConstraint("validity = 'DAY'", name="live_orders_day_only"),
        CheckConstraint("qty > 0", name="live_orders_qty_positive"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id"), index=True)
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposals.id"), index=True)
    proposal_line_id: Mapped[int] = mapped_column(ForeignKey("proposal_lines.id"))
    idempotency_key: Mapped[str] = mapped_column(String(80), unique=True)
    tag: Mapped[str] = mapped_column(String(20), unique=True)
    broker_order_id: Mapped[str | None] = mapped_column(String(40), unique=True)
    status: Mapped[str] = mapped_column(String(20))
    symbol: Mapped[str] = mapped_column(String(40))
    exchange: Mapped[str] = mapped_column(String(10))
    side: Mapped[str] = mapped_column(String(4))
    qty: Mapped[int] = mapped_column(Integer)
    filled_qty: Mapped[int] = mapped_column(Integer, default=0)
    order_type: Mapped[str] = mapped_column(String(10), default="LIMIT")
    product: Mapped[str] = mapped_column(String(10), default="CNC")
    validity: Mapped[str] = mapped_column(String(10), default="DAY")
    limit_price: Mapped[Decimal] = mapped_column(Money)
    avg_fill_price: Mapped[Decimal | None] = mapped_column(Money)
    checks: Mapped[Any] = mapped_column(JSON, nullable=True)
    status_message: Mapped[str] = mapped_column(Text, default="")
    prepared_by: Mapped[str] = mapped_column(String(100))
    prepared_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    confirmed_by: Mapped[str | None] = mapped_column(String(100))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class LiveOrderEvent(Base):
    __tablename__ = "live_order_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    live_order_id: Mapped[int] = mapped_column(ForeignKey("live_orders.id"), index=True)
    status: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(Text, default="")
    actor: Mapped[str] = mapped_column(String(100))
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PaperFill(Base):
    __tablename__ = "paper_fills"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id"), index=True)
    symbol: Mapped[str] = mapped_column(String(40))
    side: Mapped[str] = mapped_column(String(4))
    qty: Mapped[int] = mapped_column(Integer)
    price: Mapped[Decimal] = mapped_column(Money)
    ltp_at_fill: Mapped[Decimal] = mapped_column(Money)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class TradingHalt(Base):
    """Kill switch: portfolio_id NULL means a global halt."""

    __tablename__ = "trading_halts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    portfolio_id: Mapped[int | None] = mapped_column(ForeignKey("portfolios.id"))
    reason: Mapped[str] = mapped_column(Text)
    by: Mapped[str] = mapped_column("by", String(100))
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    resumed_by: Mapped[str | None] = mapped_column(String(100))
    resumed_at: Mapped[datetime | None] = mapped_column(DateTime)


class ReconBreak(Base):
    """A mismatch between our ledger and the broker (PRD §9.5). While any is open, the portfolio
    can't get new proposals."""

    __tablename__ = "recon_breaks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id"), index=True)
    sync_run_id: Mapped[int | None] = mapped_column(ForeignKey("sync_runs.id"))
    kind: Mapped[str] = mapped_column(String(30))  # quantity | avg_price | cash | trade
    symbol: Mapped[str | None] = mapped_column(String(40))
    expected: Mapped[str] = mapped_column(String(60), default="")
    actual: Mapped[str] = mapped_column(String(60), default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    opened_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    resolved_by: Mapped[str | None] = mapped_column(String(100))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    resolution: Mapped[str] = mapped_column(Text, default="")


class CorporateActionRow(Base):
    """Splits and bonuses (PRD §7 corporate_actions). Applies to every portfolio holding the stock.
    Entered by hand until a data source is chosen (PRD §13.3)."""

    __tablename__ = "corporate_actions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(40), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # split | bonus
    ex_date: Mapped[date] = mapped_column(Date)
    ratio_new: Mapped[int] = mapped_column(Integer)
    ratio_old: Mapped[int] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# ---------------------------------------------------------------- research (management upgrade)
# Every research row carries `source`: "manual", "upload", "sample" (fictional demo data, labelled
# on screen), "ecodata" or "ai" (AI-extracted, needs human review). Nothing unlabelled.

class Company(Base):
    __tablename__ = "companies"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    exchange: Mapped[str] = mapped_column(String(10), default="NSE")
    country: Mapped[str] = mapped_column(String(2), default="IN")
    sector: Mapped[str] = mapped_column(String(100), default="")
    industry: Mapped[str] = mapped_column(String(100), default="")
    business_model: Mapped[str] = mapped_column(Text, default="")
    competitive_advantages: Mapped[str] = mapped_column(Text, default="")
    key_risks: Mapped[str] = mapped_column(Text, default="")
    shares_outstanding: Mapped[int | None] = mapped_column(BigInteger)
    benchmark: Mapped[str | None] = mapped_column(String(40))  # symbol used for relative moves
    source: Mapped[str] = mapped_column(String(20), default="manual")
    updated_by: Mapped[str] = mapped_column(String(100), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class CompanySegment(Base):
    """Revenue by business segment for one period (for business-model comparisons)."""

    __tablename__ = "company_segments"
    __table_args__ = (UniqueConstraint("symbol", "period", "segment"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(40), index=True)
    period: Mapped[str] = mapped_column(String(20))  # e.g. FY2026
    segment: Mapped[str] = mapped_column(String(100))
    revenue: Mapped[Decimal] = mapped_column(Money)  # ₹ crore
    source: Mapped[str] = mapped_column(String(20), default="manual")


class Financial(Base):
    """One reporting period. Amounts in ₹ crore; EPS in ₹ per share."""

    __tablename__ = "financials"
    __table_args__ = (UniqueConstraint("symbol", "period_end", "period_type"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(40), index=True)
    period_end: Mapped[date] = mapped_column(Date)
    period_type: Mapped[str] = mapped_column(String(2))  # Q | FY
    label: Mapped[str] = mapped_column(String(20), default="")  # e.g. Q2 FY27
    revenue: Mapped[Decimal | None] = mapped_column(Money)
    ebitda: Mapped[Decimal | None] = mapped_column(Money)
    net_profit: Mapped[Decimal | None] = mapped_column(Money)
    eps: Mapped[Decimal | None] = mapped_column(Money)
    total_assets: Mapped[Decimal | None] = mapped_column(Money)
    equity: Mapped[Decimal | None] = mapped_column(Money)
    debt: Mapped[Decimal | None] = mapped_column(Money)
    operating_cash_flow: Mapped[Decimal | None] = mapped_column(Money)
    dividend_per_share: Mapped[Decimal | None] = mapped_column(Money)
    source: Mapped[str] = mapped_column(String(20), default="manual")


class CorporateEvent(Base):
    """Something investors react to: results, dividend, guidance, news, AGM, rating change.
    `expected` and `actual` hold the market expectation and the outcome for the same `metric`."""

    __tablename__ = "corporate_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(40), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # results | dividend | guidance | news | agm | other
    event_date: Mapped[date] = mapped_column(Date)
    title: Mapped[str] = mapped_column(String(300))
    detail: Mapped[str] = mapped_column(Text, default="")
    metric: Mapped[str] = mapped_column(String(60), default="")  # e.g. eps, revenue, dps
    expected: Mapped[Decimal | None] = mapped_column(Money)
    actual: Mapped[Decimal | None] = mapped_column(Money)
    url: Mapped[str] = mapped_column(String(500), default="")
    source: Mapped[str] = mapped_column(String(20), default="manual")
    created_by: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class NewsItem(Base):
    __tablename__ = "news_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(40), index=True)
    published_at: Mapped[datetime] = mapped_column(DateTime)
    headline: Mapped[str] = mapped_column(String(500))
    summary: Mapped[str] = mapped_column(Text, default="")
    publisher: Mapped[str] = mapped_column(String(100), default="")
    url: Mapped[str] = mapped_column(String(500), default="")
    source: Mapped[str] = mapped_column(String(20), default="manual")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Transcript(Base):
    __tablename__ = "transcripts"
    __table_args__ = (UniqueConstraint("symbol", "period"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(40), index=True)
    period: Mapped[str] = mapped_column(String(20))  # e.g. Q2 FY27
    call_date: Mapped[date] = mapped_column(Date)
    media: Mapped[str] = mapped_column(String(10), default="text")  # text | audio | video
    source_url: Mapped[str] = mapped_column(String(500), default="")
    text: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text, default="")
    summary_by: Mapped[str] = mapped_column(String(20), default="")  # rules | ai | analyst
    source: Mapped[str] = mapped_column(String(20), default="upload")
    uploaded_by: Mapped[str] = mapped_column(String(100), default="")
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Commitment(Base):
    """A forward-looking promise made by management, tracked until it is judged."""

    __tablename__ = "commitments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(40), index=True)
    transcript_id: Mapped[int | None] = mapped_column(ForeignKey("transcripts.id"))
    statement: Mapped[str] = mapped_column(Text)
    topic: Mapped[str] = mapped_column(String(30), default="other")
    metric: Mapped[str] = mapped_column(String(60), default="")
    baseline: Mapped[Decimal | None] = mapped_column(Money)
    target: Mapped[Decimal | None] = mapped_column(Money)
    unit: Mapped[str] = mapped_column(String(20), default="")
    made_on: Mapped[date] = mapped_column(Date)
    due_by: Mapped[date | None] = mapped_column(Date)
    # candidate (extracted, unconfirmed) | open | achieved | partly | missed | withdrawn
    status: Mapped[str] = mapped_column(String(12), default="candidate")
    actual: Mapped[Decimal | None] = mapped_column(Money)
    evidence: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[str] = mapped_column(String(10), default="")  # high | medium | low
    extracted_by: Mapped[str] = mapped_column(String(10), default="manual")  # rules | ai | manual
    reviewed_by: Mapped[str | None] = mapped_column(String(100))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)


class TaxRule(Base):
    """Versioned capital-gains rules for listed equity. The latest row effective on a sale date
    applies. Must be verified by a chartered accountant (verified_by)."""

    __tablename__ = "tax_rules"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    effective_from: Mapped[date] = mapped_column(Date)
    long_term_min_days: Mapped[int] = mapped_column(Integer)  # held MORE than this = long-term
    stcg_rate_pct: Mapped[Decimal] = mapped_column(Money)
    ltcg_rate_pct: Mapped[Decimal] = mapped_column(Money)
    ltcg_exemption: Mapped[Decimal] = mapped_column(Money)  # per financial year, ₹
    cess_pct: Mapped[Decimal] = mapped_column(Money)
    notes: Mapped[str] = mapped_column(Text, default="")
    source_reference: Mapped[str] = mapped_column(String(300), default="")
    verified_by: Mapped[str | None] = mapped_column(String(100))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

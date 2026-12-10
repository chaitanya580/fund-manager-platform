"""Loads a portfolio from the database and values it. Shared by the API routes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.broker.base import Broker, BrokerError, TokenExpired
from app.broker.kite import KiteBroker
from app.broker.mock import MockBroker
from app.config import get_settings
from app.domain.ledger import CorporateAction, Ledger, LedgerTrade
from app.domain.money import ZERO
from app.domain.valuation import Valuation, trade_cash_flow, value_portfolio
from app.models import (BrokerAccount, BrokerSession, CashMovement, CorporateActionRow, PaperFill,
                        Portfolio,
                        TargetAllocation, Trade, utcnow)
from app.security import TokenCipher

CASH_SIGN = {"deposit": 1, "dividend": 1, "withdrawal": -1, "charge": -1}

_mock = MockBroker()


def mock_broker() -> MockBroker:
    return _mock


def ledger_trades(db: Session, portfolio_id: int) -> list[LedgerTrade]:
    rows = db.scalars(select(Trade).where(Trade.portfolio_id == portfolio_id)
                      .order_by(Trade.trade_date, Trade.id))
    return [LedgerTrade(t.broker_trade_id, t.symbol, t.side, t.qty, t.price, t.trade_date,
                        t.charges) for t in rows]


def cash_balance(db: Session, portfolio_id: int, trades: list[LedgerTrade]) -> Decimal:
    moves = sum((CASH_SIGN[m.kind] * m.amount for m in db.scalars(
        select(CashMovement).where(CashMovement.portfolio_id == portfolio_id))), ZERO)
    return moves + trade_cash_flow(trades)


def current_targets(db: Session, portfolio_id: int) -> tuple[int, dict[str, Decimal]]:
    version = db.scalar(select(func.max(TargetAllocation.version))
                        .where(TargetAllocation.portfolio_id == portfolio_id)) or 0
    rows = db.scalars(select(TargetAllocation).where(
        TargetAllocation.portfolio_id == portfolio_id, TargetAllocation.version == version))
    return version, {r.symbol: r.target_pct for r in rows}


def live_broker_session(db: Session, portfolio: Portfolio) -> BrokerSession | None:
    if not portfolio.broker_account_id:
        return None
    return db.scalar(select(BrokerSession).where(
        BrokerSession.broker_account_id == portfolio.broker_account_id,
        BrokerSession.revoked.is_(False), BrokerSession.valid_until > utcnow(),
    ).order_by(BrokerSession.login_at.desc()).limit(1))


def broker_for(db: Session, portfolio: Portfolio) -> tuple[Broker | None, str]:
    """The broker to price this portfolio with, and a status word for the screen."""
    s = get_settings()
    if s.broker == "mock":
        return mock_broker(), "mock"
    sess = live_broker_session(db, portfolio)
    if sess is None:
        return None, "login_required"
    token = TokenCipher(s.token_enc_key).decrypt(sess.access_token_enc)
    return KiteBroker(s.kite_api_key, token), "kite"


@dataclass
class PortfolioState:
    portfolio: Portfolio
    ledger: Ledger
    trades: list[LedgerTrade]
    cash: Decimal
    target_version: int
    valuation: Valuation
    price_source: str
    price_error: str | None
    priced_at: datetime


def corporate_actions(db: Session) -> list[CorporateAction]:
    return [CorporateAction(f"CA{a.id}", a.symbol, a.kind, a.ex_date, a.ratio_new, a.ratio_old)
            for a in db.scalars(select(CorporateActionRow).order_by(CorporateActionRow.ex_date))]


def paper_trades(db: Session, portfolio_id: int) -> list[LedgerTrade]:
    rows = db.scalars(select(PaperFill).where(PaperFill.portfolio_id == portfolio_id)
                      .order_by(PaperFill.at, PaperFill.id))
    return [LedgerTrade(f"paper-{f.id}", f.symbol, f.side, f.qty, f.price, f.at.date())
            for f in rows]


def load_state(db: Session, portfolio: Portfolio, paper: bool = False) -> PortfolioState:
    """paper=True: the real ledger plus simulated paper fills (the "paper book")."""
    trades = ledger_trades(db, portfolio.id)
    if paper:
        trades = trades + paper_trades(db, portfolio.id)
    ledger = Ledger.from_trades(trades, actions=corporate_actions(db))
    cash = cash_balance(db, portfolio.id, trades)
    version, targets = current_targets(db, portfolio.id)
    symbols = sorted({p.symbol for p in ledger.positions()} | set(targets))
    broker, source = broker_for(db, portfolio)
    prices: dict[str, Decimal] = {}
    error = None
    if broker is not None and symbols:
        try:
            prices = broker.ltp(symbols)
        except TokenExpired:
            source, error = "login_required", "Zerodha session expired; log in again."
            if portfolio.broker_account_id:
                acct = db.get(BrokerAccount, portfolio.broker_account_id)
                acct.status = "expired"
                db.commit()
        except BrokerError as e:
            error = str(e)
    elif broker is None:
        error = "No live Zerodha session; holdings are valued at cost."
    valuation = value_portfolio(ledger.positions(include_closed=True), prices, cash, targets,
                                portfolio.cash_target_pct, portfolio.rebalance_band_pp)
    return PortfolioState(portfolio, ledger, trades, cash, version, valuation, source, error,
                          utcnow())

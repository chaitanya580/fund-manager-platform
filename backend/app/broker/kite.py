"""Zerodha Kite Connect v3 adapter, read-only.

Only endpoints listed as [Verified] in PRD §4 are used:
  login     https://kite.zerodha.com/connect/login?v=3&api_key=...
  POST      /session/token   (checksum = SHA-256(api_key + request_token + api_secret))
  GET       /portfolio/holdings
  GET       /quote/ltp?i=EXCHANGE:SYMBOL   (1 request/second; up to 1,000 instruments)
Requests carry "X-Kite-Version: 3" and "Authorization: token api_key:access_token".
  GET       /trades                       (today's executed trades)
  GET       /instruments/:exchange        (instrument master CSV, for instrument tokens)
  GET       /instruments/historical/:instrument_token/day?from=&to=   (3 requests/second)
  GET       /portfolio/positions          (net and day positions)
  GET       /orders                       (today's orders, with our tag)
  GET       /user/margins                 (funds; equity.net = available margin)
  POST      /orders/regular               (place_order: LIMIT, CNC, DAY only; see app/live.py)
Routes and field names were checked against PRD §4 and Zerodha's official pykiteconnect client
and kiteconnect-mocks sample responses (Dec 2026). They have NOT been exercised against a real
account. place_order is only reachable through app/live.py, which refuses unless
FMP_LIVE_ORDERS_ENABLED is on and an authorised person has confirmed the ticket.
"""

from __future__ import annotations

import csv
import hashlib
import io
import threading
import time
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import httpx

from app.broker.base import BrokerError, BrokerHolding, OrderUnknown, TokenExpired

API = "https://api.kite.trade"
LOGIN = "https://kite.zerodha.com/connect/login"
IST = ZoneInfo("Asia/Kolkata")


def login_url(api_key: str, state: str) -> str:
    # redirect_params is echoed back to our redirect URL, carrying our anti-forgery state.
    return f"{LOGIN}?{urlencode({'v': 3, 'api_key': api_key, 'redirect_params': urlencode({'state': state})})}"


def checksum(api_key: str, request_token: str, api_secret: str) -> str:
    return hashlib.sha256((api_key + request_token + api_secret).encode()).hexdigest()


def token_valid_until(login_at: datetime) -> datetime:
    """Access tokens expire at 06:00 IST the next day [Verified]. Returns naive UTC."""
    local = login_at.replace(tzinfo=UTC).astimezone(IST)
    expiry = local.replace(hour=6, minute=0, second=0, microsecond=0)
    if local >= expiry:
        expiry += timedelta(days=1)
    return expiry.astimezone(UTC).replace(tzinfo=None)


def _unwrap(resp: httpx.Response):
    try:
        body = resp.json()
    except ValueError:
        body = {}
    if resp.status_code == 403 or body.get("error_type") == "TokenException":
        raise TokenExpired(body.get("message", "Kite session expired; log in again"))
    if resp.status_code >= 400 or body.get("status") != "success":
        raise BrokerError(f"Kite {resp.status_code}: {body.get('message', resp.text[:200])}")
    return body["data"]


def exchange_request_token(api_key: str, api_secret: str, request_token: str,
                           client: httpx.Client | None = None) -> dict:
    c = client or httpx.Client(timeout=10)
    resp = c.post(f"{API}/session/token", headers={"X-Kite-Version": "3"}, data={
        "api_key": api_key, "request_token": request_token,
        "checksum": checksum(api_key, request_token, api_secret)})
    return _unwrap(resp)


class _QuoteThrottle:
    """Quote endpoints allow 1 request/second per api_key [Verified]; space calls out."""

    def __init__(self, min_gap: float = 1.05):
        self._lock = threading.Lock()
        self._last = 0.0
        self._gap = min_gap

    def wait(self) -> None:
        with self._lock:
            delay = self._last + self._gap - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            self._last = time.monotonic()


_quote_throttle = _QuoteThrottle()
_hist_throttle = _QuoteThrottle(0.35)  # historical: 3 requests/second


class KiteBroker:
    name = "kite"

    def __init__(self, api_key: str, access_token: str, client: httpx.Client | None = None):
        self._c = client or httpx.Client(base_url=API, timeout=10)
        self._h = {"X-Kite-Version": "3", "Authorization": f"token {api_key}:{access_token}"}

    def _get(self, path: str, params=None):
        try:
            return _unwrap(self._c.get(path, params=params, headers=self._h))
        except httpx.HTTPError as e:
            raise BrokerError(f"Kite unreachable: {e}") from e

    def ltp(self, symbols: list[str], exchange: str = "NSE") -> dict[str, Decimal]:
        out: dict[str, Decimal] = {}
        for i in range(0, len(symbols), 1000):
            chunk = symbols[i:i + 1000]
            _quote_throttle.wait()
            data = self._get("/quote/ltp", params=[("i", f"{exchange}:{s}") for s in chunk])
            for key, q in data.items():
                out[key.split(":", 1)[1]] = Decimal(str(q["last_price"]))
        return out

    def holdings(self) -> list[BrokerHolding]:
        return [
            BrokerHolding(
                symbol=h["tradingsymbol"], exchange=h["exchange"], isin=h.get("isin", ""),
                quantity=int(h.get("quantity", 0)), t1_quantity=int(h.get("t1_quantity", 0)),
                used_quantity=int(h.get("used_quantity", 0)),
                collateral_quantity=int(h.get("collateral_quantity", 0)),
                average_price=Decimal(str(h["average_price"])),
                last_price=Decimal(str(h["last_price"])),
            )
            for h in self._get("/portfolio/holdings")
        ]

    def trades(self) -> list[dict]:
        """Today's executed trades (Kite returns only the current day)."""
        return [
            {"trade_id": str(t["trade_id"]), "order_id": str(t.get("order_id", "")),
             "symbol": t["tradingsymbol"], "exchange": t["exchange"],
             "side": t["transaction_type"], "qty": int(t["quantity"]),
             "price": Decimal(str(t["average_price"])),
             "time": t.get("fill_timestamp") or t.get("exchange_timestamp")}
            for t in self._get("/trades")
        ]

    def _post(self, path: str, data: dict):
        try:
            resp = self._c.post(path, data=data, headers=self._h)
        except httpx.HTTPError as e:
            # A timeout after sending is ambiguous: the order may exist. Callers must look it up
            # by tag before any retry (PRD §9.3).
            raise OrderUnknown(f"Kite did not answer: {type(e).__name__}") from e
        if resp.status_code in (502, 503, 504):
            raise OrderUnknown(f"Kite {resp.status_code}: order state unknown")
        return _unwrap(resp)

    def positions(self) -> list[dict]:
        data = self._get("/portfolio/positions")
        out = []
        for bucket in ("net", "day"):
            for p in data.get(bucket, []):
                out.append({
                    "bucket": bucket, "symbol": p["tradingsymbol"], "exchange": p["exchange"],
                    "product": p.get("product", ""), "quantity": int(p.get("quantity", 0)),
                    "overnight_quantity": int(p.get("overnight_quantity", 0)),
                    "average_price": Decimal(str(p.get("average_price", 0))),
                    "last_price": Decimal(str(p.get("last_price", 0))),
                    "pnl": Decimal(str(p.get("pnl", 0))),
                    "realised": Decimal(str(p.get("realised", 0))),
                    "unrealised": Decimal(str(p.get("unrealised", 0)))})
        return out

    def orders(self) -> list[dict]:
        return [{
            "order_id": str(o["order_id"]), "status": o.get("status", ""),
            "status_message": o.get("status_message") or "", "tag": o.get("tag") or "",
            "symbol": o["tradingsymbol"], "exchange": o["exchange"],
            "side": o["transaction_type"], "order_type": o.get("order_type", ""),
            "product": o.get("product", ""), "variety": o.get("variety", ""),
            "quantity": int(o.get("quantity", 0)), "filled_quantity": int(o.get("filled_quantity", 0)),
            "pending_quantity": int(o.get("pending_quantity", 0)),
            "price": Decimal(str(o.get("price") or 0)),
            "average_price": Decimal(str(o.get("average_price") or 0)),
            "time": o.get("order_timestamp")} for o in self._get("/orders")]

    def margins(self) -> dict:
        eq = self._get("/user/margins").get("equity", {})
        av = eq.get("available", {})
        return {"net": Decimal(str(eq.get("net", 0))),
                "cash": Decimal(str(av.get("cash", 0))),
                "live_balance": Decimal(str(av.get("live_balance", 0))),
                "collateral": Decimal(str(av.get("collateral", 0)))}

    def place_order(self, *, symbol: str, exchange: str, side: str, qty: int, price: Decimal,
                    tag: str) -> str:
        """Regular LIMIT / CNC / DAY order. Returns Kite's order_id. A successful response means
        Kite accepted the request, NOT that the order executed [Verified, PRD §4]."""
        if side not in ("BUY", "SELL") or qty <= 0 or price <= 0 or not tag.isalnum() \
                or len(tag) > 20:
            raise BrokerError("invalid order")
        data = self._post("/orders/regular", {
            "tradingsymbol": symbol, "exchange": exchange, "transaction_type": side,
            "order_type": "LIMIT", "quantity": qty, "product": "CNC", "price": str(price),
            "validity": "DAY", "tag": tag})
        return str(data["order_id"])

    def _token(self, symbol: str, exchange: str) -> int:
        key = (exchange, symbol)
        if key not in _instrument_tokens:
            resp = self._c.get(f"/instruments/{exchange}", headers=self._h)
            if resp.status_code >= 400:
                _unwrap(resp)
            for row in csv.DictReader(io.StringIO(resp.text)):
                _instrument_tokens[(row["exchange"], row["tradingsymbol"])] = int(
                    row["instrument_token"])
        if key not in _instrument_tokens:
            raise BrokerError(f"{exchange}:{symbol} not in the instrument master")
        return _instrument_tokens[key]

    def daily_candles(self, symbol: str, start: date, end: date, exchange: str = "NSE"):
        """[(day, open, high, low, close, volume)]. The docs don't state the maximum range per
        request, so ask for at most 365 days at a time."""
        token = self._token(symbol, exchange)
        out = []
        frm = start
        while frm <= end:
            to = min(frm + timedelta(days=364), end)
            _hist_throttle.wait()
            data = self._get(f"/instruments/historical/{token}/day",
                             params={"from": frm.isoformat(), "to": to.isoformat()})
            for ts, o, h, lo, c, v in data["candles"]:
                out.append((datetime.fromisoformat(ts).date(), *(Decimal(str(x))
                                                                  for x in (o, h, lo, c)), int(v)))
            frm = to + timedelta(days=1)
        return out


_instrument_tokens: dict[tuple[str, str], int] = {}

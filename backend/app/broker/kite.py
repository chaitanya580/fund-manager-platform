"""Zerodha Kite Connect v3 adapter, read-only.

Only endpoints listed as [Verified] in PRD §4 are used:
  login     https://kite.zerodha.com/connect/login?v=3&api_key=...
  POST      /session/token   (checksum = SHA-256(api_key + request_token + api_secret))
  GET       /portfolio/holdings
  GET       /quote/ltp?i=EXCHANGE:SYMBOL   (1 request/second; up to 1,000 instruments)
Requests carry "X-Kite-Version: 3" and "Authorization: token api_key:access_token".
No order endpoint is implemented: orders are paper-only until the PRD's Gate 3.
"""

from __future__ import annotations

import hashlib
import threading
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import httpx

from app.broker.base import BrokerError, BrokerHolding, TokenExpired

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

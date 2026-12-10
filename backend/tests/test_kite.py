import hashlib
from datetime import datetime
from decimal import Decimal

import httpx
import pytest

from app.broker import kite
from app.broker.base import TokenExpired


def test_checksum_and_login_url():
    assert kite.checksum("k", "r", "s") == hashlib.sha256(b"krs").hexdigest()
    url = kite.login_url("abc", "xyz")
    assert url.startswith("https://kite.zerodha.com/connect/login?v=3&api_key=abc")
    assert "redirect_params=state%3Dxyz" in url


@pytest.mark.parametrize("login_utc, expiry_utc", [
    (datetime(2026, 12, 10, 3, 0), datetime(2026, 12, 11, 0, 30)),   # 08:30 IST -> next 06:00 IST
    (datetime(2026, 12, 9, 23, 0), datetime(2026, 12, 10, 0, 30)),   # 04:30 IST -> same day 06:00
])
def test_token_expires_6am_ist(login_utc, expiry_utc):
    assert kite.token_valid_until(login_utc) == expiry_utc


def _client(handler):
    return httpx.Client(base_url=kite.API, transport=httpx.MockTransport(handler))


def test_ltp_and_holdings_parsing(monkeypatch):
    monkeypatch.setattr(kite._quote_throttle, "wait", lambda: None)

    def handler(req: httpx.Request):
        assert req.headers["Authorization"] == "token key:tok"
        assert req.headers["X-Kite-Version"] == "3"
        if req.url.path == "/quote/ltp":
            assert req.url.params.get_list("i") == ["NSE:INFY", "NSE:TCS"]
            return httpx.Response(200, json={"status": "success", "data": {
                "NSE:INFY": {"instrument_token": 1, "last_price": 1512.35},
                "NSE:TCS": {"instrument_token": 2, "last_price": 3999.1}}})
        return httpx.Response(200, json={"status": "success", "data": [{
            "tradingsymbol": "INFY", "exchange": "NSE", "isin": "INE009A01021", "quantity": 10,
            "t1_quantity": 2, "used_quantity": 1, "collateral_quantity": 0,
            "average_price": 1400.5, "last_price": 1512.35}]})

    b = kite.KiteBroker("key", "tok", client=_client(handler))
    assert b.ltp(["INFY", "TCS"]) == {"INFY": Decimal("1512.35"), "TCS": Decimal("3999.1")}
    [h] = b.holdings()
    assert (h.total_quantity, h.free_quantity, h.average_price) == (12, 9, Decimal("1400.5"))


def test_token_exception_is_distinct():
    b = kite.KiteBroker("k", "t", client=_client(lambda r: httpx.Response(
        403, json={"status": "error", "error_type": "TokenException", "message": "expired"})))
    with pytest.raises(TokenExpired):
        b.holdings()

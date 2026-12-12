"""EcoData connector (Phase 6).

[Verified] Nothing about EcoData's API was available when this was written: no documentation, base
URL or credentials. So this module assumes no endpoint paths. It is a thin, configurable client:

* FMP_ECODATA_URL       base URL (https)
* FMP_ECODATA_KEY       API key, sent as "<FMP_ECODATA_AUTH_SCHEME> <key>" in FMP_ECODATA_AUTH_HEADER
* FMP_ECODATA_ENDPOINTS JSON object: kind -> path template containing {symbol}

[Assumption] Each endpoint returns JSON in the platform's record format (a list of records, or an
object {"data": [...]}), the same fields as the research CSV upload. If EcoData's own format
differs, a mapping goes in `MAPPERS` below once its documentation is available. Until then,
records that do not validate are reported, never guessed at.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from urllib.parse import quote

import httpx

from app.config import Settings

KINDS = ("profile", "financials", "events", "news", "segments", "prices")


class EcoDataError(RuntimeError):
    pass


@dataclass
class EcoDataConfig:
    url: str
    key: str
    header: str
    scheme: str
    endpoints: dict[str, str] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)

    @property
    def configured(self) -> bool:
        return not self.problems

    @classmethod
    def from_settings(cls, s: Settings) -> EcoDataConfig:
        problems: list[str] = []
        endpoints: dict[str, str] = {}
        url = s.ecodata_url.strip().rstrip("/")
        if not url:
            problems.append("FMP_ECODATA_URL is not set")
        elif not (url.startswith("https://") or url.startswith("http://localhost")
                  or url.startswith("http://127.0.0.1")):
            problems.append("FMP_ECODATA_URL must use https")
        if not s.ecodata_key:
            problems.append("FMP_ECODATA_KEY is not set")
        if not s.ecodata_endpoints.strip():
            problems.append("FMP_ECODATA_ENDPOINTS is not set (needs EcoData's API documentation)")
        else:
            try:
                raw = json.loads(s.ecodata_endpoints)
                if not isinstance(raw, dict):
                    raise ValueError
            except ValueError:
                problems.append("FMP_ECODATA_ENDPOINTS is not a JSON object")
                raw = {}
            for kind, path in raw.items():
                if kind not in KINDS:
                    problems.append(f"unknown kind '{kind}' (use {', '.join(KINDS)})")
                elif not isinstance(path, str) or "{symbol}" not in path:
                    problems.append(f"endpoint for '{kind}' must be a path containing {{symbol}}")
                else:
                    endpoints[kind] = path
        return cls(url, s.ecodata_key, s.ecodata_auth_header, s.ecodata_auth_scheme, endpoints,
                   problems)


# kind -> function(record) -> record in the platform's format. Empty until EcoData's format is
# known; an identity mapping is used meanwhile.
MAPPERS: dict[str, object] = {}


class EcoDataClient:
    def __init__(self, cfg: EcoDataConfig, client: httpx.Client | None = None):
        if not cfg.configured:
            raise EcoDataError("EcoData is not configured: " + "; ".join(cfg.problems))
        self.cfg = cfg
        self._c = client or httpx.Client(timeout=20)

    def _headers(self) -> dict[str, str]:
        value = f"{self.cfg.scheme} {self.cfg.key}" if self.cfg.scheme else self.cfg.key
        return {self.cfg.header: value, "Accept": "application/json"}

    def fetch(self, kind: str, symbol: str) -> list[dict]:
        if kind not in self.cfg.endpoints:
            raise EcoDataError(f"no EcoData endpoint configured for '{kind}'")
        url = self.cfg.url + self.cfg.endpoints[kind].format(symbol=quote(symbol, safe=""))
        try:
            resp = self._c.get(url, headers=self._headers())
        except httpx.HTTPError as e:
            raise EcoDataError(f"EcoData unreachable: {type(e).__name__}") from e
        if resp.status_code in (401, 403):
            raise EcoDataError(f"EcoData refused the key (HTTP {resp.status_code})")
        if resp.status_code == 404:
            return []
        if resp.status_code >= 400:
            raise EcoDataError(f"EcoData HTTP {resp.status_code}")
        try:
            body = resp.json()
        except ValueError as e:
            raise EcoDataError("EcoData did not return JSON") from e
        if isinstance(body, dict) and "data" in body:
            body = body["data"]
        if isinstance(body, dict):  # a single record (e.g. a profile)
            body = [body]
        if not isinstance(body, list) or not all(isinstance(r, dict) for r in body):
            raise EcoDataError("EcoData response is not a list of records")
        mapper = MAPPERS.get(kind)
        return [mapper(r) for r in body] if callable(mapper) else body

"""Trigger rules (PRD F7, §5): pure evaluation on one closing price, plus a back-test.

A rule never orders anything. When it fires it raises an alert and, for trading rules, a DRAFT
proposal that people must still submit, approve and send.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

from app.domain import fib
from app.domain.money import HUNDRED, ZERO, D

Frac = Annotated[Decimal, Field(gt=0, le=1)]
Cool = Annotated[int, Field(ge=0, le=60)]


class GainRule(BaseModel):
    """Stock is up >= threshold % from average cost: propose selling a fraction."""
    type: Literal["gain"]
    symbol: str | None = None  # None = every holding
    threshold_pct: Annotated[Decimal, Field(gt=0, le=1000)]
    sell_fraction: Frac = D("0.25")
    cooldown_sessions: Cool = 5


class DrawdownRule(BaseModel):
    """Stock is down <= threshold % from average cost: alert only (averaging down needs a person
    to confirm the thesis)."""
    type: Literal["drawdown"]
    symbol: str | None = None
    threshold_pct: Annotated[Decimal, Field(lt=0, ge=-100)]
    cooldown_sessions: Cool = 5


class BandRule(BaseModel):
    """Any stock or cash outside the rebalance band: propose a threshold rebalance."""
    type: Literal["band"]
    cooldown_sessions: Cool = 5


class FibRule(BaseModel):
    """Fibonacci trigger on a swing the analyst picks by hand (PRD §5 default, auditable)."""
    type: Literal["fib"]
    symbol: str
    swing_low: Annotated[Decimal, Field(gt=0)]
    swing_high: Annotated[Decimal, Field(gt=0)]
    swing_low_date: date | None = None
    swing_high_date: date | None = None
    intent: Literal["entry", "profit", "risk_exit", "display"]
    sell_fraction: Frac = D("0.25")  # profit / risk_exit
    risk_pct: Annotated[Decimal, Field(gt=0, le=10)] = D("1")  # entry sizing
    cooldown_sessions: Cool = 5

    @model_validator(mode="after")
    def _swing(self):
        if self.swing_low >= self.swing_high:
            raise ValueError("swing_low must be below swing_high")
        return self


RuleParams = Annotated[GainRule | DrawdownRule | BandRule | FibRule, Field(discriminator="type")]
NEEDS_BACKTEST = {"gain", "fib"}  # rules that raise trade proposals from a price signal


@dataclass(frozen=True)
class Signal:
    symbol: str | None
    action: Literal["sell", "buy", "rebalance", "alert"]
    message: str
    inputs: dict


def evaluate(rule: BaseModel, holdings: dict[str, dict], closes: dict[str, Decimal],
             outside_band: list[str]) -> list[Signal]:
    """holdings: symbol -> {qty, avg_price}; closes: symbol -> closing (or last) price."""
    out: list[Signal] = []
    match rule:
        case GainRule() | DrawdownRule():
            for sym, h in holdings.items():
                if rule.symbol and sym != rule.symbol or not h["qty"] or sym not in closes:
                    continue
                chg = (closes[sym] - h["avg_price"]) / h["avg_price"] * HUNDRED
                hit = chg >= rule.threshold_pct if rule.type == "gain" else chg <= rule.threshold_pct
                if hit:
                    out.append(Signal(sym, "sell" if rule.type == "gain" else "alert",
                                      f"{sym} is {chg:+.2f}% from average cost "
                                      f"(rule: {'≥' if rule.type == 'gain' else '≤'} "
                                      f"{rule.threshold_pct:+}%)",
                                      {"close": str(closes[sym]), "avg_price": str(h["avg_price"]),
                                       "change_pct": f"{chg:.4f}"}))
        case BandRule():
            if outside_band:
                out.append(Signal(None, "rebalance", "Outside the rebalance band: "
                                  + ", ".join(outside_band), {"outside": outside_band}))
        case FibRule():
            c = closes.get(rule.symbol)
            if c is None or rule.intent == "display":
                return out
            z = fib.zone(c, rule.swing_low, rule.swing_high)
            lv = {k: str(v.quantize(D("0.01"))) for k, v in
                  fib.levels(rule.swing_low, rule.swing_high).items()}
            inputs = {"close": str(c), "zone": z, "levels": lv,
                      "swing": [str(rule.swing_low), str(rule.swing_high)]}
            if rule.intent == "entry" and z == "buy_zone":
                out.append(Signal(rule.symbol, "buy", f"{rule.symbol} closed at ₹{c} inside the "
                                  f"38.2–61.8% buy zone ({lv['61.8%']}–{lv['38.2%']})", inputs))
            elif rule.intent == "profit" and z == "above_target":
                out.append(Signal(rule.symbol, "sell", f"{rule.symbol} closed at ₹{c}, at or "
                                  f"above the 127.2% extension ({lv['127.2% ext']})", inputs))
            elif rule.intent == "risk_exit" and z == "invalidated":
                out.append(Signal(rule.symbol, "sell", f"{rule.symbol} closed at ₹{c}, below the "
                                  f"78.6% level ({lv['78.6%']}): swing broken", inputs))
    return out


# ------------------------------------------------------------------ back-test
def _max_drawdown(closes: list[Decimal]) -> Decimal:
    peak, worst = closes[0], ZERO
    for c in closes:
        peak = max(peak, c)
        worst = min(worst, (c - peak) / peak * HUNDRED)
    return worst


def backtest(rule: BaseModel, series: dict[str, list[tuple[date, Decimal]]],
             horizon: int = 20) -> dict:
    """Replay daily closes through the same evaluate() code. For each signal, measure the move
    over the next `horizon` sessions "in favour" of the action (a sell is right if the price then
    falls). Cost basis for gain/drawdown is the first close in the window (as if bought then).
    Cooldown applies as in live evaluation."""
    signals = []
    baseline = {}
    for sym, rows in series.items():
        if len(rows) < horizon + 2:
            continue
        closes = [c for _, c in rows]
        baseline[sym] = {"buy_hold_pct": f"{(closes[-1] / closes[0] - 1) * HUNDRED:.2f}",
                         "max_drawdown_pct": f"{_max_drawdown(closes):.2f}"}
        cost = closes[0]
        last_fire = -10**9
        for i, (day, c) in enumerate(rows):
            if i - last_fire <= getattr(rule, "cooldown_sessions", 0):
                continue
            sig = evaluate(rule, {sym: {"qty": 1, "avg_price": cost}}, {sym: c}, [])
            sig = [s for s in sig if s.symbol == sym and s.action in ("buy", "sell")]
            if not sig:
                continue
            last_fire = i
            if i + horizon >= len(rows):
                signals.append({"symbol": sym, "day": day.isoformat(), "action": sig[0].action,
                                "close": str(c), "forward_pct": None})
                continue
            fwd = (closes[i + horizon] / c - 1) * HUNDRED
            favour = -fwd if sig[0].action == "sell" else fwd
            signals.append({"symbol": sym, "day": day.isoformat(), "action": sig[0].action,
                            "close": str(c), "forward_pct": f"{fwd:.2f}",
                            "in_favour_pct": f"{favour:.2f}"})
    judged = [s for s in signals if s["forward_pct"] is not None]
    fav = [D(s["in_favour_pct"]) for s in judged]
    days = [d for rows in series.values() for d, _ in rows]
    return {
        "horizon": horizon, "sessions": max((len(r) for r in series.values()), default=0),
        "first_day": min(days).isoformat() if days else None,
        "last_day": max(days).isoformat() if days else None,
        "summary": {
            "signals": len(signals), "judged": len(judged),
            "hit_rate_pct": f"{sum(1 for f in fav if f > 0) / len(fav) * 100:.1f}" if fav else None,
            "avg_forward_in_favour_pct": f"{sum(fav) / len(fav):.2f}" if fav else None,
            "worst_forward_in_favour_pct": f"{min(fav):.2f}" if fav else None,
            "baseline": baseline,
        },
        "signals": signals[-200:],
    }

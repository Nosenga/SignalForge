"""Scale-out exit: close part of the trade at TP1, move the stop on the rest to entry, let it run to TP2.

Chosen in reports/target_study.md: on SignalForge's gold H4 setups, "half at 1R, break-even,
rest to 2R" won 59% of trades on the newest 2024-2026 data at about +0.23R per trade, and over
50% on older data. Configure it with SCALE_OUT, SCALE_OUT_R and SCALE_OUT_FRACTION (config.py).

Scoring rules (same as the study, conservative):
  * Each candle: the stop is checked first (SL before TP1, entry after TP1), then TP2, then TP1.
  * A candle touching both the stop and a target counts as the stop.
  * The stop moves to entry from the candle AFTER the one that reached TP1.
  * TP2 reached: R = fraction x TP1 R + (1 - fraction) x TP2 R  (1.5R for half at 1R, rest at 2R).
  * TP1 then back to entry: R = fraction x TP1 R  (+0.5R). Counts as a WIN.
  * Expiry after TP1: the banked part plus the rest at the last close.
"""
from typing import List, Optional

from config import settings


def applies(symbol: str, interval: str, scope: Optional[str] = None) -> bool:
    """True when the scale-out exit is switched on for this symbol and timeframe."""
    scope = settings.scale_out if scope is None else scope
    items = {s.strip().upper() for s in (scope or "").split(",") if s.strip()}
    return "ALL" in items or f"{symbol}:{interval}".upper() in items


def tp1_price(side: str, entry: float, sl: float, digits: int, r: Optional[float] = None) -> float:
    r = settings.scale_out_r if r is None else r
    sign = 1 if side == "BUY" else -1
    return round(entry + sign * r * abs(entry - sl), digits)


def score(candles: List, side: str, entry: float, sl: float, tp: float, tp1: Optional[float] = None,
          fraction: float = 0.5, expiry: Optional[int] = None) -> dict:
    """Score a signal on the candles that closed after it (oldest first).

    Returns result (WIN / LOSS / EXPIRED / OPEN), r, exit, index of the deciding candle (or None),
    tp1_index (candle that reached TP1, or None) and a short detail text."""
    sign = 1 if side == "BUY" else -1
    risk = abs(entry - sl) or 1e-12
    rr = sign * (tp - entry) / risk
    r1 = sign * (tp1 - entry) / risk if tp1 is not None else 0.0
    frac = fraction if tp1 is not None else 0.0
    stop, armed_at = sl, None

    def done(result, r, exit_price, k, detail):
        return {"result": result, "r": round(r, 2), "exit": exit_price, "index": k, "tp1_index": armed_at,
                "detail": detail}

    limit = len(candles) if expiry is None else min(len(candles), expiry)
    for k in range(limit):
        c = candles[k]
        hit_stop = c.low <= stop if sign > 0 else c.high >= stop
        hit_tp = c.high >= tp if sign > 0 else c.low <= tp
        if hit_stop:
            if armed_at is None:
                return done("LOSS", -1.0, sl, k, "hit SL")
            return done("WIN", frac * r1, entry, k, "TP1, then the rest closed at entry")
        if hit_tp:
            if tp1 is None:
                return done("WIN", rr, tp, k, "hit TP")
            return done("WIN", frac * r1 + (1 - frac) * rr, tp, k, "TP1, then TP2")
        if tp1 is not None and armed_at is None and (c.high >= tp1 if sign > 0 else c.low <= tp1):
            armed_at = k
            stop = entry
    if expiry is not None and len(candles) >= expiry:
        last = candles[expiry - 1].close
        rest = sign * (last - entry) / risk
        if armed_at is None:
            return done("EXPIRED", rest, last, expiry - 1, "expired without hitting TP or SL")
        return done("EXPIRED", frac * r1 + (1 - frac) * rest, last, expiry - 1,
                    "TP1, then the rest expired")
    return {"result": "OPEN", "r": 0.0, "exit": None, "index": None, "tp1_index": armed_at, "detail": ""}

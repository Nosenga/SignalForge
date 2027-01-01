"""EMA trend strategy, two setups, any timeframe (H1 and M15 by default).

  Trend filter : EMA200
  CROSS BUY    : EMA20 crosses above EMA50 on the last closed bar,
                 close > EMA200 and RSI14 > 50
  PULLBACK BUY : trend already up (EMA20 > EMA50 > EMA200), the bar dips to
                 touch EMA20 (low <= EMA20) but closes back above it as a
                 bullish candle, RSI14 > 50. Not repeated within 5 bars.
  SELL         : mirror image of both setups
  Stop loss    : 1.5 x ATR14 from entry
  Take profit  : 2 x the stop-loss distance (1:2 risk/reward)
  Entry        : close of the signal bar (market order on the next bar)
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional

from indicators import atr, ema, rsi
from market_data.base import Candle

FAST, SLOW, TREND = 20, 50, 200
RSI_PERIOD, ATR_PERIOD = 14, 14
SL_ATR_MULT = 1.5
RR = 2.0
PULLBACK_COOLDOWN = 5          # bars between two pullback signals in the same direction

MIN_BARS = TREND + 50          # minimum history to evaluate at all
FETCH_BARS = 2000              # 1 API credit regardless of size; long history = accurate EMA200 + backfill

SETUP_NAMES = {"cross": "EMA_Trend", "pullback": "EMA_Pullback"}
TF_NAMES = {"5min": "M5", "15min": "M15", "30min": "M30", "1h": "H1", "4h": "H4", "1d": "D1"}


def strategy_name(setup: str, interval: str) -> str:
    """e.g. ("cross", "1h") -> "EMA_Trend_H1", ("pullback", "15min") -> "EMA_Pullback_M15"."""
    return f"{SETUP_NAMES[setup]}_{TF_NAMES.get(interval, interval)}"


@dataclass
class Evaluation:
    bar_time: datetime                 # open time of the evaluated bar (UTC)
    side: Optional[str] = None         # "BUY", "SELL" or None
    setup: Optional[str] = None        # "cross" or "pullback"
    entry: Optional[float] = None
    sl: Optional[float] = None
    tp: Optional[float] = None
    trend: str = "flat"                # "up" / "down" / "flat"
    indicators: Dict[str, float] = field(default_factory=dict)
    reason: str = ""


def compute(candles: List[Candle]) -> Dict[str, list]:
    closes = [c.close for c in candles]
    return {
        "ema20": ema(closes, FAST),
        "ema50": ema(closes, SLOW),
        "ema200": ema(closes, TREND),
        "rsi": rsi(closes, RSI_PERIOD),
        "atr": atr([c.high for c in candles], [c.low for c in candles], closes, ATR_PERIOD),
    }


def evaluate(candles: List[Candle], digits: int) -> Evaluation:
    """Evaluate the last candle. Candles must be closed bars, oldest first."""
    if len(candles) < MIN_BARS:
        raise ValueError(f"Need at least {MIN_BARS} closed candles, got {len(candles)}")
    return evaluate_at(candles, digits, len(candles) - 1, compute(candles))


def _pullback_raw(candles, i, ind, side) -> bool:
    c = candles[i]
    ef, es, et, r = ind["ema20"][i], ind["ema50"][i], ind["ema200"][i], ind["rsi"][i]
    if None in (ef, es, et, r):
        return False
    if side == "BUY":
        return ef > es > et and c.close > et and c.low <= ef < c.close and c.close > c.open and r > 50
    return ef < es < et and c.close < et and c.high >= ef > c.close and c.close < c.open and r < 50


def evaluate_at(candles: List[Candle], digits: int, i: int, ind: Dict[str, list]) -> Evaluation:
    e_fast, e_slow, e_trend, r, a = ind["ema20"], ind["ema50"], ind["ema200"], ind["rsi"], ind["atr"]
    close = candles[i].close
    values = {
        "close": round(close, digits),
        "ema20": round(e_fast[i], digits),
        "ema50": round(e_slow[i], digits),
        "ema200": round(e_trend[i], digits),
        "rsi14": round(r[i], 2),
        "atr14": round(a[i], digits),
    }
    trend = "up" if close > e_trend[i] else "down" if close < e_trend[i] else "flat"
    ev = Evaluation(bar_time=candles[i].time, trend=trend, indicators=values)

    crossed_up = e_fast[i - 1] <= e_slow[i - 1] and e_fast[i] > e_slow[i]
    crossed_down = e_fast[i - 1] >= e_slow[i - 1] and e_fast[i] < e_slow[i]

    if crossed_up and trend == "up" and r[i] > 50:
        ev.side, ev.setup = "BUY", "cross"
    elif crossed_down and trend == "down" and r[i] < 50:
        ev.side, ev.setup = "SELL", "cross"
    else:
        for side in ("BUY", "SELL"):
            if _pullback_raw(candles, i, ind, side) and not any(
                _pullback_raw(candles, j, ind, side) for j in range(max(1, i - PULLBACK_COOLDOWN), i)
            ):
                ev.side, ev.setup = side, "pullback"
                break

    if ev.side:
        sl_dist = SL_ATR_MULT * a[i]
        sign = 1 if ev.side == "BUY" else -1
        ev.entry = round(close, digits)
        ev.sl = round(close - sign * sl_dist, digits)
        ev.tp = round(close + sign * RR * sl_dist, digits)
        if ev.setup == "cross":
            ev.reason = (
                f"EMA20 crossed {'above' if sign > 0 else 'below'} EMA50, price "
                f"{'above' if sign > 0 else 'below'} EMA200, RSI {values['rsi14']}"
            )
        else:
            ev.reason = (
                f"Pullback to EMA20 in a {'rising' if sign > 0 else 'falling'} trend, "
                f"{'bullish' if sign > 0 else 'bearish'} close, RSI {values['rsi14']}"
            )
    elif crossed_up or crossed_down:
        ev.reason = "EMA cross filtered out by trend/RSI"
    else:
        if e_fast[i] > e_slow[i] > e_trend[i]:
            ev.reason = "Uptrend; waiting for a pullback to EMA20 or a fresh cross"
        elif e_fast[i] < e_slow[i] < e_trend[i]:
            ev.reason = "Downtrend; waiting for a pullback to EMA20 or a fresh cross"
        else:
            ev.reason = "No clear trend (EMAs mixed); waiting"
    return ev


def trend_lookup(htf_candles: List[Candle], htf_seconds: int):
    """Higher-timeframe trend at a given time, from the last CLOSED higher-TF candle.

    "up"   = close above EMA200 and EMA50 above EMA200
    "down" = close below EMA200 and EMA50 below EMA200
    else "flat" (or None when there isn't enough history).
    """
    import bisect
    from datetime import timedelta
    closes = [c.close for c in htf_candles]
    e50, e200 = ema(closes, SLOW), ema(closes, TREND)
    close_times = [c.time + timedelta(seconds=htf_seconds) for c in htf_candles]

    def at(t):
        k = bisect.bisect_right(close_times, t) - 1
        if k < 0 or e200[k] is None:
            return None
        if closes[k] > e200[k] and e50[k] > e200[k]:
            return "up"
        if closes[k] < e200[k] and e50[k] < e200[k]:
            return "down"
        return "flat"
    return at


def outcome(candles: List[Candle], i: int, ev: Evaluation) -> Dict:
    """What happened after a historical signal at bar i: first of SL or TP to be hit.

    If one candle touches both, it counts as a LOSS (conservative). Ignores spread.
    """
    for j in range(i + 1, len(candles)):
        c = candles[j]
        if ev.side == "BUY":
            hit_sl, hit_tp = c.low <= ev.sl, c.high >= ev.tp
        else:
            hit_sl, hit_tp = c.high >= ev.sl, c.low <= ev.tp
        if hit_sl:
            return {"result": "LOSS", "r": -1.0, "closed_time": c.time, "bars": j - i}
        if hit_tp:
            return {"result": "WIN", "r": RR, "closed_time": c.time, "bars": j - i}
    return {"result": "OPEN", "r": 0.0, "closed_time": None, "bars": len(candles) - 1 - i}

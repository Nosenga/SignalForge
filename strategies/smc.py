"""Smart money concepts setup: liquidity sweep -> break of structure -> FVG retest.

Objective rules (BUY shown; SELL is the exact mirror):

  1. Trend      : close above EMA200 (only buys in an uptrend).
  2. Swings     : a swing low/high is a 7-candle fractal (lowest/highest of the
                  3 candles either side). It only counts once those 3 candles
                  after it have closed, so nothing looks into the future.
  3. Sweep      : a candle wicks BELOW the latest swing low but CLOSES back
                  above it (stops below the low got taken). The target for the
                  break is the latest swing high at that moment.
                  A deeper sweep replaces the old one. A close below the sweep
                  low, or no break within 20 candles, cancels the setup.
  4. BOS        : a candle CLOSES above that swing high (break of structure).
  5. FVG        : the most recent bullish fair value gap formed between the
                  sweep and the BOS: candle k-1 high < candle k+1 low.
                  Zone = [high of k-1, low of k+1]. No FVG = no trade.
  6. Entry      : within 15 candles after the BOS, the first candle whose low
                  trades into the zone and which closes above the zone bottom.
                  Entry = that candle's close. A close below the zone bottom or
                  a new low under the sweep cancels the setup.
  7. Stop loss  : structure based: 0.25 x ATR14 below the sweep low (the
                  point where the idea is proven wrong). At least 1 x ATR14
                  away; setups needing more than 4 x ATR14 are skipped.
  8. Take profit: 2 x the stop-loss distance (1:2), same as the EMA setups.
"""
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from market_data.base import Candle
from strategies import ema_trend
from strategies.ema_trend import Evaluation, TF_NAMES

SWING_N = 3            # candles each side for a swing point
SWEEP_EXPIRY = 20      # candles allowed between sweep and BOS
RETEST_EXPIRY = 15     # candles allowed between BOS and FVG retest
SL_BUFFER_ATR = 0.25
MIN_SL_ATR = 1.0
MAX_SL_ATR = 4.0


def strategy_name(interval: str) -> str:
    return f"SMC_Sweep_{TF_NAMES.get(interval, interval)}"


@dataclass
class _C:              # minimal candle, so SELL logic can reuse BUY code on mirrored prices
    open: float
    high: float
    low: float
    close: float


def _mirror(candles: List[Candle]) -> List[_C]:
    return [_C(-c.open, -c.low, -c.high, -c.close) for c in candles]


def _plain(candles: List[Candle]) -> List[_C]:
    return [_C(c.open, c.high, c.low, c.close) for c in candles]


def _swings(cs: List[_C], n: int) -> Tuple[Dict[int, float], Dict[int, float]]:
    """Return {confirm_index: price} for swing lows and swing highs."""
    lows, highs = {}, {}
    for k in range(n, len(cs) - n):
        window = cs[k - n:k + n + 1]
        if cs[k].low == min(c.low for c in window) and all(c.low > cs[k].low for c in window if c is not cs[k]):
            lows[k + n] = cs[k].low
        if cs[k].high == max(c.high for c in window) and all(c.high < cs[k].high for c in window if c is not cs[k]):
            highs[k + n] = cs[k].high
    return lows, highs


def _bull_scan(cs: List[_C], trend: List[Optional[float]], atr: List[Optional[float]], start: int):
    """Run the BUY state machine. Returns (signals {index: (entry, sl)}, state text at the last bar)."""
    lows_at, highs_at = _swings(cs, SWING_N)
    last_low = last_high = None
    state, sig = None, {}
    sweep_i = sweep_low = target = bos_i = None
    zone = None
    text = "Waiting for a liquidity sweep"

    for i in range(len(cs)):
        c = cs[i]
        ready = i >= start and trend[i] is not None and atr[i] is not None
        if ready and state == "armed":
            if c.close < zone[0] or c.low < sweep_low or i - bos_i > RETEST_EXPIRY or c.close <= trend[i]:
                state = None
            elif c.low <= zone[1]:
                sl = sweep_low - SL_BUFFER_ATR * atr[i]
                dist = max(c.close - sl, MIN_SL_ATR * atr[i])
                if dist <= MAX_SL_ATR * atr[i]:
                    sig[i] = (c.close, c.close - dist)
                state = None
        elif ready and state == "swept":
            if c.close < sweep_low or i - sweep_i > SWEEP_EXPIRY:
                state = None
            elif c.close > target:
                fvg = None
                for k in range(i - 1, sweep_i, -1):       # most recent bullish FVG in the leg
                    if cs[k + 1].low > cs[k - 1].high:
                        fvg = (cs[k - 1].high, cs[k + 1].low)
                        break
                if fvg:
                    state, bos_i, zone = "armed", i, fvg
                else:
                    state = None

        # A new (or deeper) sweep of the latest swing low starts / restarts a setup
        if ready and state in (None, "swept") and last_low is not None and last_high is not None:
            deeper = state == "swept" and c.low < sweep_low
            if (state is None or deeper) and c.low < last_low < c.close and c.close > trend[i] and last_high > c.close:
                state, sweep_i, sweep_low = "swept", i, c.low
                target = target if deeper else last_high

        # Swings confirmed on this bar become usable from the next bar
        if i in lows_at:
            last_low = lows_at[i]
        if i in highs_at:
            last_high = highs_at[i]

    if state == "swept":
        text = "Liquidity swept; waiting for a break of structure"
    elif state == "armed":
        text = "Structure broken; waiting for a retest of the fair value gap"
    return sig, text


def scan(candles: List[Candle], ind: Dict[str, list], digits: int, start: int = 0):
    """Find every SMC signal in the history.

    Returns ({index: Evaluation}, state_text) where state_text describes the
    setup in progress on the last candle (for the dashboard).
    """
    out: Dict[int, Evaluation] = {}
    bull, bull_text = _bull_scan(_plain(candles), ind["ema200"], ind["atr"], start)
    neg_trend = [None if v is None else -v for v in ind["ema200"]]
    bear, bear_text = _bull_scan(_mirror(candles), neg_trend, ind["atr"], start)

    for side, sigs in (("BUY", bull), ("SELL", bear)):
        sign = 1 if side == "BUY" else -1
        for i, (entry, sl) in sigs.items():
            entry, sl = sign * entry, sign * sl
            dist = abs(entry - sl)
            out[i] = Evaluation(
                bar_time=candles[i].time,
                side=side,
                setup="smc",
                entry=round(entry, digits),
                sl=round(sl, digits),
                tp=round(entry + sign * ema_trend.RR * dist, digits),
                trend="up" if sign > 0 else "down",
                indicators={"atr14": round(ind["atr"][i], digits)},
                reason=(
                    f"Liquidity sweep of swing {'low' if sign > 0 else 'high'}, break of structure "
                    f"{'up' if sign > 0 else 'down'}, retest of fair value gap; SL beyond the sweep"
                ),
            )
    last = len(candles) - 1
    close, trend = candles[last].close, ind["ema200"][last]
    text = bull_text if trend is not None and close > trend else bear_text
    return out, text

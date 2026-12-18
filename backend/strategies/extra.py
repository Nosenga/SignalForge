"""More SignalForge setups (added 2026-12-14). Rules were fixed before any backtest.

Every setup is checked on the last CLOSED candle, entry = that close (market order on the next
bar), TP = RR x the stop distance (config risk_reward, 2.0). BUY rules are shown; SELL is the
exact mirror. Below H4 the live engine also needs the H4 trend to agree (HTF_FILTER).

  Donchian_Break   Breakout: close above the highest high of the previous 20 candles, the
                   candle before had not closed above its own channel (fresh break), and price
                   is above EMA200. Stop SL_ATR_MULT x ATR14 (2.5).
  SR_Retest        Support/resistance flip: price closes above the latest swing high
                   (7-candle fractal, as in smc.py), then within 30 candles comes back to it
                   (low within 0.2 x ATR14 of the level), and closes bullish above it, above
                   EMA200. A close back under the level cancels. Stop 0.5 x ATR14 under the
                   level, at least 1 x ATR14, skipped if more than 4 x ATR14.
  Session_Break    Asian range / London breakout (below H4 only): range = candles opening
                   00:00-07:00 UTC. The first close above the range high (or below the low)
                   between 07:00 and 12:00 UTC, one trade a day. Stop at the other side of
                   the range.
  RSI2_Dip         Connors-style dip in a trend: price above EMA200 and RSI(2) closes below 10
                   (the candle before was not). Stop SL_ATR_MULT x ATR14.
  MA_Cross         (added 2026-12-18) EMA9 crosses above EMA21 on the closed candle, with the close
                   above EMA200. Stop SL_ATR_MULT x ATR14. Failed the held-out bar everywhere
                   (reports/ma_cross_scan.md); only in the watch-only (UNPROVEN) tier.
  BB_Squeeze       Bollinger squeeze breakout: Bollinger(20, 2) width made its lowest value of
                   the last 120 candles within the last 5 candles, then a fresh close above
                   the upper band, above EMA200. Stop SL_ATR_MULT x ATR14.

Backtest: strategy_study.py (reports/strategy_study.md). Only setups that passed there are
in ACTIVE_STRATEGIES; the rest show in the backfill view for comparison.
"""
import math
from datetime import timedelta
from typing import Dict, List, Optional, Tuple

from indicators import ema, rsi
from market_data.base import Candle
from strategies import ema_trend, smc
from strategies.ema_trend import Evaluation, TF_NAMES

DONCHIAN_N = 20
SR_RETEST_BARS = 30
SR_TOUCH_ATR = 0.2
SR_BUFFER_ATR = 0.5
MIN_SL_ATR, MAX_SL_ATR = 1.0, 4.0
SESSION_RANGE = (0, 7)          # UTC hours [start, end) that build the range
SESSION_TRADE = (7, 12)         # UTC hours [start, end) in which a break counts
RSI2_LOW = 10.0
BB_N, BB_K, SQUEEZE_LOOKBACK, SQUEEZE_RECENT = 20, 2.0, 120, 5

SETUPS = ("Donchian_Break", "SR_Retest", "Session_Break", "RSI2_Dip", "BB_Squeeze", "MA_Cross")
SESSION_INTERVALS = {"5min", "15min", "30min", "1h"}


def strategy_name(setup: str, interval: str) -> str:
    """e.g. ("Donchian_Break", "4h") -> "Donchian_Break_H4"."""
    return f"{setup}_{TF_NAMES.get(interval, interval)}"


def names_for(interval: str) -> List[str]:
    return [strategy_name(s, interval) for s in SETUPS if s != "Session_Break" or interval in SESSION_INTERVALS]


# ------------------------------------------------------------------ helpers
def _bollinger(closes: List[float]):
    n = len(closes)
    up: List[Optional[float]] = [None] * n
    lo: List[Optional[float]] = [None] * n
    width: List[Optional[float]] = [None] * n
    s = s2 = 0.0
    for i, c in enumerate(closes):
        s += c
        s2 += c * c
        if i >= BB_N:
            old = closes[i - BB_N]
            s -= old
            s2 -= old * old
        if i >= BB_N - 1:
            mid = s / BB_N
            sd = math.sqrt(max(s2 / BB_N - mid * mid, 0.0))
            up[i], lo[i] = mid + BB_K * sd, mid - BB_K * sd
            width[i] = (up[i] - lo[i]) / mid if mid else None
    return up, lo, width


def compute(candles: List[Candle], ind: Dict[str, list]) -> Dict[str, list]:
    """Extra indicators on top of ema_trend.compute()."""
    closes = [c.close for c in candles]
    up, lo, width = _bollinger(closes)
    return dict(ind, rsi2=rsi(closes, 2), bb_up=up, bb_lo=lo, bb_width=width, ema9=ema(closes, 9), ema21=ema(closes, 21))


def _make(candles, i, side, dist, setup, interval, digits, ind, reason) -> Evaluation:
    sign = 1 if side == "BUY" else -1
    close = candles[i].close
    return Evaluation(
        bar_time=candles[i].time, side=side, setup=setup,
        entry=round(close, digits), sl=round(close - sign * dist, digits),
        tp=round(close + sign * ema_trend.RR * dist, digits),
        trend="up" if sign > 0 else "down",
        indicators={"close": round(close, digits), "atr14": round(ind["atr"][i], digits)},
        reason=reason,
    )


def _ready(ind, i) -> bool:
    return ind["ema200"][i] is not None and ind["atr"][i] is not None


# ------------------------------------------------------------------ setups
def _ma_cross(cs, ind, i) -> Optional[str]:
    f, s = ind.get("ema9"), ind.get("ema21")
    if not f or i < 1 or None in (f[i], s[i], f[i - 1], s[i - 1]):
        return None
    c, t = cs[i].close, ind["ema200"][i]
    if f[i - 1] <= s[i - 1] and f[i] > s[i] and c > t:
        return "BUY"
    if f[i - 1] >= s[i - 1] and f[i] < s[i] and c < t:
        return "SELL"
    return None


def _donchian(cs, ind, i) -> Optional[str]:
    if i < DONCHIAN_N + 1:
        return None
    hh = max(c.high for c in cs[i - DONCHIAN_N:i])
    ll = min(c.low for c in cs[i - DONCHIAN_N:i])
    hh0 = max(c.high for c in cs[i - DONCHIAN_N - 1:i - 1])
    ll0 = min(c.low for c in cs[i - DONCHIAN_N - 1:i - 1])
    c, p, t = cs[i].close, cs[i - 1].close, ind["ema200"][i]
    if c > hh and p <= hh0 and c > t:
        return "BUY"
    if c < ll and p >= ll0 and c < t:
        return "SELL"
    return None


def _rsi2(cs, ind, i) -> Optional[str]:
    r, rp, t = ind["rsi2"][i], ind["rsi2"][i - 1], ind["ema200"][i]
    if r is None or rp is None:
        return None
    if cs[i].close > t and r < RSI2_LOW <= rp:
        return "BUY"
    if cs[i].close < t and r > 100 - RSI2_LOW >= rp:
        return "SELL"
    return None


def _squeeze(cs, ind, i) -> Optional[str]:
    w, up, lo = ind["bb_width"], ind["bb_up"], ind["bb_lo"]
    if i < SQUEEZE_LOOKBACK + 1 or w[i - SQUEEZE_LOOKBACK] is None or up[i - 1] is None:
        return None
    recent = min(w[i - SQUEEZE_RECENT:i])
    if recent > min(w[i - SQUEEZE_LOOKBACK:i]):
        return None
    c, p, t = cs[i].close, cs[i - 1].close, ind["ema200"][i]
    if c > up[i] and p <= up[i - 1] and c > t:
        return "BUY"
    if c < lo[i] and p >= lo[i - 1] and c < t:
        return "SELL"
    return None


def _sr_bull(cs, trend, atr, start) -> Dict[int, Tuple[float, float]]:
    """BUY side of SR_Retest on (possibly mirrored) candles: {index: (level, stop distance)}."""
    _, highs_at = smc._swings(cs, smc.SWING_N)
    last_high = None
    level = brk = None
    out = {}
    for i in range(1, len(cs)):
        c = cs[i]
        ok = trend[i] is not None and atr[i] is not None      # state never depends on `start`
        if level is not None:
            if c.close < level or i - brk > SR_RETEST_BARS:
                level = None
            elif ok and i > brk and c.low <= level + SR_TOUCH_ATR * atr[i] and c.close > c.open \
                    and c.close > trend[i]:
                dist = max(c.close - (level - SR_BUFFER_ATR * atr[i]), MIN_SL_ATR * atr[i])
                if dist <= MAX_SL_ATR * atr[i] and i >= start:
                    out[i] = (level, dist)
                level = None
        if last_high is not None and c.close > last_high >= cs[i - 1].close:
            level, brk = last_high, i          # resistance broken: now watch it as support
            last_high = None
        if i in highs_at:
            last_high = highs_at[i]
    return out


def _session(cs, ind, i, day_state) -> Optional[Tuple[str, float]]:
    t = cs[i].time
    day = t.date()
    st = day_state.setdefault(day, {"hi": None, "lo": None, "n": 0, "done": False})
    h = t.hour
    if SESSION_RANGE[0] <= h < SESSION_RANGE[1]:
        c = cs[i]
        st["hi"] = c.high if st["hi"] is None else max(st["hi"], c.high)
        st["lo"] = c.low if st["lo"] is None else min(st["lo"], c.low)
        st["n"] += 1
        return None
    if not (SESSION_TRADE[0] <= h < SESSION_TRADE[1]) or st["done"] or st["hi"] is None:
        return None
    c = cs[i].close
    if c > st["hi"]:
        st["done"] = True
        return "BUY", c - st["lo"]
    if c < st["lo"]:
        st["done"] = True
        return "SELL", st["hi"] - c
    return None


def scan(candles: List[Candle], ind: Dict[str, list], digits: int, interval: str,
         start: int = 0) -> List[Tuple[int, Evaluation, str]]:
    """Every extra-setup signal from index `start` on: [(index, Evaluation, strategy name)].

    `ind` must come from compute() (ema_trend.compute() plus the extras)."""
    out: List[Tuple[int, Evaluation, str]] = []
    k_atr = ema_trend.SL_ATR_MULT
    tf = TF_NAMES.get(interval, interval)

    plain = smc._plain(candles)
    neg_trend = [None if v is None else -v for v in ind["ema200"]]
    sr = {"BUY": _sr_bull(plain, ind["ema200"], ind["atr"], start),
          "SELL": _sr_bull(smc._mirror(candles), neg_trend, ind["atr"], start)}

    day_state: Dict = {}
    session_on = interval in SESSION_INTERVALS
    first = max(start, 1)
    if session_on and first > 0:        # build today's range from the candles before `start`
        day0 = candles[first].time.date() - timedelta(days=1)
        for j in range(0, first):
            if candles[j].time.date() >= day0:
                _session(candles, ind, j, day_state)

    for i in range(first, len(candles)):
        s = _session(candles, ind, i, day_state) if session_on else None
        if not _ready(ind, i):
            continue
        a = ind["atr"][i]
        side = _donchian(candles, ind, i)
        if side:
            out.append((i, _make(candles, i, side, k_atr * a, "donchian", interval, digits, ind,
                                 f"Close broke the {DONCHIAN_N}-candle {'high' if side == 'BUY' else 'low'}, "
                                 f"price {'above' if side == 'BUY' else 'below'} EMA200"),
                        strategy_name("Donchian_Break", interval)))
        for side in ("BUY", "SELL"):
            if i in sr[side]:
                level, dist = sr[side][i]
                level = level if side == "BUY" else -level
                out.append((i, _make(candles, i, side, dist, "sr_retest", interval, digits, ind,
                                     f"Old {'resistance' if side == 'BUY' else 'support'} at {round(level, digits)} "
                                     f"broken and retested as {'support' if side == 'BUY' else 'resistance'}"),
                            strategy_name("SR_Retest", interval)))
        if s and s[1] > 0:
            side, dist = s
            out.append((i, _make(candles, i, side, dist, "session", interval, digits, ind,
                                 f"First {tf} close {'above' if side == 'BUY' else 'below'} the Asian range "
                                 f"(00:00-07:00 UTC) in the London morning; stop at the other side"),
                        strategy_name("Session_Break", interval)))
        side = _rsi2(candles, ind, i)
        if side:
            out.append((i, _make(candles, i, side, k_atr * a, "rsi2", interval, digits, ind,
                                 f"RSI(2) {round(ind['rsi2'][i], 1)}: sharp "
                                 f"{'dip' if side == 'BUY' else 'rally'} against the EMA200 trend"),
                        strategy_name("RSI2_Dip", interval)))
        side = _squeeze(candles, ind, i)
        if side:
            out.append((i, _make(candles, i, side, k_atr * a, "bb_squeeze", interval, digits, ind,
                                 f"Bollinger bands at their tightest in {SQUEEZE_LOOKBACK} candles, close "
                                 f"{'above the upper' if side == 'BUY' else 'below the lower'} band"),
                        strategy_name("BB_Squeeze", interval)))
        side = _ma_cross(candles, ind, i)
        if side:
            out.append((i, _make(candles, i, side, k_atr * a, "ma_cross", interval, digits, ind,
                                 f"EMA9 crossed {'above' if side == 'BUY' else 'below'} EMA21, price "
                                 f"{'above' if side == 'BUY' else 'below'} EMA200"),
                        strategy_name("MA_Cross", interval)))
    return out

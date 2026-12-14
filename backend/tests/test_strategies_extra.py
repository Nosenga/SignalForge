"""Offline tests for strategies/extra.py and per-symbol ACTIVE_STRATEGIES entries.

Run from the backend folder:   python -m unittest tests.test_strategies_extra -v
"""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _testenv  # noqa: E402,F401  (isolated settings; must load before config)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from market_data.base import Candle  # noqa: E402
from strategies import ema_trend, extra  # noqa: E402

M15 = timedelta(minutes=15)


def candles_from(closes, start=datetime(2026, 1, 5, tzinfo=timezone.utc), step=M15, wick=0.2):
    out, prev = [], closes[0]
    for k, c in enumerate(closes):
        out.append(Candle(start + step * k, prev, max(prev, c) + wick, min(prev, c) - wick, c))
        prev = c
    return out


def run(cs, interval="15min", start=0):
    ind = extra.compute(cs, ema_trend.compute(cs))
    return extra.scan(cs, ind, 2, interval, start=start)


class DonchianTest(unittest.TestCase):
    def test_fresh_break_above_channel_in_uptrend_is_a_buy(self):
        closes = [100 + 0.05 * k for k in range(300)]          # slow uptrend above EMA200
        top = closes[-1]
        closes += [top - 0.3 * ((k % 4) + 1) for k in range(25)]  # range under the high
        closes += [top + 2.0]                                   # breakout candle
        cs = candles_from(closes)
        hits = [(i, ev) for i, ev, n in run(cs, start=len(cs) - 1) if n == "Donchian_Break_M15"]
        self.assertEqual(len(hits), 1)
        i, ev = hits[0]
        self.assertEqual(i, len(cs) - 1)
        self.assertEqual(ev.side, "BUY")
        self.assertLess(ev.sl, ev.entry)
        self.assertAlmostEqual(ev.tp - ev.entry, ema_trend.RR * (ev.entry - ev.sl), places=1)

    def test_no_signal_inside_the_channel(self):
        closes = [100 + 0.05 * k for k in range(300)] + [115 - 0.3 * ((k % 4) + 1) for k in range(25)]
        cs = candles_from(closes)
        self.assertFalse([n for i, _, n in run(cs, start=len(cs) - 1) if n.startswith("Donchian")])


class SessionTest(unittest.TestCase):
    def test_first_london_close_above_asian_range_only_once(self):
        # 300 bars of history, then a day: flat Asian range 100-101, two breaks after 07:00 UTC
        day = datetime(2026, 3, 10, tzinfo=timezone.utc)
        pre = [100 + 0.001 * k for k in range(300)]
        cs = candles_from(pre, start=day - M15 * 300)
        asian = [100.5 + (0.3 if k % 2 else -0.3) for k in range(28)]       # 00:00-07:00
        cs += candles_from(asian, start=day)
        cs += candles_from([100.6, 102.0, 102.5, 103.0], start=day + M15 * 28)  # 07:00 onwards
        sigs = [(i, ev) for i, ev, n in run(cs, start=300) if n == "Session_Break_M15"]
        self.assertEqual(len(sigs), 1)
        i, ev = sigs[0]
        self.assertEqual(cs[i].time, day + M15 * 29)
        self.assertEqual(ev.side, "BUY")
        self.assertAlmostEqual(ev.entry - ev.sl, 102.0 - min(c.low for c in cs[300:328]), places=1)

    def test_no_session_setup_on_h4(self):
        self.assertNotIn("Session_Break_H4", extra.names_for("4h"))
        self.assertIn("Session_Break_M15", extra.names_for("15min"))


class ActiveBySymbolTest(unittest.TestCase):
    def test_name_colon_symbol_limits_a_setup_to_one_symbol(self):
        from signal_engine import SignalEngine
        eng = SignalEngine.__new__(SignalEngine)
        eng.active = {"EMA_Pullback_H4", "Donchian_Break_M15:XAUUSD"}
        self.assertTrue(eng.is_active("Donchian_Break_M15", "XAUUSD"))
        self.assertFalse(eng.is_active("Donchian_Break_M15", "USDJPY"))
        self.assertFalse(eng.is_active("Donchian_Break_M15"))
        self.assertTrue(eng.is_active("EMA_Pullback_H4", "USDJPY"))


if __name__ == "__main__":
    unittest.main()

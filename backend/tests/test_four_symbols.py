"""Four-symbol setup (2026-12-29): BTC SMA50_Trend_D1 (no stop, exit rule), NAS100 NY_Sweep_M5 (ScalpForge port)."""
import json
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _testenv  # noqa: E402,F401

from config import settings  # noqa: E402
from market_data.base import Candle, is_crypto  # noqa: E402
from strategies import ema_trend, extra  # noqa: E402

D0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
WATCH = ("EMA_Pullback_M15:XAUUSD,EMA_Trend_H4:USA100,MA_Cross_H4:USA100,NY_Sweep_M5:USA100,"
         "SMA50_Trend_D1:BTCUSD,EMA_Trend_M15:XAGUSD")


def daily(closes, start=D0):
    return [Candle(time=start + timedelta(days=k), open=c, high=c * 1.01, low=c * 0.99, close=c)
            for k, c in enumerate(closes)]


class SetupNameTests(unittest.TestCase):
    def test_names_only_on_their_timeframe(self):
        self.assertIn("SMA50_Trend_D1", extra.names_for("1d"))
        self.assertIn("NY_Sweep_M5", extra.names_for("5min"))
        for tf in ("4h", "1h", "15min"):
            self.assertNotIn(f"SMA50_Trend_{ema_trend.TF_NAMES[tf]}", extra.names_for(tf))
            self.assertNotIn(f"NY_Sweep_{ema_trend.TF_NAMES[tf]}", extra.names_for(tf))
        self.assertNotIn("SMA50_Trend_M5", extra.names_for("5min"))

    def test_crypto_keeps_weekend(self):
        self.assertTrue(is_crypto("BTCUSD"))
        self.assertFalse(is_crypto("XAUUSD"))


class Sma50Tests(unittest.TestCase):
    def _candles(self):
        # 260 days falling, then rising through the 50-day average, then falling back below it
        closes = [100 - 0.1 * k for k in range(260)] + [74 + 1.0 * k for k in range(30)] + [104 - 2.0 * k for k in range(40)]
        return daily(closes)

    def test_buy_on_cross_above_only(self):
        cs = self._candles()
        ind = extra.compute(cs, ema_trend.compute(cs))
        sigs = [(i, ev) for i, ev, n in extra.scan(cs, ind, 2, "1d", start=210) if n == "SMA50_Trend_D1"]
        self.assertTrue(sigs)
        avg = extra.sma([c.close for c in cs], 50)
        for i, ev in sigs:
            self.assertEqual(ev.side, "BUY")
            self.assertGreater(cs[i].close, avg[i])
            self.assertLessEqual(cs[i - 1].close, avg[i - 1])
            self.assertIn("No stop", ev.reason)

    def test_exit_on_close_at_or_below_average(self):
        cs = self._candles()
        ind = extra.compute(cs, ema_trend.compute(cs))
        i = [i for i, ev, n in extra.scan(cs, ind, 2, "1d", start=210) if n == "SMA50_Trend_D1"][-1]
        j = extra.sma_exit(cs, i)
        avg = extra.sma([c.close for c in cs], 50)
        self.assertIsNotNone(j)
        self.assertLessEqual(cs[j].close, avg[j])
        self.assertTrue(all(cs[k].close > avg[k] for k in range(i + 1, j)))
        self.assertIsNone(extra.sma_exit(cs[:i + 3], i))       # still on


class NySweepTests(unittest.TestCase):
    def test_sweep_below_yesterdays_low_buys(self):
        # broker day = New York 17:00; candles in UTC (NY = UTC-5 in January)
        cs = []
        t = datetime(2026, 1, 12, 22, tzinfo=timezone.utc)          # Mon 17:00 NY -> Tue broker day starts
        price = 100.0
        for k in range(288 * 2):                                     # two days of M5
            ts = t + timedelta(minutes=5 * k)
            cs.append(Candle(time=ts, open=price, high=price + 0.5, low=price - 0.5, close=price))
        # yesterday (first broker day) low is 99.5; on day 2 at 09:35 NY (14:35 UTC) spike to 98, then close at 101
        day2_0935 = datetime(2026, 1, 14, 14, 35, tzinfo=timezone.utc)
        k = next(i for i, c in enumerate(cs) if c.time == day2_0935)
        cs[k] = Candle(time=cs[k].time, open=100, high=100.2, low=98.0, close=99.0)
        cs[k + 1] = Candle(time=cs[k + 1].time, open=99, high=101.2, low=98.9, close=101.0)
        ind = ema_trend.compute(cs)
        got = extra._ny_sweep(cs, ind["atr"])
        self.assertIn(k + 1, got)
        side, dist = got[k + 1]
        self.assertEqual(side, "BUY")
        self.assertGreater(dist, 101.0 - 98.0)                      # beyond the spike low + 0.1 ATR

    def test_no_htf_filter(self):
        import signal_engine
        eng = signal_engine.SignalEngine.__new__(signal_engine.SignalEngine)
        ev = SimpleNamespace(side="BUY", setup="ny_sweep")
        self.assertTrue(eng._htf_ok(lambda t: "down", ev, D0))
        ev.setup = "donchian"
        self.assertFalse(eng._htf_ok(lambda t: "down", ev, D0))


class EngineTests(unittest.TestCase):
    def setUp(self):
        from database import Base, SessionLocal, engine as db_engine
        import signal_engine
        Base.metadata.drop_all(bind=db_engine)
        Base.metadata.create_all(bind=db_engine)
        self.db = SessionLocal()
        self.mod = signal_engine
        with mock.patch.object(settings, "watch_strategies", WATCH), \
                mock.patch.object(settings, "active_strategies", "Donchian_Break_M15:XAUUSD"):
            self.eng = signal_engine.SignalEngine()
        self.eng.symbols = ["XAUUSD"]
        self.eng.intervals = ["1d", "4h", "1h", "15min", "5min"]
        self.eng._new_alerts, self.eng._pending = [], []

    def tearDown(self):
        self.db.close()

    def test_four_symbol_pairs(self):
        pairs = set(self.eng.scan_pairs())
        self.assertIn(("BTCUSD", "1d"), pairs)
        self.assertNotIn(("BTCUSD", "4h"), pairs)
        self.assertEqual({i for s, i in pairs if s == "USA100"}, {"4h", "5min"})
        self.assertEqual({i for s, i in pairs if s == "XAGUSD"}, {"15min"})
        self.assertNotIn("GBPUSD", {s for s, _ in pairs})
        self.assertTrue(self.eng.is_watch("SMA50_Trend_D1", "BTCUSD"))
        self.assertFalse(self.eng.is_watch("Donchian_Break_M15", "XAUUSD"))

    def _store_btc(self):
        ev = SimpleNamespace(bar_time=D0, side="BUY", setup="sma50_trend", entry=90000.0, sl=85000.0, tp=100000.0,
                             reason="Daily close back above the 50-day average", indicators={"close": 90000.0})
        return self.eng._store(self.db, "BTCUSD", "1d", ev, "SMA50_Trend_D1", "mt5", timedelta(days=1))

    def test_store_exit_rule_no_ladder(self):
        from models import Signal
        out = self._store_btc()
        sig = self.db.get(Signal, out["signal_id"])
        self.assertTrue(sig.exit_rule)
        self.assertEqual(sig.tp_levels, [])
        self.assertTrue(sig.watch_only)
        from notifier import signal_message
        msg = signal_message(**{k: v for k, v in self.eng._new_alerts[0].items() if k not in ("watch_only", "listed_watch")})
        self.assertIn("No stop, no target", msg)
        self.assertNotIn("SL    ", msg)

    def test_track_exit_rule(self):
        from models import Signal
        out = self._store_btc()
        sig = self.db.get(Signal, out["signal_id"])
        # cache: 60 days above the average at 95k, then a close below it
        closes = [80000.0] * 60 + [95000.0] * 30 + [70000.0]
        cs = daily(closes, start=D0 - timedelta(days=61))
        self.eng._cache[("BTCUSD", "1d")] = {"provider": "mt5", "candles": cs, "fetched_at": D0}
        ups = self.eng.track_open(self.db, now=cs[-1].time + timedelta(days=1))
        self.assertEqual(len(ups), 1)
        self.db.refresh(sig)
        self.assertEqual(sig.status, "LOSS")
        self.assertAlmostEqual(sig.result_r, round((70000 - 90000) / 5000, 2))
        self.assertTrue(ups[0]["exit_rule"])
        with mock.patch.object(self.mod.notifier, "enabled", return_value=True), \
                mock.patch.object(self.mod.notifier, "send") as send, \
                mock.patch.object(settings, "telegram_notify_results", False), \
                mock.patch.object(settings, "watch_telegram", True):
            self.eng._send_alerts([], ups)
        self.assertIn("EXIT NOW", send.call_args[0][0])

    def test_ny_sweep_own_target(self):
        from models import Signal
        ev = SimpleNamespace(bar_time=D0, side="SELL", setup="ny_sweep", entry=21000.0, sl=21020.0, tp=20970.0,
                             reason="New York open sweep", indicators={"close": 21000.0})
        out = self.eng._store(self.db, "USA100", "5min", ev, "NY_Sweep_M5", "mt5", timedelta(minutes=5))
        sig = self.db.get(Signal, out["signal_id"])
        self.assertEqual(sig.tp_levels, [{"name": "TP", "r": 1.5, "price": 20970.0}])
        self.assertTrue(sig.watch_only)


if __name__ == "__main__":
    unittest.main()

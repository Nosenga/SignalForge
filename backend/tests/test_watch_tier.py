"""Watch-only (UNPROVEN) tier: GER40 / HK50 Donchian_Break_M15 signals that did not pass the backtest."""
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

T0 = datetime(2026, 12, 8, 10, tzinfo=timezone.utc)


class WatchTierTests(unittest.TestCase):
    def setUp(self):
        from database import Base, SessionLocal, engine as db_engine
        import signal_engine
        Base.metadata.drop_all(bind=db_engine)
        Base.metadata.create_all(bind=db_engine)
        self.db = SessionLocal()
        self.mod = signal_engine
        with mock.patch.object(settings, "watch_strategies", "Donchian_Break_M15:GER40,Donchian_Break_M15:HK50"), \
                mock.patch.object(settings, "active_strategies", "EMA_Trend_H1,Donchian_Break_M15:XAUUSD"):
            self.eng = signal_engine.SignalEngine()
        self.eng.symbols = ["XAUUSD", "USDJPY"]
        self.eng.intervals = ["4h", "1h", "15min"]
        self.eng._new_alerts, self.eng._pending = [], []

    def tearDown(self):
        self.db.close()

    def test_watch_symbols_scan_only_their_timeframe(self):
        self.assertEqual(self.eng.watch_symbols, ["GER40", "HK50"])
        pairs = self.eng.scan_pairs()
        self.assertIn(("GER40", "15min"), pairs)
        self.assertIn(("HK50", "15min"), pairs)
        self.assertNotIn(("GER40", "1h"), pairs)
        self.assertNotIn(("GER40", "4h"), pairs)
        self.assertIn(("XAUUSD", "4h"), pairs)

    def test_only_watch_entries_apply_to_watch_symbols(self):
        e = self.eng
        self.assertTrue(e.is_active("Donchian_Break_M15", "GER40"))
        self.assertTrue(e.is_watch("Donchian_Break_M15", "GER40"))
        self.assertFalse(e.is_active("EMA_Trend_H1", "GER40"))           # proven-for-all setup, not for watch
        self.assertFalse(e.is_active("Donchian_Break_M15", "USDJPY"))
        self.assertTrue(e.is_active("Donchian_Break_M15", "XAUUSD"))
        self.assertFalse(e.is_watch("Donchian_Break_M15", "XAUUSD"))     # proven on gold

    def _ev(self, price=24000.0):
        return SimpleNamespace(bar_time=T0, side="BUY", setup="donchian", entry=price, sl=price - 50,
                               tp=price + 100, reason="Close broke the 20-candle high", indicators={"close": price})

    def test_store_marks_unproven_and_skips_telegram(self):
        from models import Signal
        out = self.eng._store(self.db, "GER40", "15min", self._ev(), "Donchian_Break_M15", "mt5", timedelta(minutes=15))
        self.assertTrue(out["new"])
        sig = self.db.get(Signal, out["signal_id"])
        self.assertTrue(sig.watch_only)
        self.assertTrue(self.eng._new_alerts[0]["watch_only"])
        with mock.patch.object(self.mod.notifier, "enabled", return_value=True), \
                mock.patch.object(self.mod.notifier, "send") as send:
            self.eng._send_alerts(self.eng._new_alerts, [{"watch_only": True, "result": "WIN"}])
        send.assert_not_called()

    def test_watch_telegram_true_labels_alert(self):
        self.eng._store(self.db, "HK50", "15min", self._ev(), "Donchian_Break_M15", "mt5", timedelta(minutes=15))
        with mock.patch.object(settings, "watch_telegram", True), \
                mock.patch.object(self.mod.notifier, "enabled", return_value=True), \
                mock.patch.object(self.mod.notifier, "send") as send:
            self.eng._send_alerts(self.eng._new_alerts, [])
        self.assertTrue(send.call_args.kwargs["unproven"])          # the ForgeHub header shows ⚠️ UNPROVEN
        self.assertEqual(send.call_args.kwargs["kind"], "signal")

    def test_proven_signal_not_marked(self):
        from models import Signal
        out = self.eng._store(self.db, "XAUUSD", "15min", self._ev(2650.0), "Donchian_Break_M15", "mt5",
                              timedelta(minutes=15))
        self.assertFalse(self.db.get(Signal, out["signal_id"]).watch_only)

    def test_live_stats_keep_unproven_apart(self):
        from models import Signal, Strategy
        st = Strategy(name="Donchian_Break_M15", is_active=True)
        self.db.add(st); self.db.commit()
        for sym, watch, r in (("XAUUSD", False, 2.0), ("GER40", True, -1.0)):
            p = {"source": "signal_engine", "interval": "15min", "result": {"status": "WIN" if r > 0 else "LOSS", "r": r}}
            if watch:
                p["watch_only"] = True
            self.db.add(Signal(strategy_id=st.id, symbol=sym, side="BUY", entry_price=1, sl_price=0, tp_price=2,
                               status="WIN" if r > 0 else "LOSS", timestamp=T0, raw_payload=json.dumps(p)))
        self.db.commit()
        g = {x["strategy"]: x for x in self.eng.live_stats(self.db)["summary"]}
        self.assertEqual((g["ALL"]["signals"], g["ALL"]["net_r"]), (1, 2.0))
        self.assertEqual((g["UNPROVEN"]["signals"], g["UNPROVEN"]["net_r"]), (1, -1.0))
        self.assertIn("Donchian_Break_M15 GER40 (unproven)", g)

    def test_open_watch_signal_not_retired(self):
        from models import Signal, Strategy
        st = Strategy(name="Donchian_Break_M15", is_active=True)
        self.db.add(st); self.db.commit()
        sig = Signal(strategy_id=st.id, symbol="GER40", side="BUY", entry_price=1, sl_price=0, tp_price=2,
                     status="PENDING", timestamp=T0,
                     raw_payload=json.dumps({"source": "signal_engine", "interval": "15min", "watch_only": True}))
        self.db.add(sig); self.db.commit()
        self.assertEqual(self.eng.retire_unscanned(self.db), 0)

    def test_ma_cross_setup(self):
        from market_data.base import Candle
        from strategies import ema_trend, extra
        t = datetime(2026, 1, 1, tzinfo=timezone.utc)
        closes = [100 + 0.2 * k for k in range(260)] + [151 - 1.0 * k for k in range(15)] + [137 + 1.5 * k for k in range(15)]
        cs = [Candle(t + timedelta(hours=4 * k), c, c + 0.5, c - 0.5, c) for k, c in enumerate(closes)]
        ind = extra.compute(cs, ema_trend.compute(cs))
        hits = [(i, ev.side, n) for i, ev, n in extra.scan(cs, ind, 2, "4h", start=210) if n == "MA_Cross_H4"]
        self.assertTrue(hits, "expected an EMA9/21 cross")
        for i, side, _ in hits:
            self.assertEqual(side, "BUY" if cs[i].close > ind["ema200"][i] else "SELL")
            self.assertEqual(side, "BUY" if ind["ema9"][i] > ind["ema21"][i] else "SELL")
        self.assertIn("MA_Cross_H1", extra.names_for("1h"))

    def test_futures_symbols_map_to_broker_names(self):
        from market_data.base import SYMBOLS
        self.assertEqual(SYMBOLS["JP225"]["mt5"], "JP225.F")
        self.assertEqual(SYMBOLS["FRA40"]["mt5"], "FRA40.F")
        self.assertNotIn("mt5", SYMBOLS["USA100"])

    def test_default_watch_list_is_valid(self):
        with mock.patch.object(settings, "watch_strategies", type(settings).model_fields["watch_strategies"].default), \
                mock.patch.object(settings, "active_strategies", type(settings).model_fields["active_strategies"].default):
            eng = self.mod.SignalEngine()
        eng.symbols, eng.intervals = ["XAUUSD", "USDJPY"], ["4h", "1h", "15min"]
        pairs = eng.scan_pairs()
        self.assertIn(("USA100", "4h"), pairs)
        self.assertIn(("XAGUSD", "1h"), pairs)
        self.assertNotIn(("USA100", "15min"), pairs)
        self.assertTrue(eng.is_watch("MA_Cross_H4", "XAUUSD"))
        self.assertFalse(eng.is_active("MA_Cross_H1", "XAUUSD"))
        self.assertTrue(eng.is_watch("EMA_Trend_H1", "XAUUSD"))      # demoted 2026-12-18 (failed walk-forward)
        self.assertFalse(eng.is_watch("Donchian_Break_M15", "XAUUSD"))  # the one proven setup
        self.assertFalse(eng.is_active("EMA_Trend_H1", "EURUSD"))

    def test_watch_all_scans_everything_on_every_timeframe(self):
        with mock.patch.object(settings, "watch_all", True), \
                mock.patch.object(settings, "watch_strategies", "Donchian_Break_M15:GER40"), \
                mock.patch.object(settings, "active_strategies", "EMA_Trend_H1,Donchian_Break_M15:XAUUSD"):
            eng = self.mod.SignalEngine()
            eng.symbols, eng.intervals = ["XAUUSD", "USDJPY"], ["1d", "4h", "1h", "15min", "5min"]
            pairs = eng.scan_pairs()
            self.assertIn(("SOLUSD", "1d"), pairs)
            self.assertIn(("USA100", "5min"), pairs)
            self.assertIn(("XAUUSD", "1d"), pairs)
            self.assertTrue(eng.is_watch("MA_Cross_D1", "USA100"))
            self.assertTrue(eng.is_watch("EMA_Pullback_M5", "XAUUSD"))
            self.assertFalse(eng.is_watch("Donchian_Break_M15", "XAUUSD"))      # proven
            self.assertFalse(eng._listed_watch("MA_Cross_D1", "USA100"))
            self.assertTrue(eng._listed_watch("Donchian_Break_M15", "GER40"))
            ev = self._ev(20000.0)
            eng._new_alerts, eng._pending = [], []
            eng._store(self.db, "USA100", "1d", ev, "MA_Cross_D1", "mt5", timedelta(days=1))
            eng._store(self.db, "GER40", "15min", ev, "Donchian_Break_M15", "mt5", timedelta(minutes=15))
            with mock.patch.object(settings, "watch_telegram", True), \
                    mock.patch.object(self.mod.notifier, "enabled", return_value=True), \
                    mock.patch.object(self.mod.notifier, "send") as send:
                eng._send_alerts(eng._new_alerts, [])
            self.assertEqual(send.call_count, 1)                                  # GER40 (listed) only
            self.assertIn("GER40", send.call_args[0][0])

    def test_scan_everything_never_uses_twelvedata(self):
        with mock.patch.object(settings, "watch_all", True):
            eng = self.mod.SignalEngine()
        eng.symbols = ["XAUUSD"]
        td = mock.Mock(); td.name = "twelvedata"
        eng.primary, eng.fallback = td, None
        with mock.patch.object(settings, "watch_all", True):
            with self.assertRaises(self.mod.ProviderError):
                eng._get_candles("SOLUSD", "1h", datetime.now(timezone.utc))
        td.get_candles.assert_not_called()

    def test_d1_interval_known(self):
        from market_data.base import INTERVALS
        from strategies import ema_trend
        self.assertEqual(INTERVALS["1d"]["seconds"], 86400)
        self.assertEqual(ema_trend.strategy_name("cross", "1d"), "EMA_Trend_D1")

    def test_news_currencies_for_indices(self):
        import news
        self.assertEqual(news.currencies("GER40"), ["EUR"])
        self.assertEqual(news.currencies("HK50"), ["HKD", "CNY"])


if __name__ == "__main__":
    unittest.main()

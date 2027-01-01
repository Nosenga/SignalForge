"""TP1/TP2/TP3 ladder and lot size shown on signals (display only)."""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _testenv  # noqa: E402,F401

import sizing  # noqa: E402


class SizingTests(unittest.TestCase):
    def test_ladder_buy_and_sell(self):
        b = sizing.tp_ladder("BUY", 2000.0, 1990.0, 2, [1, 2, 3])
        self.assertEqual([t["price"] for t in b], [2010.0, 2020.0, 2030.0])
        self.assertEqual([t["name"] for t in b], ["TP1", "TP2", "TP3"])
        s = sizing.tp_ladder("SELL", 150.0, 150.5, 3, [1, 2, 3])
        self.assertEqual([t["price"] for t in s], [149.5, 149.0, 148.5])

    def test_lot_gold(self):
        # gold: tick 0.01 worth R1.80 per lot (ZAR account); stop $10 away -> R1,800 per lot; 1% of R20,000 = R200
        out = sizing.lot_size(20000, 1.0, 10.0, 1.80, 0.01, 0.01, 0.01, 100)
        self.assertEqual(out["lot"], 0.11)                       # rounded down, never more risk than asked
        self.assertLessEqual(out["risk_money"], 200)
        self.assertFalse(out["over_risk"])

    def test_min_lot_warns(self):
        out = sizing.lot_size(1600, 1.0, 10.0, 1.80, 0.01, 0.01, 0.01, 100)   # R16 risk < 1 min lot loss (R18)
        self.assertEqual(out["lot"], 0.01)
        self.assertTrue(out["over_risk"])
        self.assertGreater(out["risk_pct"], 1.0)

    def test_bad_inputs(self):
        self.assertIsNone(sizing.lot_size(0, 1, 10, 1, 0.01, 0.01, 0.01, 100))
        self.assertEqual(sizing.parse_levels("1, 2,x,3"), [1.0, 2.0, 3.0])
        self.assertEqual(sizing.parse_levels(""), [1.0, 2.0, 3.0])

    def test_store_saves_ladder_and_lot(self):
        from database import Base, SessionLocal, engine as db_engine
        import signal_engine
        from models import Signal
        Base.metadata.drop_all(bind=db_engine)
        Base.metadata.create_all(bind=db_engine)
        db = SessionLocal()
        eng = signal_engine.SignalEngine()
        eng._new_alerts, eng._pending = [], []
        prov = SimpleNamespace(name="mt5", sizing_info=lambda sym: {
            "balance": 20000.0, "currency": "ZAR", "tick_value": 1.8, "tick_size": 0.01,
            "vol_min": 0.01, "vol_step": 0.01, "vol_max": 100.0})
        ev = SimpleNamespace(bar_time=datetime(2026, 12, 8, tzinfo=timezone.utc), side="BUY", setup="trend",
                             entry=2000.0, sl=1990.0, tp=2020.0, reason="x", indicators={})
        with mock.patch.object(eng, "_providers", return_value=[prov]):
            out = eng._store(db, "XAUUSD", "1h", ev, "EMA_Trend_H1", "mt5", timedelta(hours=1))
        sig = db.get(Signal, out["signal_id"])
        self.assertEqual(sig.lot_size, 0.11)
        self.assertEqual([t["price"] for t in sig.tp_levels], [2010.0, 2020.0, 2030.0])
        self.assertEqual(sig.sizing["currency"], "ZAR")
        import notifier
        a = dict(eng._new_alerts[0]); a.pop("watch_only", None); a.pop("listed_watch", None)
        msg = notifier.signal_message(**a)
        self.assertIn("TP3", msg)
        self.assertIn("tracked target", msg)
        self.assertIn("Lot 0.11", msg)
        db.close()

    def test_store_without_mt5_uses_default_lot(self):
        from database import Base, SessionLocal, engine as db_engine
        import signal_engine
        from models import Signal
        Base.metadata.drop_all(bind=db_engine)
        Base.metadata.create_all(bind=db_engine)
        db = SessionLocal()
        eng = signal_engine.SignalEngine()
        eng._new_alerts, eng._pending = [], []
        ev = SimpleNamespace(bar_time=datetime(2026, 12, 8, tzinfo=timezone.utc), side="SELL", setup="trend",
                             entry=150.0, sl=150.5, tp=149.0, reason="x", indicators={})
        out = eng._store(db, "USDJPY", "1h", ev, "EMA_Trend_H1", "twelvedata", timedelta(hours=1))
        sig = db.get(Signal, out["signal_id"])
        self.assertEqual(sig.lot_size, 0.01)
        self.assertIsNone(sig.sizing)
        self.assertEqual(len(sig.tp_levels), 3)
        db.close()


if __name__ == "__main__":
    unittest.main()

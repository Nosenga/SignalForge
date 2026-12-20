"""Prop-firm challenge mode: lot size in USD and the target / daily / max loss tracker."""
import os
import sys
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _testenv  # noqa: E402,F401

import challenge  # noqa: E402
from config import settings  # noqa: E402

D = lambda d, h=10: datetime(2026, 12, d, h, tzinfo=timezone.utc)  # noqa: E731
GOLD = {"balance": 30000.0, "currency": "ZAR", "tick_value": 18.0, "tick_size": 0.01, "vol_min": 0.01, "vol_step": 0.01,
        "vol_max": 100.0, "contract_size": 100.0, "currency_profit": "USD", "currency_base": "XAU", "price": 3650.0}
JPY = {"balance": 30000.0, "currency": "ZAR", "tick_value": 11.0, "tick_size": 0.001, "vol_min": 0.01, "vol_step": 0.01,
       "vol_max": 100.0, "contract_size": 100000.0, "currency_profit": "JPY", "currency_base": "USD", "price": 160.0}


class Prov:
    def __init__(self, info):
        self.info = info

    def sizing_info(self, symbol):
        return dict(self.info)


class TrackerTests(unittest.TestCase):
    def test_fresh_account(self):
        t = challenge.tracker([], now=D(21))
        self.assertEqual(t["status"], "ACTIVE")
        self.assertEqual(t["risk_money"], 12.5)
        self.assertEqual(t["target_money"], 200.0)
        self.assertEqual(t["today"]["limit"], 75.0)
        self.assertEqual(t["total"]["floor"], 2375.0)
        self.assertEqual(t["trades_left_today"], 6)
        self.assertTrue(t["can_trade"])

    def test_today_losses_shrink_room(self):
        t = challenge.tracker([{"closed_at": D(21, 9), "pnl": -50.0}], now=D(21, 12))
        self.assertEqual(t["today"]["room"], 25.0)
        self.assertEqual(t["trades_left_today"], 2)

    def test_day_resets_at_22_utc(self):
        # a loss at 21:00 UTC belongs to the previous firm day; 23:00 UTC is already the next day
        t = challenge.tracker([{"closed_at": D(21, 21), "pnl": -60.0}], now=D(21, 23))
        self.assertEqual(t["today"]["pnl"], 0.0)
        self.assertEqual(t["current_balance"], 2440.0)
        self.assertAlmostEqual(t["today"]["limit"], 73.2)   # 3% of the day's starting balance 2440

    def test_daily_breach_fails(self):
        t = challenge.tracker([{"closed_at": D(21, 9), "pnl": -40.0}, {"closed_at": D(21, 10), "pnl": -40.0}], now=D(22))
        self.assertEqual(t["status"], "FAILED")
        self.assertIn("Daily", t["breached"])

    def test_max_loss_over_days(self):
        trades = [{"closed_at": D(d), "pnl": -60.0} for d in (15, 16)] + [{"closed_at": D(17), "pnl": -10.0}]
        t = challenge.tracker(trades, now=D(18))
        self.assertEqual(t["current_balance"], 2370.0)
        self.assertEqual(t["status"], "FAILED")
        self.assertIn("Max", t["breached"])
        self.assertFalse(t["can_trade"])

    def test_target_passes(self):
        t = challenge.tracker([{"closed_at": D(d), "pnl": 50.0} for d in (14, 15, 16, 17)], now=D(18))
        self.assertEqual(t["status"], "PASSED")
        self.assertEqual(t["progress"], 1.0)

    def test_start_date_ignores_older_attempt(self):
        with mock.patch.object(settings, "challenge_start", "2026-12-20"):
            t = challenge.tracker([{"closed_at": D(10), "pnl": -100.0}, {"closed_at": D(21), "pnl": 25.0}], now=D(21, 12))
        self.assertEqual(t["current_balance"], 2525.0)


INSTANT = dict(challenge_type="instant", challenge_target_percent=0.0, challenge_trailing=True, challenge_trailing_lock=False,
               challenge_consistency_percent=15.0, challenge_max_risk_percent=1.0, challenge_profit_split=90.0)


class InstantTests(unittest.TestCase):
    def setUp(self):
        self.patches = [mock.patch.object(settings, k, v) for k, v in INSTANT.items()]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_no_target_never_passes(self):
        t = challenge.tracker([{"closed_at": D(d), "pnl": 60.0} for d in range(10, 15)], now=D(16))
        self.assertEqual(t["status"], "ACTIVE")
        self.assertIsNone(t["progress"])
        self.assertFalse(t["has_target"])

    def test_floor_trails_highest_balance(self):
        # +100, then -70 and -55 on two days (each inside the daily limit): 2475 = peak 2600 - 125 -> breached
        trades = [{"closed_at": D(10), "pnl": 100.0}, {"closed_at": D(11), "pnl": -70.0}, {"closed_at": D(12), "pnl": -55.0}]
        t = challenge.tracker(trades, now=D(13))
        self.assertEqual(t["peak_balance"], 2600.0)
        self.assertEqual(t["total"]["floor"], 2475.0)
        self.assertEqual(t["status"], "FAILED")
        self.assertIn("Trailing", t["breached"])

    def test_trailing_room_after_gain(self):
        t = challenge.tracker([{"closed_at": D(10), "pnl": 100.0}], now=D(11))
        self.assertEqual(t["total"]["floor"], 2475.0)
        self.assertEqual(t["total"]["room"], 125.0)
        self.assertEqual(t["total"]["used"], 0.0)

    def test_trailing_lock_at_start(self):
        with mock.patch.object(settings, "challenge_trailing_lock", True):
            t = challenge.tracker([{"closed_at": D(10), "pnl": 300.0}], now=D(11))
        self.assertEqual(t["total"]["floor"], 2500.0)       # 2800 - 125 = 2675 would be the unlocked floor

    def test_consistency_and_payout(self):
        trades = [{"closed_at": D(10), "pnl": 60.0}, {"closed_at": D(11), "pnl": 20.0}, {"closed_at": D(12), "pnl": 20.0}]
        t = challenge.tracker(trades, now=D(13))
        c = t["consistency"]
        self.assertEqual(c["best_day"], 60.0)
        self.assertAlmostEqual(c["share"], 0.6)
        self.assertFalse(c["ok"])
        self.assertEqual(c["profit_needed"], 300.0)        # 60 / 0.15 = 400 total needed, have 100
        self.assertEqual(t["payout_estimate"], 90.0)
        self.assertFalse(t["payout_ready"])

    def test_consistent_profit_is_payout_ready(self):
        trades = [{"closed_at": D(d), "pnl": 10.0} for d in range(1, 9)]   # 8 days x $10: best day 12.5% of $80
        t = challenge.tracker(trades, now=D(10))
        self.assertTrue(t["consistency"]["ok"])
        self.assertTrue(t["payout_ready"])
        self.assertEqual(t["payout_estimate"], 72.0)


class LotTests(unittest.TestCase):
    def setUp(self):
        challenge._INFO_CACHE.clear()

    def test_gold_lot_in_usd(self):
        # stop $16.91 away -> loss per lot = 16.91 / 0.01 * (0.01 * 100) = $1691 -> 12.5 / 1691 = 0.0074 -> below min 0.01
        sig = SimpleNamespace(symbol="XAUUSD", entry_price=3646.2, sl_price=3663.11)
        out = challenge.lot_for(sig, Prov(GOLD))
        self.assertEqual(out["lot"], 0.01)
        self.assertTrue(out["over_risk"])
        self.assertAlmostEqual(out["risk_money"], 16.91, places=2)
        self.assertAlmostEqual(out["margin"], round(0.01 * 100 * 3650 / 30, 2))
        self.assertFalse(out["over_max_risk"])          # max-risk rule off by default
        with mock.patch.object(settings, "challenge_max_risk_percent", 0.5):
            challenge._INFO_CACHE.clear()
            self.assertTrue(challenge.lot_for(sig, Prov(GOLD))["over_max_risk"])   # $16.91 > $12.50

    def test_usdjpy_lot(self):
        # stop 0.50 yen: loss per lot = 0.5/0.001 * (0.001*100000/160) = $312.5 -> 12.5/312.5 = 0.04 lots
        sig = SimpleNamespace(symbol="USDJPY", entry_price=160.0, sl_price=159.5)
        out = challenge.lot_for(sig, Prov(JPY))
        self.assertEqual(out["lot"], 0.04)
        self.assertFalse(out["over_risk"])
        self.assertEqual(out["margin"], round(0.04 * 100000 / 30, 2))

    def test_cross_uses_conversion(self):
        info = dict(GOLD, currency_profit="EUR", currency_base="GER40", tick_value=20.0)
        sig = SimpleNamespace(symbol="GER40", entry_price=25000.0, sl_price=24900.0)
        self.assertIsNone(challenge.lot_for(sig, Prov(info))["lot"])
        challenge._INFO_CACHE.clear()
        out = challenge.lot_for(sig, Prov(info), convert=lambda a, b: 1 / 18.0)
        self.assertIsNotNone(out["lot"])

    def test_never_raises(self):
        class Bad:
            def sizing_info(self, s):
                raise RuntimeError("MT5 closed")
        out = challenge.lot_for(SimpleNamespace(symbol="XAUUSD", entry_price=1, sl_price=0.5), Bad())
        self.assertIsNone(out["lot"])


class ApiTests(unittest.TestCase):
    def test_endpoints(self):
        from fastapi.testclient import TestClient
        from database import Base, engine as db_engine
        import main
        Base.metadata.create_all(bind=db_engine)
        c = TestClient(main.app)
        self.assertFalse(c.get("/api/challenge").json()["enabled"])
        self.assertEqual(c.post("/api/challenge/trades", json={"pnl": 10}).status_code, 400)
        with mock.patch.object(settings, "challenge_mode", True):
            r = c.post("/api/challenge/trades", json={"pnl": -12.5, "symbol": "xauusd"})
            self.assertEqual(r.status_code, 200)
            tid = r.json()["id"]
            st = c.get("/api/challenge").json()
            self.assertTrue(st["enabled"])
            self.assertEqual(st["current_balance"], 2487.5)
            self.assertEqual(st["journal"][0]["symbol"], "XAUUSD")
            self.assertEqual(c.post("/api/challenge/trades", json={"pnl": 99999}).status_code, 400)
            self.assertEqual(c.delete(f"/api/challenge/trades/{tid}").status_code, 200)
            self.assertEqual(c.get("/api/challenge").json()["trades"], 0)


if __name__ == "__main__":
    unittest.main()

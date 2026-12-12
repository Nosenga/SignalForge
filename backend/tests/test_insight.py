"""Offline tests for the insight verdict (insight.py) and positioning data (positioning.py).

No network: CFTC and Myfxbook responses are faked. Run from the backend folder:
    python -m unittest discover -s tests -v
"""
import os
import sys
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _testenv  # noqa: E402  (isolated settings; must load before config)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import settings  # noqa: E402
import insight  # noqa: E402
import notifier  # noqa: E402
import positioning as P  # noqa: E402

T0 = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
SIG = {"symbol": "XAUUSD", "strategy": "EMA_Pullback_H4", "side": "BUY"}


def cot_rows(nets):
    """Newest first, as the CFTC API returns them with $order DESC."""
    d = datetime(2026, 12, 8)
    return [{"report_date_as_yyyy_mm_dd": (d - timedelta(weeks=k)).strftime("%Y-%m-%dT00:00:00.000"),
             "noncomm_positions_long_all": str(200000 + n), "noncomm_positions_short_all": "200000"}
            for k, n in enumerate(nets)]


class FactorTests(unittest.TestCase):
    def test_timeframes(self):
        self.assertEqual(insight.timeframe_factor("BUY", {"H4": "up", "H1": "up", "M15": "flat"})["score"], 1)
        self.assertEqual(insight.timeframe_factor("BUY", {"H4": "down", "H1": "up"})["score"], -1)
        self.assertEqual(insight.timeframe_factor("SELL", {"H4": "down", "H1": "up", "M15": "down"})["score"], 0)
        self.assertIsNone(insight.timeframe_factor("BUY", {}))

    def test_other_setups(self):
        self.assertIsNone(insight.setups_factor("BUY", "A", [{"strategy": "A", "side": "BUY"}]))
        self.assertEqual(insight.setups_factor("BUY", "A", [{"strategy": "B", "side": "SELL"}])["score"], -1)
        self.assertEqual(insight.setups_factor("BUY", "A", [{"strategy": "B", "side": "BUY"}])["score"], 1)

    def test_news(self):
        self.assertEqual(insight.news_factor({"status": "blocked", "note": "CPI"})["score"], -1)
        self.assertEqual(insight.news_factor({"status": "clear", "upcoming": []})["score"], 0)
        self.assertIsNone(insight.news_factor({"status": "off"}))

    def test_cot_summary_and_factor(self):
        gold = P.cot_summary(cot_rows([50000, 40000, 10000, 60000, -20000]), 1)
        self.assertEqual((gold["net"], gold["change"], gold["symbol_bias"]), (50000, 10000, 1))
        self.assertEqual(insight.cot_factor("BUY", gold, "gold")["score"], 1)       # funds long and adding
        self.assertEqual(insight.cot_factor("SELL", gold, "gold")["score"], -1)   # funds long and adding = against
        crowded = P.cot_summary(cot_rows([90000, 80000, 10000, -20000]), 1)       # at the 1-year high
        self.assertEqual(insight.cot_factor("BUY", crowded, "gold")["score"], -1)
        self.assertIn("Crowded", insight.cot_factor("BUY", crowded, "gold")["text"])

    def test_cot_yen_is_inverted_for_usdjpy(self):
        yen = P.cot_summary(cot_rows([-30000, -20000, 10000, -60000]), -1)       # funds short yen, adding
        self.assertEqual(yen["symbol_bias"], 1)                                     # = bullish USDJPY
        self.assertEqual(insight.cot_factor("BUY", yen, "yen")["score"], 1)
        self.assertEqual(insight.cot_factor("SELL", yen, "yen")["score"], -1)

    def test_retail_is_contrarian(self):
        self.assertEqual(insight.sentiment_factor("BUY", {"long": 72, "short": 28})["score"], -1)
        self.assertEqual(insight.sentiment_factor("BUY", {"long": 30, "short": 70})["score"], 1)
        self.assertEqual(insight.sentiment_factor("BUY", {"long": 52, "short": 48})["score"], 0)

    def test_verdict_labels(self):
        good = insight.verdict(SIG, {"H4": "up", "H1": "up"}, [], {"status": "clear", "upcoming": []},
                               {"sentiment": {"long": 30, "short": 70}})
        self.assertEqual((good["label"], good["score"]), ("Supportive", 2))
        bad = insight.verdict(SIG, {"H4": "down", "H1": "down"}, [], {"status": "blocked", "note": "CPI"}, {})
        self.assertEqual(bad["label"], "Cautious")
        meh = insight.verdict(SIG, {"H4": "up", "H1": "down"}, [], None, {})
        self.assertEqual(meh["label"], "Cautious")
        self.assertEqual(insight.verdict(SIG, {}, [], None, {})["label"], "Mixed")
        self.assertIn("for: Timeframes", insight.one_line(good))


class PositioningTests(unittest.TestCase):
    def setUp(self):
        self.pos = P.Positioning(cache_file=Path(_testenv.TMP_DIR) / f"pos_{id(self)}.json")

    def test_cot_fetch_cache_and_backoff(self):
        with mock.patch.object(settings, "cot_data", True), \
             mock.patch.object(P, "_get_json", return_value=cot_rows([50000, 40000, 10000])) as get:
            self.pos.refresh(["XAUUSD", "USDJPY"], T0)
            self.assertEqual(get.call_count, 2)
            self.assertIn("088691", get.call_args_list[0][0][0])
            self.pos.refresh(["XAUUSD", "USDJPY"], T0 + timedelta(hours=1))
            self.assertEqual(get.call_count, 2)                       # cached for 12h
            self.assertEqual(self.pos.for_symbol("XAUUSD", T0)["cot"]["net"], 50000)
            self.assertIsNone(self.pos.for_symbol("XAUUSD", T0 + timedelta(days=20))["cot"])   # too old
        again = P.Positioning(cache_file=self.pos.cache_file)
        self.assertEqual(again.cot["XAUUSD"]["net"], 50000)           # survived a restart

    def test_cot_down_is_harmless(self):
        with mock.patch.object(settings, "cot_data", True), \
             mock.patch.object(P, "_get_json", side_effect=urllib.error.URLError("down")) as get:
            self.pos.refresh(["XAUUSD"], T0)
            self.pos.refresh(["XAUUSD"], T0 + timedelta(minutes=5))
            self.assertEqual(get.call_count, 1)                       # backs off for 30 min
        self.assertIsNone(self.pos.for_symbol("XAUUSD", T0)["cot"])
        self.assertIn("cot", self.pos.status()["errors"])

    def test_sentiment_skipped_without_account(self):
        with mock.patch.object(P, "_get_json") as get:
            self.pos.refresh_sentiment(T0)
        get.assert_not_called()

    def test_sentiment_login_and_relogin_on_expired_session(self):
        replies = [{"error": False, "session": "s1"},
                   {"error": True, "message": "Invalid session"},
                   {"error": False, "session": "s2"},
                   {"error": False, "symbols": [{"name": "XAUUSD", "longPercentage": 71, "shortPercentage": 29}]}]
        with mock.patch.multiple(settings, myfxbook_email="me@example.com", myfxbook_password="pw-not-real"), \
             mock.patch.object(P, "_get_json", side_effect=replies):
            self.pos.refresh_sentiment(T0)
        self.assertEqual(self.pos.for_symbol("XAUUSD", T0)["sentiment"], {"long": 71.0, "short": 29.0})

    def test_bad_login_error_never_contains_password(self):
        with mock.patch.multiple(settings, myfxbook_email="me@example.com", myfxbook_password="pw-not-real"), \
             mock.patch.object(P, "_get_json", return_value={"error": True, "message": "Wrong password"}):
            self.pos.refresh_sentiment(T0)
        self.assertNotIn("pw-not-real", str(self.pos.status()))
        self.assertIn("login failed", self.pos.status()["errors"]["sentiment"])


class EngineVerdictTests(unittest.TestCase):
    def setUp(self):
        from database import Base, SessionLocal, engine as db_engine
        import signal_engine
        from test_signal_engine import FakeProvider, buy_setup, first_signal_index, make_candles
        Base.metadata.drop_all(bind=db_engine)
        Base.metadata.create_all(bind=db_engine)
        self.db = SessionLocal()
        full = buy_setup()
        i, _ = first_signal_index(make_candles(full))
        self.eng = signal_engine.SignalEngine()
        self.eng.symbols, self.eng.intervals = ["XAUUSD"], ["1h"]
        self.eng.primary, self.eng.fallback = FakeProvider("twelvedata", make_candles(full[: i + 1])), None

    def tearDown(self):
        self.db.close()

    def test_verdict_saved_sent_and_scored(self):
        from models import Signal
        import signal_engine
        fake = {"cot": P.cot_summary(cot_rows([50000, 40000, 10000]), 1), "cot_market": "gold",
                "sentiment": {"long": 75, "short": 25}}
        with mock.patch.object(signal_engine.positioning, "for_symbol", return_value=fake), \
             mock.patch.object(signal_engine.positioning, "refresh"), \
             mock.patch.object(notifier, "enabled", return_value=True), \
             mock.patch.object(notifier, "send", return_value=True) as send:
            self.eng.scan(self.db)
        sig = self.db.query(Signal).one()
        self.assertEqual(sig.status, "PENDING")                  # the verdict never changes the signal
        self.assertIn(sig.verdict, ("Supportive", "Mixed", "Cautious"))
        self.assertTrue(any(f.startswith("Funds (COT)") for f in sig.verdict_factors))
        self.assertTrue(any(f.startswith("Retail crowd") for f in sig.verdict_factors))
        msg = send.call_args_list[0][0][0]
        self.assertIn("Insight (advisory)", msg)
        self.assertIn("Retail crowd", msg)

        sig.status = "WIN"
        sig.raw_payload = sig.raw_payload[:-1] + ', "result": {"r": 2.0}}'
        self.db.commit()
        groups = self.eng.verdict_stats(self.db)["groups"]
        self.assertEqual((groups[0]["verdict"], groups[0]["wins"], groups[0]["net_r"]), (sig.verdict, 1, 2.0))

    def test_verdict_crash_still_sends_signal(self):
        from models import Signal
        import signal_engine
        with mock.patch.object(signal_engine.insight, "verdict", side_effect=KeyError("boom")), \
             mock.patch.object(notifier, "enabled", return_value=True), \
             mock.patch.object(notifier, "send", return_value=True) as send:
            self.eng.scan(self.db)
        sig = self.db.query(Signal).one()
        self.assertIsNone(sig.verdict)
        self.assertTrue(sig.why)
        self.assertEqual(send.call_count, 1)

    def test_api_fields(self):
        from fastapi.testclient import TestClient
        import main
        self.eng.scan(self.db)
        with TestClient(main.app) as client:
            row = client.get("/api/signals").json()[0]
            self.assertIn(row["verdict"], ("Supportive", "Mixed", "Cautious"))
            self.assertIsInstance(row["verdict_factors"], list)
            self.assertIn("groups", client.get("/api/signals/verdict-stats").json())
            self.assertIn("positioning", client.get("/api/engine/status").json())


if __name__ == "__main__":
    unittest.main()

"""Offline tests for the news guard (news.py) and signal explanations (explain.py).

No network: the calendar feed and the LLM are faked. Run from the backend folder:
    python -m unittest discover -s tests -v
"""
import io
import json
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
import explain  # noqa: E402
import news  # noqa: E402
import notifier  # noqa: E402

T0 = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def ff_item(title, country, when, impact="High"):
    """One event as the ForexFactory feed sends it (New York time with offset)."""
    return {"title": title, "country": country, "impact": impact, "forecast": "", "previous": "",
            "date": when.astimezone(timezone(timedelta(hours=-5))).isoformat()}


def calendar_with(items, now=T0):
    cal = news.Calendar(cache_file=Path(_testenv.TMP_DIR) / f"news_{id(items)}.json")
    cal.events, cal.fetched_at = news._parse(items), now
    return cal


class NewsTests(unittest.TestCase):
    def test_currencies(self):
        self.assertEqual(news.currencies("XAUUSD"), ["USD"])
        self.assertEqual(news.currencies("USDJPY"), ["USD", "JPY"])
        self.assertEqual(news.currencies("EURUSD"), ["EUR", "USD"])

    def test_hold_inside_window(self):
        cal = calendar_with([ff_item("CPI m/m", "USD", T0 + timedelta(minutes=25))])
        with mock.patch.object(settings, "news_guard", "hold"):
            c = cal.check("XAUUSD", T0, now=T0)
        self.assertEqual(c["status"], "blocked")
        self.assertTrue(c["hold"])
        self.assertIn("USD CPI m/m in 25 min", c["note"])
        self.assertIn("held back", c["note"])

    def test_after_event_still_inside_window(self):
        cal = calendar_with([ff_item("Non-Farm Employment Change", "USD", T0 - timedelta(minutes=10))])
        with mock.patch.object(settings, "news_guard", "hold"):
            self.assertTrue(cal.check("USDJPY", T0, now=T0)["hold"])

    def test_flag_mode_warns_but_does_not_hold(self):
        cal = calendar_with([ff_item("BOJ Policy Rate", "JPY", T0 + timedelta(minutes=30))])
        with mock.patch.object(settings, "news_guard", "flag"):
            c = cal.check("USDJPY", T0, now=T0)
        self.assertEqual(c["status"], "blocked")
        self.assertFalse(c["hold"])
        self.assertIn("extra care", c["note"])

    def test_other_currency_and_low_impact_ignored(self):
        cal = calendar_with([ff_item("BOJ Policy Rate", "JPY", T0 + timedelta(minutes=10)),
                             ff_item("Retail Sales", "USD", T0 + timedelta(minutes=10), impact="Low")])
        with mock.patch.object(settings, "news_guard", "hold"):
            c = cal.check("XAUUSD", T0, now=T0)     # gold only cares about USD
        self.assertEqual(c["status"], "clear")
        self.assertFalse(c["hold"])
        self.assertIn("No high-impact news for USD", c["note"])

    def test_upcoming_heads_up_outside_window(self):
        cal = calendar_with([ff_item("FOMC Statement", "USD", T0 + timedelta(hours=5))])
        with mock.patch.object(settings, "news_guard", "hold"):
            c = cal.check("XAUUSD", T0, now=T0)
        self.assertEqual(c["status"], "clear")
        self.assertFalse(c["hold"])
        self.assertEqual(len(c["upcoming"]), 1)
        self.assertIn("Heads-up: USD FOMC Statement in 5h", c["note"])

    def test_off_mode_does_nothing(self):
        cal = calendar_with([ff_item("CPI m/m", "USD", T0)])
        with mock.patch.object(settings, "news_guard", "off"):
            self.assertEqual(cal.check("XAUUSD", T0, now=T0)["status"], "off")

    def test_feed_down_fails_open_with_warning_and_backs_off(self):
        cal = news.Calendar(cache_file=Path(_testenv.TMP_DIR) / "missing.json")
        with mock.patch.object(settings, "news_guard", "hold"), \
             mock.patch.object(news.Calendar, "_download",
                               side_effect=urllib.error.URLError("no route")) as dl:
            c = cal.check("XAUUSD", T0, now=T0)
            self.assertEqual(c["status"], "unknown")
            self.assertFalse(c["hold"])                       # never blocks just because the feed is down
            self.assertIn("unavailable", c["note"])
            calls = dl.call_count
            cal.check("XAUUSD", T0 + timedelta(minutes=5), now=T0 + timedelta(minutes=5))
            self.assertEqual(dl.call_count, calls)            # waits before retrying

    def test_rate_limited_html_page_is_handled(self):
        cal = news.Calendar(cache_file=Path(_testenv.TMP_DIR) / "missing2.json")
        resp = mock.MagicMock()
        resp.__enter__.return_value.read.return_value = b"<html>Request Denied</html>"
        with mock.patch("urllib.request.urlopen", return_value=resp):
            self.assertFalse(cal.refresh(T0))
        self.assertIn("JSON", cal.error)

    def test_refresh_saves_and_reloads_from_disk(self):
        path = Path(_testenv.TMP_DIR) / "saved.json"
        items = [ff_item("CPI m/m", "USD", T0 + timedelta(hours=1))]
        cal = news.Calendar(cache_file=path)
        with mock.patch.object(news.Calendar, "_download", side_effect=[items, []]):
            self.assertTrue(cal.refresh(T0, force=True))
        again = news.Calendar(cache_file=path)
        self.assertEqual(len(again.events), 1)
        self.assertTrue(again.usable(T0))
        self.assertFalse(again.usable(T0 + timedelta(days=4)))   # too old to trust


SIG = {"symbol": "XAUUSD", "timeframe": "H4", "strategy": "EMA_Pullback_H4", "side": "BUY", "setup": "pullback",
       "entry": 2650.0, "sl": 2620.0, "tp": 2710.0, "tp1": 2680.0, "reason": "Pullback to EMA20",
       "indicators": {"rsi14": 55.2, "atr14": 12.0}, "htf_trend": None}


class ExplainTests(unittest.TestCase):
    def setUp(self):
        self.ex = explain.Explainer()

    def test_rule_based_when_off(self):
        out = self.ex.explain(SIG)
        self.assertEqual(out["source"], "rules")
        self.assertIn("H4 BUY", out["why"])
        self.assertIn("2.5x ATR", out["why"])
        self.assertIn("TP1", out["why"])

    def _on(self, provider="gemini"):
        return mock.patch.multiple(settings, llm_provider=provider, llm_api_key="test-key-not-real")

    def test_gemini_reply_is_used(self):
        reply = {"candidates": [{"content": {"parts": [
            {"text": "WHY: Gold is in an H4 uptrend and pulled back to the 20 EMA before closing higher.\n"
                     "CAUTION: none"}]}}]}
        with self._on(), mock.patch.object(explain, "_post", return_value=reply) as post:
            out = self.ex.explain(SIG)
        self.assertEqual(out["source"], "gemini")
        self.assertIn("pulled back", out["why"])
        self.assertEqual(out["caution"], "")
        url, body, headers, _ = post.call_args[0]
        self.assertIn("gemini-flash-lite-latest:generateContent", url)
        self.assertEqual(headers["x-goog-api-key"], "test-key-not-real")   # key in a header, not the URL
        self.assertNotIn("test-key-not-real", url)

    def test_groq_openai_style_reply(self):
        reply = {"choices": [{"message": {"content": "WHY: Trend pullback.\nCAUTION: The stop is wide."}}]}
        with self._on("groq"), mock.patch.object(explain, "_post", return_value=reply) as post:
            out = self.ex.explain(SIG)
        self.assertEqual((out["source"], out["caution"]), ("groq", "The stop is wide."))
        self.assertEqual(post.call_args[0][2]["Authorization"], "Bearer test-key-not-real")

    def test_rate_limit_falls_back_and_cools_down(self):
        err = urllib.error.HTTPError("u", 429, "Too Many Requests", {}, io.BytesIO(b""))
        with self._on(), mock.patch.object(explain, "_post", side_effect=err) as post:
            self.assertEqual(self.ex.explain(SIG, now=T0)["source"], "rules")
            self.assertEqual(self.ex.explain(SIG, now=T0 + timedelta(minutes=5))["source"], "rules")
            self.assertEqual(post.call_count, 1)              # no hammering during the cooldown
        self.assertIn("429", self.ex.last_error)

    def test_timeout_falls_back(self):
        with self._on(), mock.patch.object(explain, "_post", side_effect=TimeoutError()):
            self.assertEqual(self.ex.explain(SIG)["source"], "rules")

    def test_trade_call_is_rejected(self):
        reply = {"choices": [{"message": {"content": "WHY: Weak setup, I would not take this trade.\nCAUTION: none"}}]}
        with self._on("groq"), mock.patch.object(explain, "_post", return_value=reply):
            self.assertEqual(self.ex.explain(SIG)["source"], "rules")

    def test_daily_cap(self):
        reply = {"choices": [{"message": {"content": "WHY: Trend pullback.\nCAUTION: none"}}]}
        with self._on("groq"), mock.patch.object(settings, "llm_max_calls_per_day", 1), \
             mock.patch.object(explain, "_post", return_value=reply) as post:
            self.assertEqual(self.ex.explain(SIG, now=T0)["source"], "groq")
            self.assertEqual(self.ex.explain(SIG, now=T0)["source"], "rules")
            self.assertEqual(self.ex.explain(SIG, now=T0 + timedelta(days=1))["source"], "groq")
            self.assertEqual(post.call_count, 2)

    def test_calendar_note_wins_over_model_caution(self):
        ctx = {"status": "blocked", "hold": True, "note": "USD CPI m/m in 20 min: signal held back.",
               "blocking": [], "upcoming": []}
        reply = {"choices": [{"message": {"content": "WHY: Trend pullback.\nCAUTION: none"}}]}
        with self._on("groq"), mock.patch.object(explain, "_post", return_value=reply):
            out = self.ex.explain(SIG, ctx)
        self.assertEqual(out["caution"], ctx["note"])

    def test_message_shows_why_news_and_hold(self):
        msg = notifier.signal_message("XAUUSD", "H4", "EMA_Pullback_H4", "BUY", 2650.0, 2620.0, 2710.0, T0,
                                      tp1=2680.0, why="Trend pullback.", why_source="gemini",
                                      news_note="USD CPI m/m in 20 min: signal held back.", held=True)
        self.assertIn("HELD BACK FOR NEWS", msg)
        self.assertIn("AI note, explains only", msg)
        self.assertIn("USD CPI", msg)
        plain = notifier.signal_message("XAUUSD", "H4", "S", "BUY", 1.0, 0.5, 2.0, T0, why="Rules text.",
                                        why_source="rules")
        self.assertNotIn("HELD", plain)
        self.assertNotIn("AI note", plain)


class EngineNewsTests(unittest.TestCase):
    """The scan saves HELD signals inside a news window and attaches the explanation."""

    def setUp(self):
        from database import Base, SessionLocal, engine as db_engine
        import signal_engine
        from test_signal_engine import FakeProvider, buy_setup, first_signal_index, make_candles
        Base.metadata.drop_all(bind=db_engine)
        Base.metadata.create_all(bind=db_engine)
        self.db = SessionLocal()
        full = buy_setup()
        i, _ = first_signal_index(make_candles(full))
        candles = make_candles(full[: i + 1])
        self.eng = signal_engine.SignalEngine()
        self.eng.symbols, self.eng.intervals = ["XAUUSD"], ["1h"]
        self.eng.primary, self.eng.fallback = FakeProvider("twelvedata", candles), None
        self.bar_close = candles[-1].time + timedelta(hours=1)

    def tearDown(self):
        self.db.close()

    def _scan(self, mode, items):
        now = datetime.now(timezone.utc)
        with mock.patch.object(settings, "news_guard", mode), \
             mock.patch.object(news, "calendar", calendar_with(items, now)), \
             mock.patch.object(notifier, "enabled", return_value=True), \
             mock.patch.object(notifier, "send", return_value=True) as send:
            results = self.eng.scan(self.db)
        return results, [c.args[0] for c in send.call_args_list]

    def test_hold_mode_saves_held_signal_and_never_tracks_it(self):
        from models import Signal
        results, sent = self._scan("hold", [ff_item("CPI m/m", "USD", self.bar_close + timedelta(minutes=20))])
        self.assertTrue(results[0]["held"])
        sig = self.db.query(Signal).one()
        self.assertEqual(sig.status, "HELD")
        self.assertIn("CPI", sig.news_note)
        self.assertEqual(sig.why_source, "rules")
        self.assertTrue(sig.why)
        self.assertTrue(any("HELD BACK FOR NEWS" in m for m in sent))
        self.assertEqual(self.eng.track_open(self.db), [])     # HELD is not PENDING, so never scored
        self.assertEqual(self.eng.live_stats(self.db)["open"], 0)

    def test_flag_mode_keeps_signal_open_with_warning(self):
        from models import Signal
        results, sent = self._scan("flag", [ff_item("CPI m/m", "USD", self.bar_close + timedelta(minutes=20))])
        sig = self.db.query(Signal).one()
        self.assertEqual(sig.status, "PENDING")
        self.assertIn("extra care", sig.news_note)
        self.assertTrue(any("📰" in m and "HELD" not in m for m in sent))

    def test_quiet_calendar_and_api_fields(self):
        from fastapi.testclient import TestClient
        import main
        self._scan("hold", [ff_item("BOJ Policy Rate", "JPY", self.bar_close + timedelta(minutes=10))])
        with TestClient(main.app) as client:
            rows = client.get("/api/signals").json()
            self.assertEqual(rows[0]["status"], "PENDING")
            self.assertIn("No high-impact news for USD", rows[0]["news_note"])
            self.assertTrue(rows[0]["why"])
            st = client.get("/api/engine/status").json()
            self.assertIn("news", st)
            self.assertEqual(st["llm"]["provider"], "off")

    def test_explainer_crash_never_blocks_a_signal(self):
        from models import Signal
        with mock.patch.multiple(settings, llm_provider="gemini", llm_api_key="test-key-not-real"), \
             mock.patch.object(explain, "_post", side_effect=ValueError("bad json")):
            self._scan("off", [])
        self.assertEqual(self.db.query(Signal).one().why_source, "rules")


if __name__ == "__main__":
    unittest.main()


class ConfigTests(unittest.TestCase):
    def test_blank_provider_guessed_from_key_and_provider_name_as_model_ignored(self):
        ex = explain.Explainer()
        with mock.patch.multiple(settings, llm_provider="", llm_api_key="AQ.not-a-real-key", llm_model="gemini"):
            self.assertEqual(ex.provider(), "gemini")
            self.assertEqual(ex.model(), "gemini-flash-lite-latest")
            self.assertTrue(ex.enabled())
        with mock.patch.multiple(settings, llm_provider="", llm_api_key="gsk_x"):
            self.assertEqual(ex.provider(), "groq")

    def test_off_and_missing_key_explained(self):
        ex = explain.Explainer()
        with mock.patch.multiple(settings, llm_provider="off", llm_api_key="k"):
            self.assertFalse(ex.enabled())
            self.assertIn("LLM_PROVIDER=off", ex.status()["problem"])
        with mock.patch.multiple(settings, llm_provider="gemini", llm_api_key=""):
            self.assertIn("empty", ex.test()["problem"])

    def test_test_button_reports_provider_error(self):
        ex = explain.Explainer()
        with mock.patch.multiple(settings, llm_provider="gemini", llm_api_key="k"), \
             mock.patch.object(explain, "_post", side_effect=TimeoutError()):
            r = ex.test()
        self.assertFalse(r["ok"])
        self.assertIn("TimeoutError", r["problem"])

"""ForgeHub listener tests (forgehub/): fake Telegram, fake Forges, no network."""

import os
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _testenv  # noqa: E402,F401
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from forgehub import forges as fg  # noqa: E402
from forgehub.config import Settings  # noqa: E402
from forgehub.hub import Hub  # noqa: E402

NOW = datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)


class FakeTg:
    def __init__(self):
        self.sent = []

    def send(self, html):
        self.sent.append(html)

    def call(self, *a, **k):
        return {}


class FakeForge(fg.Forge):
    def __init__(self, key, name, up=True, today=None, can_pause=True):
        super().__init__("http://x")
        self.key, self.name, self.icon = key, name, "*"
        self.is_up, self.paused, self._today, self.can_pause = up, False, today or {}, can_pause
        self.calls = []

    def _check(self):
        if not self.is_up:
            raise fg.ForgeDown("refused")

    def status(self):
        self._check()
        return {"paused": self.paused, "lines": ["line <1>"]}

    def pause(self):
        self._check()
        self.calls.append("pause")
        self.paused = True
        return "paused"

    def resume(self):
        self._check()
        self.calls.append("resume")
        self.paused = False
        return "resumed"

    def today(self):
        self._check()
        return self._today


def make(forges=None, chat="42", summary=""):
    s = Settings(token="t", chat_id=chat, hub_key="k", utc_offset=2, daily_summary_at=summary)
    forges = forges or {
        "signalforge": FakeForge("signalforge", "SignalForge", today={"closed": 2, "wins": 1, "losses": 1,
                                                                       "net_r": 1.0, "new": 1, "open": 2}),
        "scalpforge": FakeForge("scalpforge", "ScalpForge", today={"closed": 3, "wins": 2, "losses": 1,
                                                                    "net_r": 0.5, "pnl": 12.3, "currency": "ZAR"}),
        "tradeforge": FakeForge("tradeforge", "TradeForge", up=False),
        "cryptoforge": FakeForge("cryptoforge", "CryptoForge", can_pause=False),
    }
    return Hub(s, tg=FakeTg(), forges=forges, clock=lambda: NOW)


def msg(text, chat_id=42, chat_type="private", date=None):
    return {"update_id": 1, "message": {"chat": {"id": chat_id, "type": chat_type}, "text": text,
                                        "date": int((date or NOW).timestamp())}}


class AuthTests(unittest.TestCase):
    def test_only_owner_private_chat(self):
        h = make()
        h.handle_update(msg("/pause all", chat_id=99))
        h.handle_update(msg("/pause all", chat_type="group"))
        self.assertEqual(h.tg.sent, [])
        self.assertEqual(h.forges["scalpforge"].calls, [])
        h.handle_update(msg("/pause all"))
        self.assertEqual(h.forges["scalpforge"].calls, ["pause"])

    def test_old_commands_dropped(self):
        h = make()
        h.handle_update(msg("/pause all", date=datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)))
        self.assertEqual(h.forges["scalpforge"].calls, [])


class CommandTests(unittest.TestCase):
    def test_status_escapes_and_marks_down(self):
        out = make().command("/status")
        self.assertIn("line &lt;1&gt;", out)
        self.assertIn("TradeForge</b>: ⚫ not running", out)

    def test_pause_one_by_alias(self):
        h = make()
        out = h.command("/pause scalp")
        self.assertEqual(h.forges["scalpforge"].calls, ["pause"])
        self.assertEqual(h.forges["signalforge"].calls, [])
        self.assertIn("ScalpForge", out)

    def test_pause_all_skips_unpausable_and_reports_down(self):
        h = make()
        out = h.command("/pause all")
        self.assertIn("not running, nothing to pause", out)
        self.assertNotIn("CryptoForge", out)

    def test_pause_needs_target(self):
        h = make()
        self.assertIn("Which one", h.command("/pause"))
        self.assertIn("don't know", h.command("/pause banana"))
        self.assertEqual(h.forges["scalpforge"].calls, [])

    def test_today_totals_r(self):
        out = make().command("/today")
        self.assertIn("+1.00R", out)
        self.assertIn("+12.30 ZAR", out)
        self.assertIn("Total: +1.50R", out)
        self.assertIn("02:00 your time", out)

    def test_resolve(self):
        self.assertEqual(fg.resolve("Scalp"), "scalpforge")
        self.assertEqual(fg.resolve("ScalpForge"), "scalpforge")
        self.assertEqual(fg.resolve("signal"), "signalforge")
        self.assertEqual(fg.resolve("ALL"), "all")
        self.assertIsNone(fg.resolve("rm -rf"))


class WatchTests(unittest.TestCase):
    def test_up_down_alerts_only_on_change(self):
        h = make()
        h.watch_once()                      # first look: no alerts
        self.assertEqual(h.tg.sent, [])
        h.forges["tradeforge"].is_up = True
        h.forges["scalpforge"].is_up = False
        h.watch_once()
        self.assertEqual(len(h.tg.sent), 2)
        self.assertTrue(any("TradeForge</b> is back online" in m for m in h.tg.sent))
        self.assertTrue(any("ScalpForge</b> went offline" in m and "WARNING" in m for m in h.tg.sent))
        h.watch_once()
        self.assertEqual(len(h.tg.sent), 2)

    def test_daily_summary_once(self):
        h = make(summary="11:30")           # 10:00 UTC = 12:00 local, so it is due
        self.assertTrue(h.summary_due())
        h.last_summary_day = h._local(NOW).date()
        self.assertFalse(h.summary_due())
        self.assertFalse(make(summary="13:00").summary_due())
        self.assertFalse(make(summary="").summary_due())


class ScalpAdapterTests(unittest.TestCase):
    def test_today_from_status(self):
        f = fg.ScalpForge("http://x")
        today_iso = datetime.now(timezone.utc).isoformat()
        f._raw = lambda: {"account": {"currency": "ZAR"}, "positions": [{}],
                          "deals": [{"profit": 5}, {"profit": -2}],
                          "events": [{"kind": "exit", "time": today_iso, "r": 1.0},
                                     {"kind": "exit", "time": today_iso, "r": -0.5},
                                     {"kind": "exit", "time": "2020-01-01T00:00:00+00:00", "r": 9}]}
        d = f.today()
        self.assertEqual((d["closed"], d["wins"], d["losses"], d["net_r"], d["pnl"], d["open"]),
                         (2, 1, 1, 0.5, 3.0, 1))


class ConfigTests(unittest.TestCase):
    def test_load_and_problems(self):
        s = Settings.load({"TELEGRAM_BOT_TOKEN": "x", "TELEGRAM_CHAT_ID": "1", "SCALPFORGE_URL": "http://h:1/"})
        self.assertEqual(s.urls["scalpforge"], "http://h:1")
        self.assertEqual(len(s.problems()), 1)      # only the hub key missing


class SignalForgeLinkTests(unittest.TestCase):
    def test_from_signalforge_settings(self):
        from config import settings
        s = Settings.from_signalforge(settings)
        self.assertEqual(s.urls["scalpforge"], "http://127.0.0.1:8765")
        self.assertEqual(s.daily_summary_at, "21:00")

    def test_in_process_adapter(self):
        from unittest import mock
        import hub_api
        from pathlib import Path
        with mock.patch.object(hub_api, "STATE_FILE", Path(_testenv.TMP_DIR) / "hub_state_link.json"):
            f = hub_api.LocalForge()
            self.assertFalse(f.status()["paused"])
            f.pause()
            self.assertTrue(f.status()["paused"])
            f.resume()
            self.assertIn("closed", f.today())

    def test_listener_off_without_token(self):
        import main
        self.assertIsNone(main._start_forgehub())


class LayoutTests(unittest.TestCase):
    def test_header(self):
        from forgehub import layout
        self.assertEqual(layout.header("tradeforge", "signal", unproven=True),
                         "🛠 <b>TradeForge</b> │ 📈 <b>SIGNAL</b> · ⚠️ <b>UNPROVEN</b>")
        self.assertIn("ACTIVITY", layout.header("scalpforge", "nonsense"))

    def test_signalforge_signal_is_labelled(self):
        from unittest import mock
        import notifier
        with mock.patch.object(notifier, "enabled", return_value=True), mock.patch.object(notifier, "_call") as call:
            notifier.send("x", kind="signal", unproven=True)
        text = call.call_args[0][1]["text"]
        self.assertTrue(text.startswith("📡 <b>SignalForge</b> │ 📈 <b>SIGNAL</b> · ⚠️ <b>UNPROVEN</b>\n"))


class LockTests(unittest.TestCase):
    def test_only_one_listener(self):
        a = Hub.take_lock()
        self.assertIsNotNone(a)
        self.assertIsNone(Hub.take_lock())
        a.close()
        b = Hub.take_lock()
        self.assertIsNotNone(b)
        b.close()


if __name__ == "__main__":
    unittest.main()

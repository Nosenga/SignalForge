"""Bitcoin buy alert (btc_alert.py): the rule, and what gets sent when."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _testenv  # noqa: E402,F401

import btc_alert as ba  # noqa: E402

T0 = 1767571200000            # Mon 5 Jan 2026 00:00 UTC


def series(n=402, last=None, step=1.0):
    """Slow rise with flat highs until the last closed candle; the final candle is still forming."""
    c = []
    for i in range(n):
        p = 1000 + step * i
        c.append((T0 + i * ba.BAR, p, p + 50, p - 50, p))
    if last is not None:                       # last closed candle breaks out
        t, o, h, l, _ = c[-2]
        c[-2] = (t, o, last, l, last)
        c[-1] = (c[-1][0], last, last + 1, last - 1, last)
    return c


def weekday_series(up=True):
    n = 402
    while True:
        c = series(n, last=3000 if up else None)
        if ba.datetime.fromtimestamp(c[-1][0] / 1000, ba.timezone.utc).weekday() in (1, 2):
            return c
        n += 1


class RuleTests(unittest.TestCase):
    def test_breakout_in_uptrend(self):
        c = weekday_series()
        t = ba.replay(c)[-1]
        self.assertEqual(t["at"], c[-1][0])
        self.assertEqual(t["entry"], 3000)
        self.assertAlmostEqual(t["target"] - 3000, 3 * (3000 - t["stop"]))
        self.assertIsNone(t["exit"])

    def test_no_signal_from_forming_candle_or_without_breakout(self):
        c = weekday_series(up=False)
        self.assertEqual(ba.replay(c), [])
        t = c[-1]
        c[-1] = (t[0], t[1], 9000, t[3], 9000)
        self.assertEqual(ba.replay(c), [])

    def test_no_buy_in_downtrend(self):
        c = [(t, 5000 - p, 5050 - p, 4950 - p, 5000 - p) for t, p, *_ in weekday_series(up=False)]
        top = max(x[2] for x in c[-57:-2]) + 1          # a breakout that is still under the 50-day average
        c[-2] = (c[-2][0], c[-2][1], top, c[-2][3], top)
        self.assertEqual(ba._indicators(c)[1][-2], -1)
        self.assertEqual(ba.replay(c), [])

    def test_weekend_skipped(self):
        n = 402
        while ba.datetime.fromtimestamp((T0 + (n - 1) * ba.BAR) / 1000, ba.timezone.utc).weekday() != 5:
            n += 1
        self.assertEqual(ba.replay(series(n, last=3000)), [])

    def _after(self, bars):
        c = weekday_series()
        e, t = c.pop(), None
        for k, (o, h, l, cl) in enumerate(bars):
            t = e[0] + k * ba.BAR
            c.append((t, o, h, l, cl))
        return ba.replay(c)

    def test_stop_first_target_and_time(self):
        self.assertEqual(self._after([(3000, 99999, 10, 3000)])[-1]["exit"]["kind"], "stop")
        t = self._after([(3000, 99999, 2999, 3000)])[-1]
        self.assertEqual(t["exit"]["kind"], "target")
        self.assertAlmostEqual(t["r"], 3)
        t = self._after([(3000, 3001, 2999, 3000)] * 62)
        self.assertEqual((t[0]["exit"]["kind"], t[0]["exit"]["at"] - t[0]["at"]), ("time", 10 * ba.DAY))


class SendTests(unittest.TestCase):
    def setUp(self):
        self.sent, self.ok = [], True
        d = tempfile.mkdtemp()
        for p in (mock.patch.object(ba, "STATE_FILE", Path(d) / "s.json"),
                  mock.patch.object(ba.notifier, "send", self._send)):
            p.start()
            self.addCleanup(p.stop)
        self.c = weekday_series()
        self.now = self.c[-1][0] + 10_000

    def _send(self, text, kind="activity", unproven=False):
        if self.ok:
            self.sent.append((kind, text))
        return self.ok

    def _on(self):
        ba._save({"since": self.now - ba.DAY, "entries": {}, "exits": []})

    def test_first_run_says_it_is_on_and_sends_no_old_signal(self):
        self.assertTrue(ba.check(self.now, self.c))
        self.assertTrue(ba.check(self.now + 5000, self.c))
        self.assertEqual(len(self.sent), 1)
        self.assertIn("is on", self.sent[0][1])

    def test_signal_once_then_result_once(self):
        self._on()
        for _ in range(2):
            self.assertTrue(ba.check(self.now, self.c))
        self.assertEqual([k for k, _ in self.sent], ["signal"])
        t, o, _, l, cl = self.c[-1]
        c = self.c[:-1] + [(t, o, 99999, l, cl)]
        for _ in range(2):
            self.assertTrue(ba.check(self.now, c))
        self.assertEqual([k for k, _ in self.sent], ["signal", "result"])

    def test_late_signal_is_marked_missed_and_has_no_result(self):
        self._on()
        self.assertTrue(ba.check(self.now + 3600_000, self.c))
        self.assertIn("Missed", self.sent[0][1])
        t, o, _, l, cl = self.c[-1]
        self.assertTrue(ba.check(self.now + 3600_000, self.c[:-1] + [(t, o, 99999, l, cl)]))
        self.assertEqual(len(self.sent), 1)

    def test_failed_send_is_retried(self):
        self._on()
        self.ok = False
        self.assertFalse(ba.check(self.now, self.c))
        self.ok = True
        self.assertTrue(ba.check(self.now, self.c))
        self.assertEqual(len(self.sent), 1)

    def test_waits_for_the_new_candle(self):
        self._on()
        self.assertFalse(ba.check(self.now + ba.BAR, self.c))
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()

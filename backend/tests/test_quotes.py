"""Live quotes for the dashboard: read-only MT5 ticks, unknown symbols dropped, never raises."""
import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _testenv  # noqa: E402,F401


class FakeQuotes:
    name = "mt5"

    def __init__(self, fail=False):
        self.fail, self.asked = fail, None

    def quotes(self, symbols):
        self.asked = list(symbols)
        if self.fail:
            raise RuntimeError("MT5 closed")
        return {s: {"bid": 1.0, "ask": 1.1, "time": 0} for s in symbols}


class QuotesTests(unittest.TestCase):
    def setUp(self):
        import signal_engine
        self.eng = signal_engine.SignalEngine()

    def test_only_known_symbols_and_mt5_source(self):
        p = FakeQuotes()
        self.eng.primary, self.eng.fallback = p, None
        r = self.eng.quotes(["XAUUSD", "NOPE", "XAUUSD", "USDJPY"])
        self.assertEqual(p.asked, ["XAUUSD", "USDJPY"])
        self.assertEqual(r["source"], "mt5")
        self.assertEqual(set(r["quotes"]), {"XAUUSD", "USDJPY"})

    def test_provider_without_quotes_gives_empty(self):
        self.eng.primary, self.eng.fallback = SimpleNamespace(name="twelvedata"), None
        self.assertEqual(self.eng.quotes(["XAUUSD"]), {"source": None, "quotes": {}})

    def test_error_never_raises(self):
        self.eng.primary, self.eng.fallback = FakeQuotes(fail=True), None
        r = self.eng.quotes(["XAUUSD"])
        self.assertEqual(r["quotes"], {})
        self.assertIn("MT5 closed", r["error"])

    def test_endpoint(self):
        from fastapi.testclient import TestClient
        import main
        eng = main.signal_engine
        saved = eng.primary, eng.fallback
        self.addCleanup(lambda: setattr(eng, "primary", saved[0]) or setattr(eng, "fallback", saved[1]))
        eng.primary, eng.fallback = FakeQuotes(), None
        r = TestClient(main.app).get("/api/quotes?symbols=xauusd,bad")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(list(r.json()["quotes"]), ["XAUUSD"])


if __name__ == "__main__":
    unittest.main()

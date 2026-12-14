"""Offline tests for the advisory ML score (ml_score.py). It must be shown and tracked, never block.

Run from the backend folder:
    python -m unittest discover -s tests -v
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _testenv  # noqa: E402  (isolated settings; must load before config)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import settings  # noqa: E402
import ml_score  # noqa: E402
import notifier  # noqa: E402


class _Any(dict):
    """Every setup, symbol and timeframe is 'known' to the fake model."""
    def __contains__(self, k):
        return True

    def __getitem__(self, k):
        return 0


class _FakeModel:
    def __init__(self, p):
        self.p = p

    def predict_proba(self, X):
        import numpy as np
        return np.array([[1 - self.p, self.p]] * len(X))


def fake_model(p=0.45):
    import ml_filter
    return {"model": _FakeModel(p), "features": ml_filter.FEATURES, "strat_ids": _Any(), "sym_ids": _Any(),
            "tf_ids": _Any(), "bands": [0.3, 0.4], "base_win_rate": 0.33,
            "summary": {"passed": False, "auc": {"test": 0.516}, "generated": "2026-12-14T00:00:00+00:00"}}


class EngineMlTests(unittest.TestCase):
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

    def scan(self, model=None, **patches):
        with mock.patch.object(ml_score.scorer, "model", return_value=model or fake_model()), \
             mock.patch.object(notifier, "enabled", return_value=True), \
             mock.patch.object(notifier, "send", return_value=True) as send:
            self.eng.scan(self.db)
        return send

    def test_score_saved_sent_and_tracked(self):
        from models import Signal
        send = self.scan(fake_model(0.45))
        sig = self.db.query(Signal).one()
        self.assertEqual(sig.status, "PENDING")                 # the score never changes the signal
        self.assertEqual((sig.ml_p, sig.ml_band, sig.ml_base), (0.45, "High", 0.33))
        msg = send.call_args_list[0][0][0]
        self.assertIn("ML score", msg)
        self.assertIn("45% win chance", msg)
        self.assertIn("unproven", msg)

        sig.status = "LOSS"
        sig.raw_payload = sig.raw_payload[:-1] + ', "result": {"r": -1.0}}'
        self.db.commit()
        groups = {g["band"]: g for g in self.eng.ml_stats(self.db)["groups"]}
        self.assertEqual((groups["High"]["losses"], groups["High"]["predicted_win_rate"],
                          groups["High"]["win_rate"], groups["ALL"]["net_r"]), (1, 45.0, 0.0, -1.0))

    def test_low_score_still_goes_out(self):
        from models import Signal
        send = self.scan(fake_model(0.05))
        sig = self.db.query(Signal).one()
        self.assertEqual((sig.status, sig.ml_band), ("PENDING", "Low"))
        self.assertEqual(send.call_count, 1)

    def test_scorer_crash_still_sends_signal(self):
        from models import Signal
        with mock.patch.object(ml_score.scorer, "score", side_effect=RuntimeError("boom")), \
             mock.patch.object(notifier, "enabled", return_value=True), \
             mock.patch.object(notifier, "send", return_value=True) as send:
            self.eng.scan(self.db)
        sig = self.db.query(Signal).one()
        self.assertIsNone(sig.ml_p)
        self.assertEqual(send.call_count, 1)
        self.assertNotIn("ML score", send.call_args_list[0][0][0])

    def test_switched_off(self):
        from models import Signal
        with mock.patch.object(settings, "ml_score", False):
            self.scan()
        self.assertIsNone(self.db.query(Signal).one().ml_p)

    def test_no_model_file(self):
        from models import Signal
        s = ml_score.Scorer(path=os.path.join(_testenv.TMP_DIR, "missing.pkl"))
        with mock.patch.object(ml_score, "scorer", s):
            self.eng.scan(self.db)
            self.assertIn("No model", s.status()["problem"])
        self.assertIsNone(self.db.query(Signal).one().ml_p)

    def test_api_fields(self):
        from fastapi.testclient import TestClient
        import main
        self.scan()
        with mock.patch.object(ml_score.scorer, "model", return_value=fake_model()), TestClient(main.app) as client:
            row = client.get("/api/signals").json()[0]
            self.assertEqual((row["ml_p"], row["ml_band"]), (0.45, "High"))
            self.assertIn("groups", client.get("/api/signals/ml-stats").json())
            self.assertTrue(client.get("/api/engine/status").json()["ml"]["loaded"])


@unittest.skipUnless(os.path.exists(ml_score.MODEL_PATH), "no trained model (run python ml_filter.py)")
class RealModelTests(unittest.TestCase):
    def test_real_model_scores_a_signal(self):
        from test_signal_engine import buy_setup, make_candles
        candles = make_candles(buy_setup())
        out = ml_score.Scorer().score(candles, len(candles) - 1, "XAUUSD", "4h", "EMA_Pullback_H4", "BUY",
                                      candles[-1].close, candles[-1].close - 5)
        self.assertGreaterEqual(out["p"], 0)
        self.assertLessEqual(out["p"], 1)
        self.assertIn(out["band"], ("Low", "Mid", "High"))
        self.assertIn("win chance", ml_score.one_line(out))


if __name__ == "__main__":
    unittest.main()

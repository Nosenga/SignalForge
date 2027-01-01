"""Advisory ML score for each new live signal. Free and local (scikit-learn), no LLM.

The model is the one ml_filter.py trains (ml_state/ml_filter.pkl). It gives each signal an
estimated chance of winning and a band (Low / Mid / High, relative to the other signals it
saw in validation). It is SHOWN on the dashboard and in Telegram and tracked against real
results (GET /api/signals/ml-stats), but it never blocks, holds or changes a signal.

Be honest about it: on held-out history the model was no better than a coin flip
(reports/ml_filter.md). The live tracking is there so it can prove itself, or not, on real
trades. Turn it off with ML_SCORE=false. If scikit-learn or the model file is missing, or
anything fails, the signal simply goes out without a score.
"""
import logging
import os
import pickle
from typing import Dict, List, Optional

log = logging.getLogger("ml_score")

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(HERE, "ml_state", "ml_filter.pkl")


class Scorer:
    def __init__(self, path: str = MODEL_PATH):
        self.path = path
        self._model: Optional[dict] = None
        self._mtime: Optional[float] = None
        self.problem: Optional[str] = None

    # ----------------------------------------------------------------- model
    def model(self) -> Optional[dict]:
        """The saved model, reloaded when ml_filter.py writes a new one. None if unavailable."""
        try:
            mtime = os.path.getmtime(self.path)
        except OSError:
            self._model, self.problem = None, "No model yet: run python ml_filter.py"
            return None
        if self._model is None or mtime != self._mtime:
            try:
                with open(self.path, "rb") as f:
                    m = pickle.load(f)
                if "strat_ids" not in m:
                    raise ValueError("model file is from an older ml_filter.py; run python ml_filter.py again")
                self._model, self._mtime, self.problem = m, mtime, None
            except Exception as e:          # sklearn missing, old file, corrupt pickle...
                self._model, self.problem = None, f"Could not load the model: {e}"
                log.warning("ML score off: %s", self.problem)
        return self._model

    def status(self) -> dict:
        from config import settings
        m = self.model() if settings.ml_score else None
        s = (m or {}).get("summary", {})
        return {"enabled": settings.ml_score, "loaded": m is not None,
                "problem": None if not settings.ml_score else self.problem,
                "passed_backtest": s.get("passed"), "test_auc": (s.get("auc") or {}).get("test"),
                "trained": s.get("generated"), "setups": sorted((m or {}).get("strat_ids", {})),
                "note": "Advisory only: shown and tracked, never blocks a signal."}

    # ----------------------------------------------------------------- score
    def score(self, candles: List, index: int, symbol: str, interval: str, strategy: str, side: str,
              entry: float, sl: float) -> Optional[Dict]:
        """Score the signal on candles[index] (its candle, already closed). None if it can't."""
        from config import settings
        if not settings.ml_score:
            return None
        m = self.model()
        if m is None:
            return None
        if strategy not in m["strat_ids"] or symbol not in m["sym_ids"] or interval not in m["tf_ids"]:
            return {"p": None, "band": None, "note": f"The model was not trained on {strategy} {symbol}"}
        import pandas as pd
        import ml_filter
        from indicators import atr
        past = candles[: index + 1]
        df = pd.DataFrame({"time": pd.to_datetime([c.time for c in past], utc=True),
                           "open": [c.open for c in past], "high": [c.high for c in past],
                           "low": [c.low for c in past], "close": [c.close for c in past]})
        f_row = ml_filter.features(df).iloc[-1].to_dict()
        a = atr([c.high for c in past], [c.low for c in past], [c.close for c in past], 14)[-1]
        row = ml_filter.signal_features(f_row, symbol, interval, strategy, side, entry, sl, a)
        row.update(strat_id=m["strat_ids"][strategy], sym_id=m["sym_ids"][symbol], tf_id=m["tf_ids"][interval])
        p = float(m["model"].predict_proba(pd.DataFrame([row])[m["features"]])[:, 1][0])
        lo, hi = m["bands"]
        s = m.get("summary", {})
        return {"p": round(p, 3), "band": "Low" if p < lo else "High" if p >= hi else "Mid",
                "base": round(m["base_win_rate"], 3), "passed_backtest": bool(s.get("passed")),
                "test_auc": (s.get("auc") or {}).get("test"), "trained": s.get("generated")}


def one_line(ml: Optional[dict]) -> str:
    """e.g. "High: 41% win chance (typical 33%). Unproven: coin-flip on past data." """
    if not ml or ml.get("p") is None:
        return ""
    proof = "passed its backtest" if ml.get("passed_backtest") else "unproven, coin-flip on past data"
    return (f"{ml['band']}: {ml['p'] * 100:.0f}% win chance (typical {ml['base'] * 100:.0f}%). "
            f"Advisory, {proof}.")


scorer = Scorer()

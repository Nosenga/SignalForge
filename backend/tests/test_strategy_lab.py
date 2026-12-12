"""Offline tests for strategy_lab.py's trade simulator (no MT5, no data files).

Run from the backend folder:   python -m unittest discover -s tests -v
"""
import os
import sys
import unittest

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import strategy_lab as L  # noqa: E402

NET = {"spm": 1.0, "swap": True}
GROSS = {"spm": 0.0, "swap": False}


def bars(sym, rows, start="2026-12-07 08:00", freq="1h", spread=0.0):
    """rows = [(open, high, low, close), ...], UTC, starting on a Monday."""
    t = pd.date_range(start, periods=len(rows), freq=freq, tz="UTC")
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close"])
    df.insert(0, "time", t)
    df["spread"] = spread
    return L.Bars(sym, df, 3600 if freq == "1h" else 86400)


class SimTests(unittest.TestCase):
    def test_stop_wins_when_bar_hits_both(self):
        B = bars("EURUSD", [(1.0, 1.0, 1.0, 1.0), (1.0, 1.02, 0.98, 1.0)])
        tr = L.sim(B, 0, 1, GROSS, dist=0.01, tp_r=1.0)
        self.assertAlmostEqual(tr["r"], -1.0)

    def test_buy_pays_spread_on_entry_sell_on_exit(self):
        B = bars("EURUSD", [(1.0, 1.0, 1.0, 1.0), (1.0, 1.0, 1.0, 1.0), (1.0, 1.0, 1.0, 1.0)], spread=0.001)
        buy = L.sim(B, 0, 1, NET, dist=0.01, exit_idx=2)
        sell = L.sim(B, 0, -1, NET, dist=0.01, exit_idx=2)
        self.assertAlmostEqual(buy["r"], -0.1)
        self.assertAlmostEqual(sell["r"], -0.1)

    def test_gap_through_stop_fills_at_open(self):
        B = bars("EURUSD", [(1.0, 1.0, 1.0, 1.0), (1.0, 1.0, 1.0, 1.0), (0.97, 0.97, 0.96, 0.96)])
        tr = L.sim(B, 0, 1, GROSS, dist=0.01)
        self.assertAlmostEqual(tr["r"], -3.0)

    def test_wednesday_rollover_counts_three_nights(self):
        # Wed 2026-12-09 12:00 UTC to Thu 12:00 UTC crosses one server midnight (a Wednesday rollover).
        B = bars("XAUUSD", [(100.0, 100.0, 100.0, 100.0)] * 30, start="2026-12-09 12:00")
        cost = L.swap_cost(B, 1, int(B.t[0]), int(B.t[24]), 100.0)
        self.assertAlmostEqual(cost, 3 * L.SWAP["XAUUSD"]["long"])
        self.assertEqual(L.swap_cost(B, -1, int(B.t[0]), int(B.t[24]), 100.0), 0.0)


if __name__ == "__main__":
    unittest.main()

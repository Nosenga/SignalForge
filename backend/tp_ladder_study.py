"""What each fixed take-profit (1R, 2R, 3R) would have made on the live setups, full costs (walkforward_live.py
cost model, whole history). Read-only.   python tp_ladder_study.py -> reports/tp_ladder_study.md"""
import json
import os
from datetime import datetime, timezone

import numpy as np

import strategy_lab as L
import symbol_scan as S
import target_study as T
import walkforward_live as W
from scale_out_study import candles
from strategies import ema_trend


def manage_tp(B, i, side, dist, tp_r, spm, slip):
    s = i + 1
    if s >= B.n:
        return None
    sp = B.sp * spm
    e = B.o[s]
    fill = (e + sp[s] if side > 0 else e) + side * slip
    sl, tp = e - side * dist, e + side * tp_r * dist
    for j in range(s, min(s + T.EXPIRY, B.n)):
        xo, xh, xl = (B.o[j], B.h[j], B.l[j]) if side > 0 else (B.o[j] + sp[j], B.h[j] + sp[j], B.l[j] + sp[j])
        adverse, favour = (xl, xh) if side > 0 else (xh, xl)
        gap = j > s and (xo - sl) * side <= 0
        if gap or (adverse - sl) * side <= 0:
            return side * ((xo if gap else sl) - side * slip - fill) / dist, B.t[j]
        if (favour - tp) * side >= 0:
            return side * ((xo if j > s and (xo - tp) * side >= 0 else tp) - fill) / dist, B.t[j]
    j = s + T.EXPIRY - 1
    if j >= B.n:
        return None
    return side * ((B.c[j] if side > 0 else B.c[j] + sp[j]) - side * slip - fill) / dist, B.t[j]


def main():
    cm = json.load(open(W.COSTS))["symbols"]
    out = ["# Take-profit ladder study: 1R vs 2R vs 3R on the live setups (full costs)\n",
           f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by `python tp_ladder_study.py`. Whole history, "
           "same costs as walkforward_live.md (real spread uplift, slippage, swap). Each column = always exit the whole "
           "trade at that TP (or the stop / 100-candle expiry).\n",
           "| Symbol | Setup | Trades | TP1 (1R): win % / avg R | TP2 (2R): win % / avg R | TP3 (3R): win % / avg R |",
           "|---|---|---|---|---|---|"]
    for sym, tfs in W.LIVE.items():
        c = cm[sym]
        L.SWAP[sym] = {"long": -c["swap_long"], "short": -c["swap_short"]}
        h1floor = S._floor(sym, "1h")
        h4 = S.load(sym, "4h", h1floor)
        if sym == "XAUUSD":
            h4 = h4[h4["time"] >= T.H4_START].reset_index(drop=True)
        trend_at = ema_trend.trend_lookup(candles(h4), 14400)
        for interval, names in tfs.items():
            floor = max(h1floor, S._floor(sym, interval))
            df = h4 if interval == "4h" else S.load(sym, interval, floor)
            B = L.Bars(sym, df, W.SECS[interval])
            sig = W.signals(S.BASE[sym], interval, df, trend_at, set(names))
            cells = []
            for tp_r in (1.0, 2.0, 3.0):
                rs = []
                for i, side, dist, _ in sig:
                    m = manage_tp(B, i, side, dist, tp_r, c["spread_factor"], c["slip"])
                    if m:
                        rs.append(m[0] - L.swap_cost(B, side, int(B.t[i + 1]), int(m[1]), B.o[i + 1]) / dist)
                r = np.array(rs)
                cells.append(f"{(r > 0.05).mean() * 100:.0f}% / {r.mean():+.3f}")
            out.append(f"| {sym} | {' + '.join(names)} ({interval.upper()}) | {len(rs)} | " + " | ".join(cells) + " |")
            print(out[-1], flush=True)
    with open(os.path.join(L.REPORTS, "tp_ladder_study.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()

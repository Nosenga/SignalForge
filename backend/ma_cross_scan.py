"""MA crossover scan (Dec 18): EMA9 crosses EMA21, taken only in the EMA200 direction, on every HFM symbol
with history, on H4 / H1 / M15. Read-only research.

Same simulator, costs and split as symbol_scan_all.py: next-bar-open entry, 2.5xATR14 stop, TP 2R, 100-bar
expiry, spread never below the last year's median, today's HFM swap, stop first. Below H4 the H4 trend must
agree (live rule). Older 70% / newest 30%. Rules fixed in advance; nothing tuned.

    python ma_cross_scan.py   ->  reports/ma_cross_scan.md
"""
import json
import os
import time
from datetime import datetime, timezone
from statistics import NormalDist

import pandas as pd

import strategy_lab as L
import symbol_scan as S
import target_study as T
from indicators import ema
from scale_out_study import candles, run
from strategies import ema_trend

TFS = [("4h", 14400), ("1h", 3600), ("15min", 900)]


def signals(df, trend_at, interval, secs):
    cs = candles(df)
    ind = ema_trend.compute(cs)
    closes = [c.close for c in cs]
    f, s = ema(closes, 9), ema(closes, 21)
    step = pd.Timedelta(seconds=secs).to_pytimedelta()
    out = []
    for i in range(T.WARMUP, len(cs) - 1):
        if None in (f[i], s[i], f[i - 1], s[i - 1]) or ind["ema200"][i] is None or ind["atr"][i] is None:
            continue
        side = 0
        if f[i - 1] <= s[i - 1] and f[i] > s[i] and closes[i] > ind["ema200"][i]:
            side = 1
        elif f[i - 1] >= s[i - 1] and f[i] < s[i] and closes[i] < ind["ema200"][i]:
            side = -1
        if not side:
            continue
        if interval != "4h" and trend_at(cs[i].time + step) != ("up" if side > 0 else "down"):
            continue
        out.append((i, side, 2.5 * ind["atr"][i], "G"))
    return out


def main():
    t0 = time.time()
    specs = json.load(open(os.path.join(S.SCAN, "specs.json")))
    syms = dict(S.BASE)
    for k, v in specs.items():
        syms.setdefault(k, v["digits"])
    rows = []
    for sym in syms:
        if not os.path.exists(S.path(sym, "4h")):
            continue
        S.set_swap(sym, specs.get(sym))
        h1floor = S._floor(sym, "1h") if os.path.exists(S.path(sym, "1h")) else 0
        h4 = S.load(sym, "4h", h1floor)
        if sym == "XAUUSD":
            h4 = h4[h4["time"] >= T.H4_START].reset_index(drop=True)
        trend_at = ema_trend.trend_lookup(candles(h4), 14400)
        for interval, secs in TFS:
            if not os.path.exists(S.path(sym, interval)):
                continue
            floor = max(h1floor, S._floor(sym, interval))
            df = h4 if interval == "4h" else S.load(sym, interval, floor)
            if len(df) < T.WARMUP + 500:
                continue
            B = L.Bars(sym, df, secs)
            if "long_rate" in L.SWAP.get(sym, {}):
                B.crypto = True
            sig = signals(df, trend_at, interval, secs)
            cut = int(B.t[T.WARMUP] + 0.7 * (B.t[-1] - B.t[T.WARMUP]))
            empty = {"tune": T.stats([]), "test": T.stats([])}
            r = run(B, sig, cut, 2.0, False, False).get("G", empty)
            st = run(B, sig, cut, 2.0, False, False, spm=1.5).get("G", empty)
            rows.append(dict(sym=sym, tf=interval, floor=floor, r=r, st=st, cut=str(pd.to_datetime(cut, unit="s").date())))
            print(sym, interval, r["test"]["n"], r["test"]["avg"], r["test"]["t"], flush=True)
    bar = round(NormalDist().inv_cdf(1 - 0.05 / max(1, len(rows))), 2)
    for x in rows:
        tu, te, st = x["r"]["tune"], x["r"]["test"], x["st"]["test"]
        ok = te["n"] >= 100 and st["avg"] > 0 and tu["avg"] > 0 and te["avg"] > 0
        x["verdict"] = "PASS" if ok and te["t"] >= bar else "promising" if ok and te["t"] >= 2 else "no"
    passed = [f"{x['sym']} {x['tf']}" for x in rows if x["verdict"] == "PASS"]
    prom = [f"{x['sym']} {x['tf']}" for x in rows if x["verdict"] == "promising"]
    allte = [x["r"]["test"] for x in rows]
    pos = sum(1 for t in allte if t["avg"] > 0)
    out = ["# MA crossover scan: EMA9/21 cross in the EMA200 direction (held-out, real spread and swap)\n",
           f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC in {(time.time()-t0)/60:.1f} min by "
           "`python ma_cross_scan.py`. Read-only. HFM MT5 history; entry next bar open, 2.5xATR stop, TP 2R, 100-bar "
           "expiry, spread never below the last year's median, today's swap. Below H4 the H4 trend must agree.\n",
           f"{len(rows)} symbol x timeframe tests, so a pass needs **t >= {bar}** on the newest 30% (Bonferroni), plus "
           "100+ trades, positive at 1.5x spread and positive on the older 70%. Promising = t >= 2 with the rest.\n",
           f"**Passed: {len(passed)}**" + (": " + ", ".join(passed) if passed else "") + "  ",
           f"**Promising: {len(prom)}**" + (": " + ", ".join(prom) if prom else "") + "  ",
           f"Positive on the newest 30% at all: {pos} of {len(rows)}\n",
           "| Symbol | TF | Median spread | Older 70%: trades / avg R | Newest 30% from | Trades | Win % | Avg R | t | "
           "Total R | Max DD R | Avg R at 1.5x spread | Verdict |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for x in sorted(rows, key=lambda x: -x["r"]["test"]["t"]):
        tu, te, st = x["r"]["tune"], x["r"]["test"], x["st"]["test"]
        out.append(f"| {x['sym']} | {x['tf'].upper()} | {x['floor']:.5g} | {tu['n']} / {tu['avg']:+.3f} | {x['cut']} | "
                   f"{te['n']} | {te['win']} | {te['avg']:+.3f} | {te['t']} | {te['total']} | {te['dd']} | {st['avg']:+.3f} | "
                   f"{x['verdict']} |")
    with open(os.path.join(L.REPORTS, "ma_cross_scan.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()

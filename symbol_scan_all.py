"""Symbol scan (Dec 16): every SignalForge LIVE setup on every HFM symbol we have MT5 history for.

Read-only research. Same data, simulator and costs as symbol_scan.py / strategy_study.py: next-bar-open
entries, spread never below the last year's median, today's HFM swap, stop first, 100-bar expiry, TP 2R.
Below H4 a signal needs the H4 trend to agree (live rule). Older 70% / newest 30% by time.

Live setups tested per symbol (as in config ACTIVE_STRATEGIES):
  H4  = EMA_Pullback_H4 + EMA_Trend_H4 + SMC_Sweep_H4 (combined, as they run together)
  H1  = EMA_Trend_H1
  M15 = Donchian_Break_M15 (live on gold only so far)
Each setup can also be switched on per symbol (NAME:SYMBOL), so each symbol x setup is one test.

A symbol x setup PASSES only if, on the newest 30%: 100+ trades, t >= Bonferroni bar over all new
tests, positive at 1.5x spread, AND positive on the older 70%. Promising = t >= 2 with the rest.

    python symbol_scan_all.py   ->  reports/symbol_scan_all.md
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
from scale_out_study import candles, run
from strategies import ema_trend, extra

GROUPS = [("4h", 14400, "H4 live (Pullback+Trend+SMC)", {"EMA_Pullback_H4", "EMA_Trend_H4", "SMC_Sweep_H4"}),
          ("1h", 3600, "EMA_Trend_H1", {"EMA_Trend_H1"}),
          ("15min", 900, "Donchian_Break_M15", {"Donchian_Break_M15"})]
CURRENT = {("XAUUSD", "4h"), ("XAUUSD", "1h"), ("XAUUSD", "15min"), ("USDJPY", "4h"), ("USDJPY", "1h")}


def donchian(digits, df, trend_at):
    ema_trend.SL_ATR_MULT = 2.5
    ema_trend.RR = 2.0
    cs = candles(df)
    ind = extra.compute(cs, ema_trend.compute(cs))
    step = pd.Timedelta(minutes=15).to_pytimedelta()
    out = []
    for i in range(max(T.WARMUP, extra.DONCHIAN_N + 2), len(cs) - 1):
        if not extra._ready(ind, i):
            continue
        side = extra._donchian(cs, ind, i)
        if not side:
            continue
        if trend_at(cs[i].time + step) != ("up" if side == "BUY" else "down"):
            continue
        out.append((i, 1 if side == "BUY" else -1, 2.5 * ind["atr"][i], "Donchian_Break_M15"))
    return out


def pooled(res, names):
    tu, te = [], []
    for n in names:
        if n in res:
            tu += res[n]["tune_r"]
            te += res[n]["test_r"]
    return tu, te


def main():
    t0 = time.time()
    specs = json.load(open(os.path.join(S.SCAN, "specs.json")))
    syms = dict(S.BASE)
    for k, v in specs.items():
        syms.setdefault(k, v["digits"])
    rows = []
    for sym, digits in syms.items():
        if not os.path.exists(S.path(sym, "4h")):
            continue
        S.set_swap(sym, specs.get(sym))
        h1floor = S._floor(sym, "1h") if os.path.exists(S.path(sym, "1h")) else 0
        h4 = S.load(sym, "4h", h1floor)
        if sym == "XAUUSD":
            h4 = h4[h4["time"] >= T.H4_START].reset_index(drop=True)
        trend_at = ema_trend.trend_lookup(candles(h4), 14400)
        for interval, secs, label, live in GROUPS:
            if not os.path.exists(S.path(sym, interval)):
                continue
            floor = max(h1floor, S._floor(sym, interval))
            df = h4 if interval == "4h" else S.load(sym, interval, floor)
            if len(df) < T.WARMUP + 500:
                continue
            B = L.Bars(sym, df, secs)
            if "long_rate" in L.SWAP.get(sym, {}):
                B.crypto = True
            if interval == "15min":
                sig = donchian(digits, df, trend_at)
            else:
                sig = [s for s in S.signals(sym, digits, interval, df, trend_at, live)]
            sig = [(i, sd, d, "G") for i, sd, d, n in sig if n in live]
            cut = int(B.t[T.WARMUP] + 0.7 * (B.t[-1] - B.t[T.WARMUP]))
            empty = {"tune": T.stats([]), "test": T.stats([])}
            r = run(B, sig, cut, 2.0, False, False).get("G", empty)
            st = run(B, sig, cut, 2.0, False, False, spm=1.5).get("G", empty)
            rows.append(dict(sym=sym, tf=interval, label=label, floor=floor, r=r, st=st,
                             cut=str(pd.to_datetime(cut, unit="s").date()),
                             start=str(pd.to_datetime(int(B.t[T.WARMUP]), unit="s").date()),
                             cur=(sym, interval) in CURRENT))
            print(sym, interval, r["test"]["n"], r["test"]["avg"], r["test"]["t"], flush=True)
    write(rows, time.time() - t0)


def write(rows, secs):
    new = [r for r in rows if not r["cur"] and r["sym"] != "EURUSD" or r["sym"] == "EURUSD"]
    new = [r for r in rows if not r["cur"]]
    bar = round(NormalDist().inv_cdf(1 - 0.05 / max(1, len(new))), 2)
    for r in rows:
        tu, te, st = r["r"]["tune"], r["r"]["test"], r["st"]["test"]
        ok = te["n"] >= 100 and st["avg"] > 0 and tu["avg"] > 0 and te["avg"] > 0
        r["verdict"] = ("(live now)" if r["cur"] else "PASS" if ok and te["t"] >= bar
                        else "promising" if ok and te["t"] >= 2 else "no")
    passed = [f"{r['sym']} {r['label']}" for r in rows if r["verdict"] == "PASS"]
    prom = [f"{r['sym']} {r['label']}" for r in rows if r["verdict"] == "promising"]
    out = ["# Symbol scan (all live setups x all HFM symbols with history)\n",
           f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC in {secs/60:.1f} min by `python symbol_scan_all.py`. "
           "Read-only. HFM MT5 history; next-bar-open entries, TP 2R, 2.5xATR stop, 100-bar expiry, spread never below "
           "the last year's median, today's HFM swap. Below H4 the H4 trend must agree (live rule).\n",
           f"{len(new)} new symbol x setup tests, so a pass needs **t >= {bar}** on the newest 30% (Bonferroni, one-sided "
           "5%), plus 100+ trades, positive at 1.5x spread and positive on the older 70%. Promising = t >= 2 with the rest.\n",
           f"**Passed: {len(passed)}**" + (": " + ", ".join(passed) if passed else "") + "  ",
           f"**Promising (not enough to go live): {len(prom)}**" + (": " + ", ".join(prom) if prom else "") + "\n",
           "| Symbol | Setup | Median spread | Older 70%: trades / avg R | Newest 30% from | Trades | Win % | Avg R | t | "
           "Total R | Max DD R | Avg R at 1.5x spread | Verdict |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for label in [g[2] for g in GROUPS]:
        rs = sorted([r for r in rows if r["label"] == label], key=lambda r: -r["r"]["test"]["t"])
        for r in rs:
            tu, te, st = r["r"]["tune"], r["r"]["test"], r["st"]["test"]
            out.append(f"| {r['sym']} | {label} | {r['floor']:.5g} | {tu['n']} / {tu['avg']:+.3f} | {r['cut']} | {te['n']} | "
                       f"{te['win']} | {te['avg']:+.3f} | {te['t']} | {te['total']} | {te['dd']} | {st['avg']:+.3f} | {r['verdict']} |")
    with open(os.path.join(L.REPORTS, "symbol_scan_all.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()

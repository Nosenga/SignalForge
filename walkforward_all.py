"""Walk-forward of EVERY SignalForge setup on every symbol with history, on D1 / H4 / H1 / M15 / M5 (Dec 18).

Read-only research. Same method and costs as walkforward_live.py: 4 equal time windows traded with the fixed
rules, real spread x measured factor, slippage on market fills, HFM swap, US summer time handled. Symbols
without a measured cost model use spread x 1.15 and slippage = half the median spread (marked * in the report).
D1 candles are built from H1 history by broker day (New York 17:00 close), as MT5 builds them.
Below H4 the H4 trend must agree (live rule); D1 and H4 have no higher-timeframe filter.

PASS = 100+ trades, 95% CI above zero, positive in 3 of 4 windows, positive at 1.5x spread.
    python walkforward_all.py  ->  reports/walkforward_all.md (+ walkforward_all.json for the engine)
"""
import json
import os
import sys
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd

import strategy_lab as L
import symbol_scan as S
import target_study as T
import walkforward_live as W
from fetch_mt5_history import us_dst
from scale_out_study import candles
from strategies import ema_trend, extra, smc

W.SECS["1d"] = 86400
W.SECS["5min"] = 300
ema_trend.TF_NAMES.setdefault("1d", "D1")
TFS = ["1d", "4h", "1h", "15min", "5min"]


def names_for(interval):
    return ([ema_trend.strategy_name(s, interval) for s in ema_trend.SETUP_NAMES] + [smc.strategy_name(interval)]
            + extra.names_for(interval))


def daily_from_h1(h1):
    df = h1.copy()
    off = df["time"].map(lambda t: 3 if us_dst(t.tz_convert(None).to_pydatetime()) else 2)
    df["day"] = (df["time"] + pd.to_timedelta(off, unit="h")).dt.floor("D")
    g = df.groupby("day")
    d = pd.DataFrame({"time": g["time"].first(), "open": g["open"].first(), "high": g["high"].max(),
                      "low": g["low"].min(), "close": g["close"].last(), "spread": g["spread"].median(),
                      "n": g.size()})
    return d[d["n"] >= 5].drop(columns="n").reset_index(drop=True)


def costs(sym, cm, specs):
    if sym in cm:
        c = cm[sym]
        return c["spread_factor"], c["slip"], {"long": -c["swap_long"], "short": -c["swap_short"]}, False
    S.set_swap(sym, specs.get(sym))
    return 1.15, 0.5 * S._floor(sym, "1h"), None, True


def main():
    t0 = time.time()
    cm = json.load(open(W.COSTS))["symbols"]
    cm["JP225"] = cm.get("JPN225", cm.get("JP225")) if "JPN225" in cm else cm.get("JP225")
    cm = {k: v for k, v in cm.items() if v}
    specs = json.load(open(os.path.join(S.SCAN, "specs.json")))
    syms = dict(S.BASE)
    for k, v in specs.items():
        syms.setdefault(k, v["digits"])
    parts = os.path.join(L.REPORTS, "walkforward_all_parts")
    os.makedirs(parts, exist_ok=True)
    budget = float(sys.argv[1]) if len(sys.argv) > 1 else 1e9      # seconds; stop early and resume next run
    for sym, digits in syms.items():
        if not os.path.exists(S.path(sym, "4h")) or not os.path.exists(S.path(sym, "1h")):
            continue
        part = os.path.join(parts, f"{sym}.json")
        if os.path.exists(part):
            continue
        if time.time() - t0 > budget:
            print("budget used, run again to continue", flush=True)
            return
        rows = []
        sf, slip, swap, est = costs(sym, cm, specs)
        if swap:
            L.SWAP[sym] = swap
        h1floor = S._floor(sym, "1h")
        h4 = S.load(sym, "4h", h1floor)
        if sym == "XAUUSD":
            h4 = h4[h4["time"] >= T.H4_START].reset_index(drop=True)
        trend_at = ema_trend.trend_lookup(candles(h4), 14400)
        for interval in TFS:
            if interval == "1d":
                df = daily_from_h1(S.load(sym, "1h", h1floor))
            elif interval == "4h":
                df = h4
            elif os.path.exists(S.path(sym, interval)):
                df = S.load(sym, interval, max(h1floor, S._floor(sym, interval)))
            else:
                continue
            if len(df) < T.WARMUP + 300:
                continue
            B = L.Bars(sym, df, W.SECS[interval])
            B.crypto = "long_rate" in L.SWAP.get(sym, {})
            edges = np.linspace(B.t[T.WARMUP], B.t[-1], W.WINDOWS + 1)
            names = names_for(interval)
            ta = trend_at if interval not in ("1d", "4h") else (lambda t: None)
            sig = W.signals(digits, interval if interval != "1d" else "4h", df, ta, set(
                n.replace("_D1", "_H4") for n in names)) if interval == "1d" else W.signals(digits, interval, df, ta, set(names))
            if interval == "1d":
                sig = [(i, sd, d, n.replace("_H4", "_D1")) for i, sd, d, n in sig]
            half = (sym, interval) in W.SCALE_OUT
            base = W.evaluate(B, sig, half, sf, slip, edges)
            stress = W.evaluate(B, sig, half, 1.5 * sf, slip, edges)
            for name in names:
                b = [x for x in base if x[0] == name]
                if not b:
                    continue
                tot = W.summary(b)
                st = W.summary([x for x in stress if x[0] == name])
                per = [W.summary([x for x in b if x[1] == w]) for w in range(W.WINDOWS)]
                pos = sum(1 for p in per if p["n"] and p["avg"] > 0)
                ok = tot["n"] >= 100 and tot["lo"] > 0 and pos >= 3 and st["avg"] > 0
                rows.append(dict(sym=sym, tf=interval, name=name, n=tot["n"], win=tot["win"], avg=tot["avg"],
                                 lo=tot["lo"], hi=tot["hi"], total=tot["total"], pos=pos, st=st["avg"], ok=ok,
                                 est=est, per=[(round(p["avg"], 2), p["n"]) for p in per]))
            print(sym, interval, len(sig), round(time.time() - t0), flush=True)
        with open(part, "w", encoding="utf-8") as f:
            json.dump(rows, f, default=float)
    rows = []
    for fn in sorted(os.listdir(parts)):
        rows += json.load(open(os.path.join(parts, fn), encoding="utf-8"))
    write(rows, time.time() - t0)


def write(rows, secs):
    passed = [r for r in rows if r["ok"]]
    near = [r for r in rows if not r["ok"] and r["n"] >= 100 and r["pos"] >= 3 and r["avg"] > 0]
    big = [r for r in rows if r["n"] >= 100]
    out = ["# SignalForge walk-forward: every setup x symbol x timeframe (D1, H4, H1, M15, M5), full costs\n",
           f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC in {secs / 60:.1f} min by "
           "`python walkforward_all.py`. Read-only. Method at the top of the script.\n",
           f"{len(rows)} combinations tested, so about {round(0.025 * len(rows))} would show a CI above zero by luck.\n",
           f"**PASS: {len(passed)}**" + (": " + ", ".join(f"{r['name']} {r['sym']}" for r in passed) if passed else ""),
           f"With 100+ trades: {len(big)}, of which positive overall: {sum(r['avg'] > 0 for r in big)}",
           f"Positive in 3+ windows with 100+ trades but CI not above zero: {len(near)}\n",
           "| Symbol | Setup | Trades | Win % | Avg R | 95% CI | Total R | Windows + | 1.5x spread | Per window | Pass |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: (-r["ok"], -(r["lo"] if r["n"] >= 100 else -9))):
        if r["n"] < 30:
            continue
        per = " / ".join(f"{a:+.2f} ({n})" for a, n in r["per"])
        out.append(f"| {r['sym']}{'*' if r['est'] else ''} | {r['name']} | {r['n']} | {r['win']:.1f} | {r['avg']:+.3f} | "
                   f"{r['lo']:+.3f} to {r['hi']:+.3f} | {r['total']:+.1f} | {r['pos']}/4 | {r['st']:+.3f} | {per} | "
                   f"{'PASS' if r['ok'] else ''} |")
    out.append("\n\\* no measured cost model for this symbol: spread x 1.15, slippage = half the median spread.")
    with open(os.path.join(L.REPORTS, "walkforward_all.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    with open(os.path.join(L.REPORTS, "walkforward_all.json"), "w", encoding="utf-8") as f:
        json.dump([{k: v for k, v in r.items() if k != "per"} for r in rows], f, default=float)


if __name__ == "__main__":
    main()

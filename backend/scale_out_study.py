"""Scale-out study on every SignalForge setup, symbol and timeframe.

Compares the current exit (TP at 2R, stop stays put) with the scale-out exit (half at 1R, stop
to entry, rest to 2R) using the same simulator and costs as target_study.py: next-bar-open
entries, real MT5 spread (never below the last year's median), today's HFM swap, stop first,
100-bar expiry, older 70% / newest 30% split by time. M15 and H1 signals need the H4 trend to
agree, like the live engine (HTF_FILTER=true). Read-only research.

Decision rule per SYMBOL:interval (the granularity of SCALE_OUT), live setups pooled:
turn the scale-out on only if it beats the current exit on BOTH the older 70% and the newest
30%, and is positive on the newest 30%.

    python scale_out_study.py   ->  reports/scale_out_study.md
"""
import os
from datetime import datetime, timezone

import numpy as np
import pandas as pd

import strategy_lab as L
import target_study as T
from market_data.base import Candle
from strategies import ema_trend, smc

SYMBOLS = {"XAUUSD": 2, "EURUSD": 5, "USDJPY": 3}
INTERVALS = {"4h": 14400, "1h": 3600, "15min": 900}
LIVE = {"EMA_Pullback_H4", "EMA_Trend_H4", "SMC_Sweep_H4", "EMA_Trend_H1", "EMA_Pullback_M15", "SMC_Sweep_M15"}
EXITS = {"current": (2.0, False, False), "scale": (2.0, False, True)}


def candles(df):
    return [Candle(t.to_pydatetime(), o, h, l, c) for t, o, h, l, c in
            zip(df["time"], df["open"], df["high"], df["low"], df["close"])]


def load(sym, interval, floor):
    df = L.load(sym, interval, floor)
    if sym == "XAUUSD":                              # gold "H4" before this is really daily bars
        df = df[df["time"] >= T.H4_START].reset_index(drop=True)
    return df


def signals(sym, interval, df, trend_at):
    ema_trend.SL_ATR_MULT = 2.5
    cs = candles(df)
    ind = ema_trend.compute(cs)
    smc_sigs, _ = smc.scan(cs, ind, SYMBOLS[sym], start=T.WARMUP)
    step = pd.Timedelta(seconds=INTERVALS[interval]).to_pytimedelta()
    out = []
    for i in range(T.WARMUP, len(cs) - 1):
        found = []
        ev = ema_trend.evaluate_at(cs, SYMBOLS[sym], i, ind)
        if ev.side:
            found.append((ev, ema_trend.strategy_name(ev.setup, interval)))
        if i in smc_sigs:
            found.append((smc_sigs[i], smc.strategy_name(interval)))
        for e, name in found:
            if interval != "4h" and trend_at(cs[i].time + step) != ("up" if e.side == "BUY" else "down"):
                continue
            out.append((i, 1 if e.side == "BUY" else -1, abs(e.entry - e.sl), name))
    return out


def run(B, sig, cut, tp, be, half, spm=1.0):
    per = {}
    for i, side, dist, name in sig:
        out = T.manage(B, i, side, dist, tp, be, half, spm)
        if out is None:
            continue
        r, t_out = out
        t_in = int(B.t[i + 1])
        r -= L.swap_cost(B, side, t_in, int(t_out), B.o[i + 1]) / dist
        keys = [name] + (["LIVE"] if name in LIVE else [])
        for k in keys:
            d = per.setdefault(k, {"tune": [], "test": []})
            if t_out < cut:
                d["tune"].append(r)
            elif t_in >= cut:
                d["test"].append(r)
    return {k: {p: T.stats(v) for p, v in d.items()} for k, d in per.items()}


def main():
    rows, decisions = [], []
    for sym in SYMBOLS:
        floor = L.floor_spread(sym)
        h4 = load(sym, "4h", floor)
        trend_at = ema_trend.trend_lookup(candles(h4), INTERVALS["4h"])
        for interval, secs in INTERVALS.items():
            df = h4 if interval == "4h" else load(sym, interval, floor)
            B = L.Bars(sym, df, secs)
            sig = signals(sym, interval, df, trend_at)
            cut = int(B.t[T.WARMUP] + 0.7 * (B.t[-1] - B.t[T.WARMUP]))
            res = {k: run(B, sig, cut, *v) for k, v in EXITS.items()}
            stress = run(B, sig, cut, *EXITS["scale"], spm=1.5)
            period = (str(pd.to_datetime(int(B.t[T.WARMUP]), unit="s").date()),
                      str(pd.to_datetime(cut, unit="s").date()), str(pd.to_datetime(int(B.t[-1]), unit="s").date()))
            for name in sorted(res["current"], key=lambda n: (n != "LIVE", n)):
                c, s = res["current"][name], res["scale"][name]
                rows.append(dict(sym=sym, tf=interval, setup=name, period=period, cur=c, sc=s,
                                 sc_stress=stress.get(name, {}).get("test", T.stats([]))))
            if "LIVE" in res["current"]:
                c, s = res["current"]["LIVE"], res["scale"]["LIVE"]
                on = (s["tune"]["avg"] > c["tune"]["avg"] and s["test"]["avg"] > c["test"]["avg"]
                      and s["test"]["avg"] > 0)
                decisions.append(dict(sym=sym, tf=interval, on=on, cur=c, sc=s, period=period))
            print(sym, interval, len(sig), "signals")
    write(rows, decisions)
    for d in decisions:
        print(d["sym"], d["tf"], "ON" if d["on"] else "off",
              d["cur"]["test"]["avg"], "->", d["sc"]["test"]["avg"])


def write(rows, decisions):
    out = ["# Scale-out exit on every SignalForge setup (held-out, real spread and swap)\n",
           f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by `python scale_out_study.py`. Read-only.\n",
           "**Current** = TP at 2R, stop stays put. **Scale-out** = close half at 1R, stop on the rest to entry, "
           "rest to 2R. Same costs as `target_study.py`; M15/H1 signals need the H4 trend to agree. Win = R > +0.05.\n",
           "Rule: scale-out is switched on for a SYMBOL:interval only if, with its live setups pooled, it beats the "
           "current exit on both the older 70% and the newest 30%, and is positive on the newest 30%.\n",
           "## Decision per symbol and timeframe (live setups pooled)\n",
           "| Symbol | TF | Newest 30% from | Trades | Current win % / avg R / t | Scale-out win % / avg R / t | "
           "Older 70%: current / scale-out avg R | Scale-out on? |",
           "|---|---|---|---|---|---|---|---|"]
    for d in decisions:
        c, s = d["cur"], d["sc"]
        out.append(f"| {d['sym']} | {d['tf']} | {d['period'][1]} | {c['test']['n']} | {c['test']['win']} / "
                   f"{c['test']['avg']:+.3f} / {c['test']['t']} | {s['test']['win']} / {s['test']['avg']:+.3f} / "
                   f"{s['test']['t']} | {c['tune']['avg']:+.3f} / {s['tune']['avg']:+.3f} | "
                   f"{'**YES**' if d['on'] else 'no'} |")
    out += ["\n## Every setup\n",
            "| Symbol | TF | Setup | Live? | Older 70%: n / current avg / scale-out avg | Newest 30%: n | Current win % "
            "/ avg R | Scale-out win % / avg R | Scale-out at 1.5x spread |",
            "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r["setup"] == "LIVE":
            continue
        c, s = r["cur"], r["sc"]
        out.append(f"| {r['sym']} | {r['tf']} | {r['setup']} | {'yes' if r['setup'] in LIVE else 'no'} | "
                   f"{c['tune']['n']} / {c['tune']['avg']:+.3f} / {s['tune']['avg']:+.3f} | {c['test']['n']} | "
                   f"{c['test']['win']} / {c['test']['avg']:+.3f} | {s['test']['win']} / {s['test']['avg']:+.3f} | "
                   f"{r['sc_stress']['avg']:+.3f} |")
    with open(os.path.join(L.REPORTS, "scale_out_study.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()

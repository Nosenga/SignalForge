"""Strategy study: the new setups in strategies/extra.py on XAUUSD and USDJPY, H4/H1/M15/M5.

Read-only research. No orders, no signals posted, no Twelve Data credits. Data: research_data/mt5
from the HFM MT5 terminal (fetch_mt5_history.py; M5 needs `fetch_mt5_history.py 5min XAUUSD USDJPY`).

Same simulator and costs as symbol_scan.py / m5_study.py: entry at the next bar's open (BUY at the
ask), spread never below the last year's median (the larger of the H1 and own-timeframe medians),
today's HFM swap, stop first when a bar touches both levels, 100-bar expiry, TP 2R. Below H4 a
signal needs the H4 trend to agree, like the live engine. Older 70% / newest 30% by time.

Rules were fixed in strategies/extra.py before this was run; nothing is tuned here.

A setup PASSES (and may go live) only if, on the newest 30%: 100+ trades, t >= the Bonferroni bar
for every setup x symbol x timeframe tested, still positive at 1.5x spread, AND it was positive on
the older 70%. "Promising" = t >= 2 with the other conditions (not enough to go live).

    python strategy_study.py   ->  reports/strategy_study.md
"""
import os
import random
import time
from datetime import datetime, timezone
from statistics import NormalDist

import pandas as pd

import strategy_lab as L
import symbol_scan as S
import target_study as T
from scale_out_study import candles, run
from strategies import ema_trend, extra

SYMBOLS = {"XAUUSD": 2, "USDJPY": 3}
TFS = {"4h": 14400, "1h": 3600, "15min": 900, "5min": 300}


def signals(digits, interval, df, trend_at):
    ema_trend.SL_ATR_MULT = 2.5                         # live config values
    ema_trend.RR = 2.0
    cs = candles(df)
    ind = extra.compute(cs, ema_trend.compute(cs))
    step = pd.Timedelta(seconds=TFS[interval]).to_pytimedelta()
    out = []
    for i, ev, name in extra.scan(cs, ind, digits, interval, start=T.WARMUP):
        if i >= len(cs) - 1:
            continue
        if interval != "4h" and trend_at(cs[i].time + step) != ("up" if ev.side == "BUY" else "down"):
            continue
        out.append((i, 1 if ev.side == "BUY" else -1, abs(ev.entry - ev.sl), name))
    return out


def main():
    t0 = time.time()
    rows = []
    for sym, digits in SYMBOLS.items():
        h4 = S.load(sym, "4h", 0)
        if sym == "XAUUSD":                             # gold "H4" before this is really daily bars
            h4 = h4[h4["time"] >= T.H4_START].reset_index(drop=True)
        trend_at = ema_trend.trend_lookup(candles(h4), 14400)
        for interval, secs in TFS.items():
            if not os.path.exists(S.path(sym, interval)):
                print(sym, interval, "no data, skipped")
                continue
            floor = max(S._floor(sym, "1h"), S._floor(sym, interval))
            df = S.load(sym, interval, floor)
            if interval == "4h" and sym == "XAUUSD":
                df = df[df["time"] >= T.H4_START].reset_index(drop=True)
            B = L.Bars(sym, df, secs)
            sig = signals(digits, interval, df, trend_at)
            cut = int(B.t[T.WARMUP] + 0.7 * (B.t[-1] - B.t[T.WARMUP]))
            res = run(B, sig, cut, 2.0, False, False)
            stress = run(B, sig, cut, 2.0, False, False, spm=1.5)
            period = tuple(str(pd.to_datetime(int(x), unit="s").date()) for x in (B.t[T.WARMUP], cut, B.t[-1]))
            for name in extra.names_for(interval):
                risks = sorted(d for _, _, d, n in sig if n == name)
                med = risks[len(risks) // 2] if risks else 0
                empty = {"tune": T.stats([]), "test": T.stats([])}
                rows.append(dict(sym=sym, tf=interval, name=name, r=res.get(name, empty),
                                 st=stress.get(name, empty), period=period,
                                 spread_share=floor / med if med else None,
                                 check=lambda name=name, B=B, sig=sig, cut=cut, df=df, secs=secs, trend_at=trend_at:
                                 sanity(B, [s for s in sig if s[3] == name], cut, df, secs, trend_at)))
            print(sym, interval, {n: (v["test"]["n"], v["test"]["avg"], v["test"]["t"]) for n, v in res.items()})
    write(rows, time.time() - t0)
    return rows


def sanity(B, sig, cut, df, secs, trend_at, draws=20):
    """For a passing setup: BUY vs SELL results, and the same number of random entries taken in the
    H4 trend direction with the same 2.5 x ATR stop. If random trend entries do as well, the setup
    adds nothing beyond "trade with the trend"."""
    def split(s):
        by = {}
        for side_name, keep in (("BUY", 1), ("SELL", -1)):
            r = run(B, [(i, sd, d, "x") for i, sd, d, _ in s if sd == keep], cut, 2.0, False, False).get("x")
            by[side_name] = r or {"tune": T.stats([]), "test": T.stats([])}
        return by
    cs = candles(df)
    ind = ema_trend.compute(cs)
    step = pd.Timedelta(seconds=secs).to_pytimedelta()
    pool = []
    for i in range(T.WARMUP, len(cs) - 1):
        tr = trend_at(cs[i].time + step)
        if tr in ("up", "down"):
            pool.append((i, 1 if tr == "up" else -1, 2.5 * ind["atr"][i], "x"))
    rng = random.Random(1)
    rand = {"tune": [], "test": []}
    for _ in range(draws):
        r = run(B, sorted(rng.sample(pool, min(len(sig), len(pool)))), cut, 2.0, False, False)["x"]
        for p in rand:
            rand[p].append(r[p]["avg"])
    return dict(sides=split(sig), rand={p: (sum(v) / len(v), max(v)) for p, v in rand.items()}, draws=draws)


def verdicts(rows):
    bar = round(NormalDist().inv_cdf(1 - 0.05 / max(1, len(rows))), 2)
    for r in rows:
        tu, te, st = r["r"]["tune"], r["r"]["test"], r["st"]["test"]
        ok = te["n"] >= 100 and st["avg"] > 0 and tu["avg"] > 0 and te["avg"] > 0
        r["verdict"] = "PASS" if ok and te["t"] >= bar else "promising" if ok and te["t"] >= 2 else "no"
    return bar


def write(rows, secs):
    bar = verdicts(rows)
    passed = [r for r in rows if r["verdict"] == "PASS"]
    out = ["# Strategy study: new SignalForge setups (held-out, real spread and swap)\n",
           f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC in {secs / 60:.1f} min by "
           "`python strategy_study.py`. Read-only.\n",
           "Setups (rules in `strategies/extra.py`, fixed before this run): Donchian_Break, SR_Retest, Session_Break "
           "(below H4 only), RSI2_Dip, BB_Squeeze. HFM MT5 history. Entry next bar open, TP 2R, 100-bar expiry, spread "
           "never below the last year's median, today's swap. Below H4 the H4 trend must agree (live rule).\n",
           f"{len(rows)} setup x symbol x timeframe combinations tested, so a pass needs **t >= {bar}** on the newest "
           "30% (Bonferroni, one-sided 5%), plus 100+ trades, positive at 1.5x spread and positive on the older 70%. "
           "Promising = t >= 2 with the rest; not enough to go live.\n",
           f"**Passed: {len(passed)}**" + (": " + ", ".join(f"{r['name']} on {r['sym']}" for r in passed)
                                            if passed else "") + "\n",
           "| Symbol | Setup | Newest 30% from | Spread vs typical stop | Older 70%: trades / avg R | Newest 30%: trades "
           "| Win % | Avg R | t | Total R | Max DD R | Avg R at 1.5x spread | Verdict |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: (r["sym"], list(TFS).index(r["tf"]), -r["r"]["test"]["t"])):
        tu, te, st = r["r"]["tune"], r["r"]["test"], r["st"]["test"]
        share = f"{100 * r['spread_share']:.0f}%" if r["spread_share"] else "–"
        out.append(f"| {r['sym']} | {r['name']} | {r['period'][1]} | {share} | {tu['n']} / {tu['avg']:+.3f} | "
                   f"{te['n']} | {te['win']} | {te['avg']:+.3f} | {te['t']} | {te['total']} | {te['dd']} | "
                   f"{st['avg']:+.3f} | {r['verdict']} |")
    out.append("\n\"Spread vs typical stop\" = the spread floor as a share of the median stop distance: every trade "
               "starts that much of 1R behind. Win = R > +0.05.")
    for r in passed:
        c = r["check"]()
        tu, te = r["r"]["tune"]["avg"], r["r"]["test"]["avg"]
        out += [f"\n## Sanity checks: {r['name']} on {r['sym']}\n",
                "| | Older 70%: trades / avg R | Newest 30%: trades / avg R |", "|---|---|---|"]
        for side, v in c["sides"].items():
            out.append(f"| {side} only | {v['tune']['n']} / {v['tune']['avg']:+.3f} | {v['test']['n']} / "
                       f"{v['test']['avg']:+.3f} |")
        out.append(f"| The setup | {r['r']['tune']['n']} / {tu:+.3f} | {r['r']['test']['n']} / {te:+.3f} |")
        out.append(f"| Random entries with the H4 trend, same stop ({c['draws']} draws): mean / best | "
                   f"{c['rand']['tune'][0]:+.3f} / {c['rand']['tune'][1]:+.3f} | "
                   f"{c['rand']['test'][0]:+.3f} / {c['rand']['test'][1]:+.3f} |")
    with open(os.path.join(L.REPORTS, "strategy_study.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print("\n".join(out[:6]))


if __name__ == "__main__":
    main()

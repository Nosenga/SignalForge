"""M5 study: would SignalForge's setups make money on 5-minute candles? Held-out, real spread and swap.

Read-only research. Data: research_data/mt5/{XAUUSD,USDJPY}_{5min,15min,1h,4h}.csv from the HFM MT5
terminal (fetch_mt5_history.py 5min XAUUSD USDJPY). M5 history is capped by MT5 at about 99,000 bars,
roughly 16 months.

Same simulator and costs as symbol_scan.py / scale_out_study.py: next-bar-open entries, spread never
below the last year's median (the larger of the H1 and M5 medians), today's HFM swap, stop first,
100-bar expiry, TP 2R, stop 2.5 x ATR14. Older 70% / newest 30% by time.

Variants per symbol:
  - each M5 setup alone with the live rule (H4 trend must agree)
  - "Top-down": all M5 setups, but only when H4, H1 AND M15 trends all agree

A variant passes only if, on the newest 30%: 100+ trades, t >= the Bonferroni bar for all variants
tested, still positive at 1.5x spread, AND it was positive on the older 70%.

    python m5_study.py   ->  reports/m5_study.md
"""
import os
from datetime import datetime, timezone
from statistics import NormalDist

import pandas as pd

import strategy_lab as L
import symbol_scan as S
import target_study as T
from scale_out_study import candles, run
from strategies import ema_trend, smc

SYMBOLS = {"XAUUSD": 2, "USDJPY": 3}
SETUPS = ["EMA_Pullback_M5", "EMA_Trend_M5", "SMC_Sweep_M5"]
TOPDOWN = "Top-down (H4+H1+M15 agree)"
STEP = pd.Timedelta(minutes=5).to_pytimedelta()


def signals(sym, digits, df, trends):
    ema_trend.SL_ATR_MULT = 2.5
    cs = candles(df)
    ind = ema_trend.compute(cs)
    smc_sigs, _ = smc.scan(cs, ind, digits, start=T.WARMUP)
    out = []
    for i in range(T.WARMUP, len(cs) - 1):
        found = []
        ev = ema_trend.evaluate_at(cs, digits, i, ind)
        if ev.side:
            found.append((ev, ema_trend.strategy_name(ev.setup, "5min")))
        if i in smc_sigs:
            found.append((smc_sigs[i], smc.strategy_name("5min")))
        t = cs[i].time + STEP
        for e, name in found:
            want = "up" if e.side == "BUY" else "down"
            if trends["4h"](t) != want:                         # live rule for every timeframe below H4
                continue
            side, dist = (1 if e.side == "BUY" else -1), abs(e.entry - e.sl)
            out.append((i, side, dist, name))
            if trends["1h"](t) == want and trends["15min"](t) == want:
                out.append((i, side, dist, TOPDOWN))
    return out


def main():
    rows = []
    for sym, digits in SYMBOLS.items():
        floor = max(S._floor(sym, "1h"), S._floor(sym, "5min"))
        trends = {}
        for iv, secs in (("4h", 14400), ("1h", 3600), ("15min", 900)):
            trends[iv] = ema_trend.trend_lookup(candles(S.load(sym, iv, floor)), secs)
        df = S.load(sym, "5min", floor)
        B = L.Bars(sym, df, 300)
        sig = signals(sym, digits, df, trends)
        cut = int(B.t[T.WARMUP] + 0.7 * (B.t[-1] - B.t[T.WARMUP]))
        res = run(B, sig, cut, 2.0, False, False)
        stress = run(B, sig, cut, 2.0, False, False, spm=1.5)
        period = (str(pd.to_datetime(int(B.t[T.WARMUP]), unit="s").date()), str(pd.to_datetime(cut, unit="s").date()),
                  str(pd.to_datetime(int(B.t[-1]), unit="s").date()))
        risk = sorted(d for _, _, d, _ in sig)
        med_risk = risk[len(risk) // 2] if risk else 0
        for name in SETUPS + [TOPDOWN]:
            if name in res:
                rows.append(dict(sym=sym, name=name, r=res[name], st=stress[name], period=period, floor=floor,
                                 spread_share=floor / med_risk if med_risk else None))
        print(sym, {n: (v["test"]["n"], v["test"]["avg"], v["test"]["t"]) for n, v in res.items()})
    write(rows)
    return rows


def write(rows):
    bar = round(NormalDist().inv_cdf(1 - 0.05 / max(1, len(rows))), 2)
    p = rows[0]["period"] if rows else ("", "", "")
    out = ["# M5 study: SignalForge setups on 5-minute candles (held-out, real spread and swap)\n",
           f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by `python m5_study.py`. Read-only.\n",
           f"HFM MT5 M5 history, about {p[0]} to {p[2]}; older 70% before about {p[1]}, newest 30% after. "
           "Entry next bar open, stop 2.5 x ATR14, TP 2R, spread never below the last year's median, today's swap.\n",
           f"{len(rows)} variants tested, so a pass needs **t >= {bar}** on the newest 30% (Bonferroni, one-sided 5%), "
           "100+ trades, positive at 1.5x spread and positive on the older 70%.\n",
           "| Symbol | Variant | Spread vs typical stop | Older 70%: trades / avg R | Newest 30%: trades | Win % | Avg R | t | "
           "Total R | Max DD R | Avg R at 1.5x spread | Verdict |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        tu, te, st = r["r"]["tune"], r["r"]["test"], r["st"]["test"]
        ok = te["n"] >= 100 and st["avg"] > 0 and tu["avg"] > 0
        r["verdict"] = "PASS" if ok and te["t"] >= bar else "promising" if ok and te["t"] >= 2 else "no"
        share = f"{100 * r['spread_share']:.0f}%" if r["spread_share"] else "–"
        out.append(f"| {r['sym']} | {r['name']} | {share} | {tu['n']} / {tu['avg']:+.3f} | {te['n']} | {te['win']} | "
                   f"{te['avg']:+.3f} | {te['t']} | {te['total']} | {te['dd']} | {st['avg']:+.3f} | {r['verdict']} |")
    out.append("\n\"Spread vs typical stop\" = the spread floor as a share of the median stop distance: every trade "
               "starts that much of 1R behind.")
    with open(os.path.join(L.REPORTS, "m5_study.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()

"""Walk-forward audit (Dec 18) of SignalForge's LIVE setups, with the full cost model from ScalpForge.

Read-only research. The live rules have no parameters to pick, so every window is traded with the same fixed
rules: history (after indicator warm-up) is cut into 4 equal time windows and judged window by window.

Costs, from ScalpForge/reports/cost_model.json (measured on the HFM demo 2026-12-18):
- spread = MT5 candle spread (never below the last year's median) x measured spread_factor (candles store the
  lowest spread of the candle); BUY fills at the ask, SELL exits at the ask
- slippage on every market fill: entry, stop-out, time exit (gold $0.27, USDJPY 0.0015). TP = limit, no slip
- swap at each rollover held (gold longs -$0.73/oz a night, USDJPY shorts -0.0232), triple on Wednesday
- candle times are UTC with US summer time handled (HFM = New York +7h)
Exits as live: stop 2.5 x ATR14 (SMC: its structure stop), TP 2R, 100-candle expiry, stop first when a candle
touches both. Gold H4 uses the live scale-out (half at 1R, stop to entry, rest to 2R).

PASS = 100+ trades, 95% confidence interval of avg R above zero, positive in 3 of 4 windows, and still positive
at 1.5x spread.   python walkforward_live.py  ->  reports/walkforward_live.md
"""
import json
import os
from datetime import datetime, timezone

import numpy as np
import pandas as pd

import strategy_lab as L
import symbol_scan as S
import target_study as T
from scale_out_study import candles
from strategies import ema_trend, extra, smc

COSTS = os.path.join(L.HERE, "..", "..", "ScalpForge", "reports", "cost_model.json")
LIVE = {  # symbol -> interval -> live setup names (config ACTIVE_STRATEGIES)
    "XAUUSD": {"4h": ["EMA_Pullback_H4", "EMA_Trend_H4", "SMC_Sweep_H4"], "1h": ["EMA_Trend_H1"],
               "15min": ["Donchian_Break_M15"]},
    "USDJPY": {"4h": ["EMA_Pullback_H4", "EMA_Trend_H4", "SMC_Sweep_H4"], "1h": ["EMA_Trend_H1"]},
}
SECS = {"4h": 14400, "1h": 3600, "15min": 900}
SCALE_OUT = {("XAUUSD", "4h")}
WINDOWS = 4


def manage(B, i, side, dist, half, spm, slip):
    """target_study.manage plus slippage on market fills. Returns (R, exit epoch) or None."""
    s = i + 1
    if s >= B.n:
        return None
    sp = B.sp * spm
    e = B.o[s]
    fill = (e + sp[s] if side > 0 else e) + side * slip
    sl, risk = e - side * dist, dist
    one_r, tp = e + side * risk, e + side * 2.0 * risk
    open_frac, banked, armed = 1.0, 0.0, False
    for j in range(s, min(s + T.EXPIRY, B.n)):
        xo, xh, xl = (B.o[j], B.h[j], B.l[j]) if side > 0 else (B.o[j] + sp[j], B.h[j] + sp[j], B.l[j] + sp[j])
        adverse, favour = (xl, xh) if side > 0 else (xh, xl)
        gap = j > s and (xo - sl) * side <= 0
        if gap or (adverse - sl) * side <= 0:
            px = (xo if gap else sl) - side * slip
            return banked + open_frac * side * (px - fill) / risk, B.t[j]
        if (favour - tp) * side >= 0:
            px = xo if j > s and (xo - tp) * side >= 0 else tp
            return banked + open_frac * side * (px - fill) / risk, B.t[j]
        if not armed and (favour - one_r) * side >= 0:
            armed = True
            if half:
                banked += 0.5 * side * (one_r - fill) / risk
                open_frac, sl = 0.5, fill
    j = s + T.EXPIRY - 1
    if j >= B.n:
        return None
    px = (B.c[j] if side > 0 else B.c[j] + sp[j]) - side * slip
    return banked + open_frac * side * (px - fill) / risk, B.t[j]


def signals(digits, interval, df, trend_at, names):
    ema_trend.SL_ATR_MULT, ema_trend.RR = 2.5, 2.0
    cs = candles(df)
    ind = ema_trend.compute(cs)
    step = pd.Timedelta(seconds=SECS[interval]).to_pytimedelta()
    found = []
    smc_sigs, _ = smc.scan(cs, ind, digits, start=T.WARMUP)
    xind = extra.compute(cs, ind)
    xs = {}
    for i, ev, n in extra.scan(cs, xind, digits, interval, start=T.WARMUP):
        xs.setdefault(i, []).append((ev, n))
    for i in range(T.WARMUP, len(cs) - 1):
        cand = []
        ev = ema_trend.evaluate_at(cs, digits, i, ind)
        if ev.side:
            cand.append((ev, ema_trend.strategy_name(ev.setup, interval)))
        if i in smc_sigs:
            cand.append((smc_sigs[i], smc.strategy_name(interval)))
        cand += xs.get(i, [])
        for e, n in cand:
            if n not in names:
                continue
            if interval != "4h" and trend_at(cs[i].time + step) != ("up" if e.side == "BUY" else "down"):
                continue
            found.append((i, 1 if e.side == "BUY" else -1, abs(e.entry - e.sl), n))
    return found


def evaluate(B, sig, half, spm, slip, edges):
    out = []
    for i, side, dist, name in sig:
        m = manage(B, i, side, dist, half, spm, slip)
        if m is None:
            continue
        r, t_out = m
        t_in = int(B.t[i + 1])
        r -= L.swap_cost(B, side, t_in, int(t_out), B.o[i + 1]) / dist
        w = int(np.searchsorted(edges, t_in, side="right") - 1)
        out.append((name, min(max(w, 0), WINDOWS - 1), r, side))
    return out


def summary(rows):
    r = np.array([x[2] for x in rows], float)
    n = len(r)
    if n < 2:
        return dict(n=n, avg=float(r.mean()) if n else 0.0, lo=0.0, hi=0.0, win=0.0, total=float(r.sum()))
    se = r.std(ddof=1) / np.sqrt(n)
    return dict(n=n, avg=r.mean(), lo=r.mean() - 1.96 * se, hi=r.mean() + 1.96 * se,
                win=(r > 0.05).mean() * 100, total=r.sum())


def main():
    cm = json.load(open(COSTS))["symbols"]
    rows = []
    for sym, tfs in LIVE.items():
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
            B = L.Bars(sym, df, SECS[interval])
            edges = np.linspace(B.t[T.WARMUP], B.t[-1], WINDOWS + 1)
            sig = signals(S.BASE[sym], interval, df, trend_at, set(names))
            half = (sym, interval) in SCALE_OUT
            base = evaluate(B, sig, half, c["spread_factor"], c["slip"], edges)
            stress = evaluate(B, sig, half, 1.5 * c["spread_factor"], c["slip"], edges)
            free = evaluate(B, sig, half, 0.0, 0.0, edges)
            dates = [str(pd.to_datetime(int(x), unit="s").date()) for x in edges]
            groups = [(n, [n]) for n in names] + ([(f"All {interval.upper()} live", names)] if len(names) > 1 else [])
            for label, keep in groups:
                b = [x for x in base if x[0] in keep]
                st, fr = summary([x for x in stress if x[0] in keep]), summary([x for x in free if x[0] in keep])
                tot = summary(b)
                per = [summary([x for x in b if x[1] == w]) for w in range(WINDOWS)]
                pos = sum(1 for p in per if p["n"] and p["avg"] > 0)
                ok = tot["n"] >= 100 and tot["lo"] > 0 and pos >= 3 and st["avg"] > 0
                rows.append(dict(sym=sym, tf=interval, label=label + (" (scale-out)" if half else ""), tot=tot, st=st,
                                 fr=fr, per=per, pos=pos, ok=ok, dates=dates,
                                 buy=summary([x for x in b if x[3] > 0]), sell=summary([x for x in b if x[3] < 0])))
                print(sym, interval, label, tot["n"], round(tot["avg"], 3), pos, ok, flush=True)
    write(rows)


def write(rows):
    out = ["# SignalForge walk-forward audit of the live setups (full costs)\n",
           f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by `python walkforward_live.py`. Read-only; "
           "nothing was switched on or off.\n",
           "Method and costs: see the top of `walkforward_live.py` (ScalpForge cost_model.json: real spread uplift, "
           "slippage on market fills, HFM swap, US summer time). The live rules have no settings to tune, so all 4 "
           "time windows are traded with the same fixed rules. Note: the setups were chosen after earlier tests on "
           "parts of this same history, so this is a robustness check, not a clean out-of-sample test.\n",
           "**PASS** = 100+ trades, 95% CI above zero, positive in 3 of 4 windows, positive at 1.5x spread.\n",
           f"**Passed: {sum(r['ok'] for r in rows)} of {len(rows)}**\n",
           "| Symbol | Setup | Trades | Win % | Avg R | 95% CI | Total R | Windows + | Per window: avg R (trades) | "
           "1.5x spread | No costs | Buys / Sells avg R | Pass |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        t = r["tot"]
        per = " / ".join(f"{p['avg']:+.2f} ({p['n']})" for p in r["per"])
        out.append(f"| {r['sym']} | {r['label']} | {t['n']} | {t['win']:.1f} | {t['avg']:+.3f} | {t['lo']:+.3f} to "
                   f"{t['hi']:+.3f} | {t['total']:+.1f} | {r['pos']}/4 | {per} | {r['st']['avg']:+.3f} | "
                   f"{r['fr']['avg']:+.3f} | {r['buy']['avg']:+.2f} ({r['buy']['n']}) / {r['sell']['avg']:+.2f} "
                   f"({r['sell']['n']}) | {'PASS' if r['ok'] else ''} |")
    out.append("\nWindows (start dates) per timeframe:\n")
    seen = set()
    for r in rows:
        k = (r["sym"], r["tf"])
        if k not in seen:
            seen.add(k)
            out.append(f"- {r['sym']} {r['tf'].upper()}: " + " | ".join(r["dates"]))
    with open(os.path.join(L.REPORTS, "walkforward_live.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()

"""Engine study (Dec 25): do engine-level changes make SignalForge's shortlisted setups better?

Read-only research on saved MT5 history (research_data/mt5_scan). No server, no MT5.
Signals come from the live code (walkforward_live.signals); costs are the walk-forward cost model
(real spread uplift, slippage on market fills, swap, US summer time).

Pre-registered variants (fixed before looking at results; 14 per setup, 8 setups = 112 tests):
  base   live rules: market entry next open, stop 2.5xATR, TP 2R, 100-candle expiry
  entry  limit_25   limit order 0.25 stop-distances better than the next open, same stop price, TP 2R from the fill,
                    cancelled after 5 candles
  stops  sl_1.5 / sl_3.5   stop 1.5x / 3.5x ATR (TP stays 2R)
         tp_1.5 / tp_3     TP 1.5R / 3R
         time_20           close after 20 candles instead of 100
         trail_1r          after +1R, trail the stop one stop-distance behind the best price
  market adx25             only when ADX14 >= 25 on the signal candle
         vol_up            only when ATR14 >= its 200-candle median
         d1_trend          only with the daily trend (daily close vs daily EMA50, last finished day)
  agree  agree_2           only if another of the 9 setups fired the same way on this symbol/timeframe in the last 3 candles
  time   session           only 07:00-20:00 UTC (intraday only)
         no_friday         no new signals Friday after 12:00 UTC (avoid weekend gaps / swap)

Judging: history after warm-up split by time into the older 70% (tuning) and newest 30% (held-out).
A variant only counts as an engine improvement if it beats base in BOTH halves on most setups, and the
held-out result is checked against a Bonferroni bar for 112 tests (|t| >= 3.3).

python engine_study.py [budget_seconds]  -> reports/engine_study.md (resumable: cache in reports/engine_study_parts)
"""
import json
import os
import pickle
import sys
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd

import strategy_lab as L
import symbol_scan as S
import target_study as T
import walkforward_live as W
import walkforward_all as WA
from scale_out_study import candles
from strategies import ema_trend

COMBOS = [("XAUUSD", "15min", "Donchian_Break_M15"), ("XAUUSD", "4h", "EMA_Pullback_H4"), ("XAUUSD", "1h", "EMA_Trend_H1"),
          ("XAUUSD", "1d", "Donchian_Break_D1"), ("GBPUSD", "1h", "EMA_Trend_H1"), ("HK50", "1h", "SR_Retest_H1"),
          ("USA100", "4h", "EMA_Trend_H4"), ("XAGUSD", "15min", "EMA_Trend_M15")]
VARIANTS = ["base", "limit_25", "sl_1.5", "sl_3.5", "tp_1.5", "tp_3", "time_20", "trail_1r",
            "adx25", "vol_up", "d1_trend", "agree_2", "session", "no_friday"]
SPLIT = 0.70
PARTS = os.path.join(L.REPORTS, "engine_study_parts")


# ------------------------------------------------------------------ indicators (numpy)
def wilder(x, n):
    out = np.full(len(x), np.nan)
    if len(x) <= n:
        return out
    out[n] = np.nanmean(x[1:n + 1])
    for i in range(n + 1, len(x)):
        out[i] = (out[i - 1] * (n - 1) + x[i]) / n
    return out


def atr_adx(h, l, c, n=14):
    pc = np.r_[c[0], c[:-1]]
    tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))
    up, dn = h - np.r_[h[0], h[:-1]], np.r_[l[0], l[:-1]] - l
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    ndm = np.where((dn > up) & (dn > 0), dn, 0.0)
    atr = wilder(tr, n)
    pdi, ndi = 100 * wilder(pdm, n) / atr, 100 * wilder(ndm, n) / atr
    dx = 100 * abs(pdi - ndi) / np.maximum(pdi + ndi, 1e-12)
    adx = wilder(np.nan_to_num(dx), n)
    return atr, adx


def d1_trend_lookup(h1):
    d = WA.daily_from_h1(h1)
    ema = d["close"].ewm(span=50, adjust=False).mean().to_numpy()
    close = d["close"].to_numpy()
    t = d["time"].to_numpy("datetime64[s]").astype("int64")
    sgn = np.where(close > ema, 1, -1)

    def at(ts):                                       # last daily candle that finished before ts (opened >= 1 day earlier)
        k = np.searchsorted(t, ts - 86400, side="right") - 1
        return int(sgn[k]) if k >= 50 else 0
    return at


# ------------------------------------------------------------------ trade simulation
def manage(B, i, side, dist, spm, slip, tp_r=2.0, expiry=T.EXPIRY, limit_off=0.0, trail=False):
    """Returns (R, entry epoch, exit epoch) or None (no fill / not enough data)."""
    s = i + 1
    if s >= B.n:
        return None
    sp = B.sp * spm
    sl = None
    if limit_off > 0:                                 # limit order: better price, same stop price
        want = B.o[s] - side * limit_off * dist
        sl = B.o[s] - side * dist
        fill_j = None
        for j in range(s, min(s + 5, B.n)):
            px_lo = B.l[j] if side > 0 else B.h[j] + sp[j]
            if (px_lo - want) * side <= 0:
                fill_j = j
                break
        if fill_j is None:
            return None
        s = fill_j
        fill = min(want, B.o[s]) if side > 0 else max(want, B.o[s] + sp[s])   # gap through the limit fills at open
        risk = abs(fill - sl)
        if risk <= 0:
            return None
    else:
        e = B.o[s]
        fill = (e + sp[s] if side > 0 else e) + side * slip
        sl, risk = e - side * dist, dist
    tp = fill + side * tp_r * risk
    best = fill
    for j in range(s, min(s + expiry, B.n)):
        xo, xh, xl = (B.o[j], B.h[j], B.l[j]) if side > 0 else (B.o[j] + sp[j], B.h[j] + sp[j], B.l[j] + sp[j])
        adverse, favour = (xl, xh) if side > 0 else (xh, xl)
        gap = j > s and (xo - sl) * side <= 0
        if gap or (adverse - sl) * side <= 0:
            px = (xo if gap else sl) - side * slip
            return side * (px - fill) / risk, int(B.t[s]), int(B.t[j])
        if (favour - tp) * side >= 0:
            px = xo if j > s and (xo - tp) * side >= 0 else tp
            return side * (px - fill) / risk, int(B.t[s]), int(B.t[j])
        if trail:                                     # update after the candle: no look-ahead inside it
            best = max(best, favour) if side > 0 else min(best, favour)
            if (best - fill) * side >= risk:
                sl = max(sl, best - risk) if side > 0 else min(sl, best + risk)
    j = min(s + expiry, B.n) - 1
    if j + 1 >= B.n and s + expiry > B.n:
        return None
    px = (B.c[j] if side > 0 else B.c[j] + sp[j]) - side * slip
    return side * (px - fill) / risk, int(B.t[s]), int(B.t[j])


def run_variant(v, B, sig, others, ctx, sf, slip):
    out = []
    for i, side, dist, _ in sig:
        t_sig = int(B.t[i])
        if v == "adx25" and not (ctx["adx"][i] >= 25):
            continue
        if v == "vol_up" and not (ctx["atr"][i] >= ctx["atr_med"][i]):
            continue
        if v == "d1_trend" and ctx["d1"](t_sig + ctx["secs"]) != side:
            continue
        if v == "agree_2" and not any(0 <= i - k <= 3 and sd == side for k, sd in others):
            continue
        if v == "session" and ctx["intraday"]:
            hr = datetime.fromtimestamp(t_sig + ctx["secs"], tz=timezone.utc).hour
            if not 7 <= hr < 20:
                continue
        if v == "no_friday":
            dt = datetime.fromtimestamp(t_sig + ctx["secs"], tz=timezone.utc)
            if dt.weekday() == 4 and dt.hour >= 12:
                continue
        kw = {}
        d = dist
        if v == "limit_25":
            kw["limit_off"] = 0.25
        elif v == "sl_1.5":
            d = dist * 1.5 / 2.5
        elif v == "sl_3.5":
            d = dist * 3.5 / 2.5
        elif v == "tp_1.5":
            kw["tp_r"] = 1.5
        elif v == "tp_3":
            kw["tp_r"] = 3.0
        elif v == "time_20":
            kw["expiry"] = 20
        elif v == "trail_1r":
            kw["trail"] = True
        m = manage(B, i, side, d, sf, slip, **kw)
        if m is None:
            continue
        r, t_in, t_out = m
        r -= L.swap_cost(B, side, t_in, t_out, B.o[min(i + 1, B.n - 1)]) / d
        out.append((t_in, r))
    return out


def stats(rs):
    r = np.array(rs, float)
    n = len(r)
    if n < 2:
        return dict(n=n, avg=float(r.mean()) if n else 0.0, t=0.0, win=0.0)
    se = r.std(ddof=1) / np.sqrt(n)
    return dict(n=n, avg=float(r.mean()), t=float(r.mean() / se) if se > 0 else 0.0, win=float((r > 0.05).mean() * 100))


# ------------------------------------------------------------------ main
def combo(sym, interval, name, cm, specs):
    sf, slip, swap, est = WA.costs(sym, cm, specs)
    if swap:
        L.SWAP[sym] = swap
    digits = S.BASE.get(sym) or specs[sym]["digits"]
    h1floor = S._floor(sym, "1h")
    h1 = S.load(sym, "1h", h1floor)
    h4 = S.load(sym, "4h", h1floor)
    if sym == "XAUUSD":
        h4 = h4[h4["time"] >= T.H4_START].reset_index(drop=True)
    trend_at = ema_trend.trend_lookup(candles(h4), 14400)
    if interval == "1d":
        df = WA.daily_from_h1(h1)
    elif interval == "4h":
        df = h4
    elif interval == "1h":
        df = h1
    else:
        df = S.load(sym, interval, max(h1floor, S._floor(sym, interval)))
    secs = W.SECS.get(interval, 86400)
    B = L.Bars(sym, df, secs)
    B.crypto = "long_rate" in L.SWAP.get(sym, {})
    all_names = set(WA.names_for(interval if interval != "1d" else "4h"))
    ta = trend_at if interval not in ("1d", "4h") else (lambda t: None)
    sig_all = W.signals(digits, interval if interval != "1d" else "4h", df, ta, all_names)
    want = name.replace("_D1", "_H4") if interval == "1d" else name
    sig = [x for x in sig_all if x[3] == want]
    others = [(i, sd) for i, sd, _, n in sig_all if n != want]
    atr, adx = atr_adx(B.h, B.l, B.c)
    med = pd.Series(atr).rolling(200, min_periods=50).median().to_numpy()
    ctx = dict(atr=atr, adx=adx, atr_med=med, d1=d1_trend_lookup(h1), secs=secs, intraday=interval in ("15min", "1h"))
    cut = B.t[T.WARMUP] + SPLIT * (B.t[-1] - B.t[T.WARMUP])
    res = {}
    for v in VARIANTS:
        others_idx = [(i, sd) for i, sd in others]
        trades = run_variant(v, B, sig, others_idx, ctx, sf, slip)
        res[v] = dict(old=stats([r for t, r in trades if t < cut]), new=stats([r for t, r in trades if t >= cut]),
                      all=stats([r for _, r in trades]))
        trades15 = run_variant(v, B, sig, others_idx, ctx, 1.5 * sf, slip)
        res[v]["new15"] = stats([r for t, r in trades15 if t >= cut])
    return dict(sym=sym, tf=interval, name=name, est=est, cut=str(pd.to_datetime(int(cut), unit="s").date()),
                start=str(pd.to_datetime(int(B.t[T.WARMUP]), unit="s").date()), end=str(pd.to_datetime(int(B.t[-1]), unit="s").date()),
                res=res)


def main():
    t0 = time.time()
    budget = float(sys.argv[1]) if len(sys.argv) > 1 else 1e9
    cm = json.load(open(W.COSTS))["symbols"]
    cm = {k: v for k, v in cm.items() if v}
    specs = json.load(open(os.path.join(S.SCAN, "specs.json")))
    os.makedirs(PARTS, exist_ok=True)
    for sym, interval, name in COMBOS:
        part = os.path.join(PARTS, f"{sym}_{name}.json")
        if os.path.exists(part):
            continue
        if time.time() - t0 > budget:
            print("budget used, run again", flush=True)
            return
        r = combo(sym, interval, name, cm, specs)
        json.dump(r, open(part, "w"), default=float)
        print(sym, name, round(time.time() - t0), flush=True)
    write([json.load(open(os.path.join(PARTS, f"{s}_{n}.json"))) for s, _, n in COMBOS])


def write(rows):
    bar = 3.3
    out = ["# SignalForge engine study: do engine changes help? (full costs, held-out)\n",
           f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by `python engine_study.py`. Read-only.\n",
           "Method: see the top of `engine_study.py`. Older 70% = tuning, newest 30% = held-out. "
           f"{len(VARIANTS)} variants x {len(rows)} setups = {len(VARIANTS) * len(rows)} tests; Bonferroni bar |t| >= {bar}. "
           "Caveat: these 8 setups were picked because they looked best on this same history, so even the base rows are optimistic.\n"]
    # variant scoreboard: how many setups improve in both halves
    out += ["## Does a change help across setups?\n",
            "| Change | Better than base in BOTH halves | Avg change, older 70% | Avg change, newest 30% | Held-out trades kept |",
            "|---|---|---|---|---|"]
    for v in VARIANTS[1:]:
        both, d_old, d_new, kept = 0, [], [], []
        for r in rows:
            b, x = r["res"]["base"], r["res"][v]
            if x["old"]["n"] < 20 or x["new"]["n"] < 10:
                continue
            do, dn = x["old"]["avg"] - b["old"]["avg"], x["new"]["avg"] - b["new"]["avg"]
            d_old.append(do); d_new.append(dn); kept.append(x["new"]["n"] / max(b["new"]["n"], 1))
            both += do > 0 and dn > 0
        out.append(f"| {v} | {both} of {len(d_old)} | {np.mean(d_old):+.3f}R | {np.mean(d_new):+.3f}R | {100 * np.mean(kept):.0f}% |"
                   if d_old else f"| {v} | too few trades | | | |")
    out += ["\n## Per setup (avg R per trade, trades in brackets)\n"]
    for r in rows:
        out += [f"### {r['sym']} {r['name']}  ({r['start']} to {r['end']}, held-out from {r['cut']}{', costs estimated' if r['est'] else ''})\n",
                "| Variant | Older 70% | Newest 30% | t (newest) | 1.5x spread (newest) | Win % (all) |", "|---|---|---|---|---|---|"]
        for v in VARIANTS:
            x = r["res"][v]
            flag = " **" if abs(x["new"]["t"]) >= bar and x["new"]["avg"] > 0 else ""
            out.append(f"| {v} | {x['old']['avg']:+.3f} ({x['old']['n']}) | {x['new']['avg']:+.3f} ({x['new']['n']}){flag} | "
                       f"{x['new']['t']:+.2f} | {x['new15']['avg']:+.3f} | {x['all']['win']:.0f} |")
        out.append("")
    with open(os.path.join(L.REPORTS, "engine_study.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()

"""Target study: SignalForge's gold H4 setups with different targets and trade management.

Read-only research (no orders, no signals posted). Same costs as strategy_lab.py: spread never
below the last year's median, today's HFM swap, stop first when a bar touches both levels,
entry at the next bar's open, 70/30 time split, 1.5x spread stress.

Signals come from the real strategy code (strategies/ema_trend.py, strategies/smc.py) with
the live stop (2.5 x ATR14 for the EMA setups, structure stop for SMC). Only the exit changes:

  TP x R           take profit at x times the stop distance
  + BE             once price reaches +1R, the stop moves to the entry (fill) price
  + half at 1R     close half at +1R, move the stop on the rest to entry, rest runs to TP
  Expiry           still open after 100 bars (config signal_expiry_bars): closed at market

Gold H4 history before 2017-10-11 in the MT5 file is really daily bars, so it is skipped.

    python target_study.py   ->  reports/target_study.md
"""
import os
from datetime import datetime, timezone

import numpy as np
import pandas as pd

import strategy_lab as L
from market_data.base import Candle
from strategies import ema_trend, smc

SYM, DIGITS = "XAUUSD", 2
H4_START = pd.Timestamp("2017-10-11 05:00", tz="UTC")
LIVE = ("EMA_Pullback_H4", "EMA_Trend_H4", "SMC_Sweep_H4")
EXPIRY = 100
WARMUP = 400
TARGETS = (1.0, 1.25, 1.5, 2.0)


def signals(df):
    ema_trend.SL_ATR_MULT = 2.5                     # live config.py value
    cs = [Candle(t.to_pydatetime(), o, h, l, c) for t, o, h, l, c in
          zip(df["time"], df["open"], df["high"], df["low"], df["close"])]
    ind = ema_trend.compute(cs)
    smc_sigs, _ = smc.scan(cs, ind, DIGITS, start=WARMUP)
    out = []
    for i in range(WARMUP, len(cs) - 1):
        ev = ema_trend.evaluate_at(cs, DIGITS, i, ind)
        found = []
        if ev.side:
            found.append((ev, ema_trend.strategy_name(ev.setup, "4h")))
        if i in smc_sigs:
            found.append((smc_sigs[i], smc.strategy_name("4h")))
        for e, name in found:
            if name in LIVE:
                out.append((i, 1 if e.side == "BUY" else -1, abs(e.entry - e.sl), name))
    return out


def manage(B, i, side, dist, tp_r, be, half, spm):
    """Enter at bar i+1's open. Returns (R, exit epoch) or None if history ends first."""
    s = i + 1
    if s >= B.n:
        return None
    sp = B.sp * spm
    e = B.o[s]
    fill = e + sp[s] if side > 0 else e
    sl, risk = e - side * dist, dist
    one_r, tp = e + side * risk, e + side * tp_r * risk
    open_frac, banked, armed = 1.0, 0.0, False
    for j in range(s, min(s + EXPIRY, B.n)):
        bid_o, bid_h, bid_l = B.o[j], B.h[j], B.l[j]
        # prices as this side exits: bid for longs, ask for shorts
        xo, xh, xl = (bid_o, bid_h, bid_l) if side > 0 else (bid_o + sp[j], bid_h + sp[j], bid_l + sp[j])
        adverse = xl if side > 0 else xh
        favour = xh if side > 0 else xl
        gap = j > s and (xo - sl) * side <= 0
        if gap or (adverse - sl) * side <= 0:
            px = xo if gap else sl
            return banked + open_frac * side * (px - fill) / risk, B.t[j]
        if (favour - tp) * side >= 0:
            px = xo if j > s and (xo - tp) * side >= 0 else tp
            return banked + open_frac * side * (px - fill) / risk, B.t[j]
        if not armed and (favour - one_r) * side >= 0 and tp_r > 1.0:
            armed = True
            if half:
                banked += 0.5 * side * (one_r - fill) / risk
                open_frac = 0.5
            if be or half:
                sl = fill                                       # back to the fill price: 0R before swap
        # expiry handled after the loop
    j = s + EXPIRY - 1
    if j >= B.n:
        return None
    px = B.c[j] if side > 0 else B.c[j] + sp[j]
    return banked + open_frac * side * (px - fill) / risk, B.t[j]


def stats(r):
    r = np.asarray(r, float)
    n = len(r)
    if not n:
        return dict(n=0, win=0, scratch=0, avg=0, t=0, total=0, dd=0)
    sd = r.std(ddof=1)
    eq = np.cumsum(r)
    return dict(n=n, win=round((r > 0.05).mean() * 100, 1), scratch=round((abs(r) <= 0.05).mean() * 100, 1),
                avg=round(r.mean(), 3), t=round(r.mean() / sd * np.sqrt(n), 2) if sd else 0,
                total=round(r.sum(), 1), dd=round((np.maximum.accumulate(eq) - eq).max(), 1))


def main():
    floor = L.floor_spread(SYM)
    df = L.load(SYM, "4h", floor)
    df = df[df["time"] >= H4_START].reset_index(drop=True)
    B = L.Bars(SYM, df, 14400)
    sig = signals(df)
    cut = int(B.t[WARMUP] + 0.7 * (B.t[-1] - B.t[WARMUP]))
    variants = []
    for tp in TARGETS:
        variants.append((f"TP {tp}R", tp, False, False))
        if tp > 1.0:
            variants.append((f"TP {tp}R + BE at 1R", tp, True, False))
            variants.append((f"TP {tp}R + half at 1R, BE", tp, False, True))
    rows = []
    for label, tp, be, half in variants:
        res = {}
        for spm, tag in ((1.0, "net"), (1.5, "stress")):
            per = {"ALL": {"tune": [], "test": [], "full": []}}
            for i, side, dist, name in sig:
                out = manage(B, i, side, dist, tp, be, half, spm)
                if out is None:
                    continue
                r, t_out = out
                t_in = int(B.t[i + 1])
                r -= L.swap_cost(B, side, t_in, int(t_out), B.o[i + 1]) / dist
                for k in ("ALL", name):
                    d = per.setdefault(k, {"tune": [], "test": [], "full": []})
                    d["full"].append(r)
                    if t_out < cut:
                        d["tune"].append(r)
                    elif t_in >= cut:
                        d["test"].append(r)
            res[tag] = {k: {p: stats(v) for p, v in d.items()} for k, d in per.items()}
        rows.append((label, res))
    write(rows, len(sig), cut, B, floor)


def write(rows, nsig, cut, B, floor):
    d0 = pd.to_datetime(int(B.t[WARMUP]), unit="s").date()
    dc = pd.to_datetime(cut, unit="s").date()
    d1 = pd.to_datetime(int(B.t[-1]), unit="s").date()
    L_ = [f"# Gold H4 target study (SignalForge live setups, real spread and swap)\n",
          f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by `python target_study.py`. Read-only.\n",
          f"Setups: {', '.join(LIVE)} on XAUUSD H4, live stops (2.5xATR / SMC structure). {nsig} signals "
          f"{d0} to {d1}. Spread floor {floor:.2f}, today's HFM swap. Older 70% ({d0} to {dc}) / newest 30% "
          f"({dc} to {d1}). Win = R > +0.05; scratch = within 0.05R of zero (break-even exits).\n",
          "Nothing is picked on the newest 30% here: every variant is shown, so read the test column as "
          "out-of-sample only for a variant you would have chosen from the older 70%.\n",
          "## All three setups together\n",
          "| Exit | Older 70%: win % / avg R | Newest 30%: trades | Win % | Scratch % | Avg R | t | Total R | Max DD R "
          "| Avg R at 1.5x spread | Full history win % / avg R / t |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for label, res in rows:
        a, s = res["net"]["ALL"], res["stress"]["ALL"]
        tu, te, fu = a["tune"], a["test"], a["full"]
        L_.append(f"| {label} | {tu['win']} / {tu['avg']:+.3f} | {te['n']} | {te['win']} | {te['scratch']} | "
                  f"{te['avg']:+.3f} | {te['t']} | {te['total']} | {te['dd']} | {s['test']['avg']:+.3f} | "
                  f"{fu['win']} / {fu['avg']:+.3f} / {fu['t']} |")
    for name in LIVE:
        L_ += [f"\n## {name}\n", "| Exit | Older 70%: n / win % / avg R | Newest 30%: n / win % / avg R / t | "
               "Full history: n / win % / avg R / t |", "|---|---|---|---|"]
        for label, res in rows:
            a = res["net"].get(name)
            if not a:
                continue
            tu, te, fu = a["tune"], a["test"], a["full"]
            L_.append(f"| {label} | {tu['n']} / {tu['win']} / {tu['avg']:+.3f} | {te['n']} / {te['win']} / "
                      f"{te['avg']:+.3f} / {te['t']} | {fu['n']} / {fu['win']} / {fu['avg']:+.3f} / {fu['t']} |")
    with open(os.path.join(L.REPORTS, "target_study.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L_) + "\n")
    print("\n".join(L_[:20]))


if __name__ == "__main__":
    main()

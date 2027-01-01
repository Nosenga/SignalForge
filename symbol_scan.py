"""Symbol scan: SignalForge's live H4 and H1 setups on other HFM symbols, held-out, real spread and swap.

Read-only research. Data: research_data/mt5 (XAUUSD, EURUSD, USDJPY, BTCUSD) and
research_data/mt5_scan (other symbols, plus specs.json with digits and swaps), both from MT5.

Same simulator and costs as target_study.py / scale_out_study.py: next-bar-open entries, spread
never below the last year's median, today's HFM swap, stop first, 100-bar expiry, current exit
(TP 2R). H1 signals need the H4 trend to agree (live HTF filter). Older 70% / newest 30% by time.

Guarding against a lucky pick: with N symbols tested, one will look good by chance. A symbol
counts as a REAL candidate only if, on the newest 30%: 100+ trades, t >= the Bonferroni bar
(one-sided 5% split over N symbols, about 2.8 for 18), positive at 1.5x spread, AND it was
also positive on the older 70%. "Promising" = t >= 2 with the other conditions.

    python symbol_scan.py       ->  reports/symbol_scan.md      (H4 + H1)
    python symbol_scan.py m15   ->  reports/symbol_scan_m15.md  (M15 setups, H4 trend filter)
"""
import json
import os
import sys
from datetime import datetime, timezone
from statistics import NormalDist

import pandas as pd

import strategy_lab as L
import target_study as T
from scale_out_study import candles, run
from strategies import ema_trend, smc

SCAN = os.path.join(L.HERE, "research_data", "mt5_scan")
BASE = {"XAUUSD": 2, "EURUSD": 5, "USDJPY": 3, "BTCUSD": 3}
CURRENT = {"XAUUSD", "EURUSD", "USDJPY"}          # BTCUSD is a candidate, not current
LIVE_H4 = {"EMA_Pullback_H4", "EMA_Trend_H4", "SMC_Sweep_H4"}
LIVE_H1 = {"EMA_Trend_H1"}
LIVE_M15 = {"EMA_Pullback_M15", "SMC_Sweep_M15"}
M15 = len(sys.argv) > 1 and sys.argv[1].lower() == "m15"
TFS = [("15min", 900, LIVE_M15)] if M15 else [("4h", 14400, LIVE_H4), ("1h", 3600, LIVE_H1)]
NEED = "15min" if M15 else "1h"


def path(sym, interval):
    p = os.path.join(SCAN, f"{sym}_{interval}.csv")
    return p if os.path.exists(p) else os.path.join(L.DATA, f"{sym}_{interval}.csv")


def load(sym, interval, floor):
    df = pd.read_csv(path(sym, interval))
    df["time"] = pd.to_datetime(df["time"], utc=True)
    df["spread"] = df["spread"].clip(lower=floor)
    df = df.drop_duplicates("time", keep="last").sort_values("time").reset_index(drop=True)
    gaps = df["time"].diff().dt.total_seconds()
    want = {"4h": 14400, "1h": 3600, "15min": 900, "5min": 300}[interval]
    # skip any early stretch stored at a coarser timeframe (gold "H4" before 2017 is daily)
    bad = gaps.rolling(50).median() > want * 1.5
    if bad.any():
        df = df[df.index > bad[bad].index.max()]
    start = pd.Timestamp("2017-01-01" if sym == "BTCUSD" else "2005-01-01", tz="UTC")
    return df[df["time"] >= start].reset_index(drop=True)


def floor_of(sym):
    if M15:                       # the faster file's own recent median, if it is wider
        return max(_floor(sym, "1h"), _floor(sym, "15min"))
    return _floor(sym, "1h")


def _floor(sym, interval):
    df = pd.read_csv(path(sym, interval))
    df["time"] = pd.to_datetime(df["time"], utc=True)
    recent = df[df["time"] >= df["time"].iloc[-1] - pd.Timedelta(days=365)]
    return float(recent["spread"].median())


def set_swap(sym, spec):
    """Add a symbol's swap to strategy_lab.SWAP from its MT5 spec."""
    if sym in L.SWAP or spec is None:
        return
    if spec["swap_mode"] == 1:                          # points
        L.SWAP[sym] = {"long": -min(spec["swap_long"], 0) * spec["point"],
                       "short": -min(spec["swap_short"], 0) * spec["point"]}
    elif spec["swap_mode"] in (5, 6):                   # annual interest on price
        L.SWAP[sym] = {"long_rate": -min(spec["swap_long"], 0) / 100, "short_rate": -min(spec["swap_short"], 0) / 100}
    elif spec["swap_mode"] in (2, 3):                   # money per lot in the quote/margin currency
        c = spec.get("contract") or 1.0
        L.SWAP[sym] = {"long": -min(spec["swap_long"], 0) / c, "short": -min(spec["swap_short"], 0) / c}
    else:
        L.SWAP[sym] = {"long": 0.0, "short": 0.0}


def signals(sym, digits, interval, df, trend_at, live):
    ema_trend.SL_ATR_MULT = 2.5
    cs = candles(df)
    ind = ema_trend.compute(cs)
    smc_sigs, _ = smc.scan(cs, ind, digits, start=T.WARMUP)
    step = pd.Timedelta(seconds={"4h": 14400, "1h": 3600, "15min": 900}[interval]).to_pytimedelta()
    out = []
    for i in range(T.WARMUP, len(cs) - 1):
        found = []
        ev = ema_trend.evaluate_at(cs, digits, i, ind)
        if ev.side:
            found.append((ev, ema_trend.strategy_name(ev.setup, interval)))
        if i in smc_sigs:
            found.append((smc_sigs[i], smc.strategy_name(interval)))
        for e, name in found:
            if name not in live:
                continue
            if interval != "4h" and trend_at(cs[i].time + step) != ("up" if e.side == "BUY" else "down"):
                continue
            out.append((i, 1 if e.side == "BUY" else -1, abs(e.entry - e.sl), name))
    return out


def main():
    specs = {}
    if os.path.exists(os.path.join(SCAN, "specs.json")):
        specs = json.load(open(os.path.join(SCAN, "specs.json")))
    syms = dict(BASE)
    for k, v in specs.items():
        if os.path.exists(path(k, "4h")) and os.path.exists(path(k, NEED)):
            syms.setdefault(k, v["digits"])
    rows = []
    for sym, digits in syms.items():
        if not (os.path.exists(path(sym, "4h")) and os.path.exists(path(sym, NEED))):
            continue
        set_swap(sym, specs.get(sym))
        floor = floor_of(sym)
        h4 = load(sym, "4h", floor)
        trend_at = ema_trend.trend_lookup(candles(h4), 14400)
        both = {"tune": [], "test": []}
        res = {}
        for interval, secs, live in TFS:
            df = h4 if interval == "4h" else load(sym, interval, floor)
            if len(df) < T.WARMUP + 500:
                continue
            B = L.Bars(sym, df, secs)
            sig = signals(sym, digits, interval, df, trend_at, live)
            cut = int(B.t[T.WARMUP] + 0.7 * (B.t[-1] - B.t[T.WARMUP]))
            r = run(B, sig, cut, 2.0, False, False).get("LIVE")
            rs = run(B, sig, cut, 2.0, False, False, spm=1.5).get("LIVE")
            res[interval] = dict(r=r, stress=rs, cut=str(pd.to_datetime(cut, unit="s").date()),
                                 start=str(pd.to_datetime(int(B.t[T.WARMUP]), unit="s").date()))
        rows.append(dict(sym=sym, floor=floor, res=res, base=sym in CURRENT))
        print(sym, {k: (v["r"]["test"]["n"], v["r"]["test"]["avg"], v["r"]["test"]["t"]) for k, v in res.items() if v["r"]})
    write(rows)


def write(rows):
    n_new = sum(1 for r in rows if not r["base"]) or 1
    k = len(TFS)
    bar = round(NormalDist().inv_cdf(1 - 0.05 / (k * n_new)), 2)   # timeframes x symbols tests
    title = "M15" if M15 else "H4/H1"
    out = [f"# Symbol scan: SignalForge {title} setups on other HFM symbols (held-out, real spread and swap)\n",
           f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by `python symbol_scan.py{' m15' if M15 else ''}`. "
           "Read-only.\n",
           ("Setups: M15 = EMA_Pullback, SMC_Sweep with the H4 trend filter (switched off live). M15 history is short "
            "(about 15 months for new symbols), so the newest 30% is only about 4-5 months. " if M15 else
            "Live setups only: H4 = EMA_Pullback, EMA_Trend, SMC_Sweep; H1 = EMA_Trend with the H4 trend filter. ") +
           "Current exit (TP 2R). Spread never below the last year's median; today's HFM swap.\n",
           f"{n_new} new symbols x {k} timeframe(s) tested, so the bar for a real candidate is **t >= {bar}** on the "
           "newest 30% (Bonferroni, one-sided 5%), plus 100+ trades, positive at 1.5x spread and positive on the older "
           "70%. Promising = t >= 2 with the rest.\n",
           "| Symbol | TF | Median spread | Older 70%: trades / avg R | Newest 30% from | Trades | Win % | Avg R | t | "
           "Total R | Max DD R | Avg R at 1.5x spread | Verdict |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    lines = []
    for r in rows:
        for tf, v in r["res"].items():
            if not v["r"]:
                continue
            tu, te, st = v["r"]["tune"], v["r"]["test"], v["stress"]["test"]
            ok = te["n"] >= 100 and st["avg"] > 0 and tu["avg"] > 0
            verdict = ("REAL" if ok and te["t"] >= bar else "promising" if ok and te["t"] >= 2 else "no")
            if r["base"]:
                verdict = "(current)" if r["sym"] in ("XAUUSD", "USDJPY") else "(reference)"
            lines.append((te["t"], f"| {r['sym']} | {tf.upper()} | {r['floor']:.5g} | {tu['n']} / {tu['avg']:+.3f} | "
                          f"{v['cut']} | {te['n']} | {te['win']} | {te['avg']:+.3f} | {te['t']} | {te['total']} | "
                          f"{te['dd']} | {st['avg']:+.3f} | {verdict} |"))
    out += [l for _, l in sorted(lines, key=lambda x: -x[0])]
    name = "symbol_scan_m15.md" if M15 else "symbol_scan.md"
    with open(os.path.join(L.REPORTS, name), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()

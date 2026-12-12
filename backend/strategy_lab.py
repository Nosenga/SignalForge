"""Strategy lab: published, rule-based strategies replayed honestly on HFM MT5 history.

Read-only research. Sends no orders, posts no signals, uses no paid service and no Twelve
Data credits. Data comes from research_data/mt5 (fetch_mt5_history.py plus D1 and #BTCUSD).

    python strategy_lab.py            ->  reports/strategy_lab.md, reports/strategy_lab.json

Strategies (rules fixed before looking at results, small parameter grids):
  gold_overnight_long   Blose, Gondhalekar & Kort (2014, 2018): gold rises overnight, falls by day.
                        BUY XAUUSD at hour E UTC, close at hour X UTC. H1.
  gold_day_short        Same papers, other half: SELL XAUUSD in the day session. H1.
  fx_local_hours        Breedon & Ranaldo (2013): a currency weakens in its own trading hours.
                        EURUSD SELL in Europe, EURUSD BUY in US hours, USDJPY BUY in Tokyo,
                        USDJPY SELL in US hours. H1.
  asian_breakout        Popular YouTube / forum "London breakout": trade the first break of
                        the 00:00-07:00 UTC range between 07:00 and W UTC. H1.
  turtle                Donchian breakout (Turtle System 1/2): N-day breakout, 2xATR20 stop,
                        exit on the opposite M-day channel. D1, long and short.
  tsmom                 Moskowitz, Ooi & Pedersen (2012) time-series momentum: at each month
                        end hold the sign of the past L-day return for one month. D1.
  ma_trend              Moving-average trend (Grayscale BTC note, classic 50-day / 20-100 rules). D1.
  rsi2                  Connors & Alvarez RSI(2) pullback in the 200-day trend, exit on SMA5. D1.

Costs (honest by design):
  * Spread: each bar's recorded MT5 spread, but never below the median spread of the last
    365 days of H1 bars (old and D1 bars record near-zero spreads). BUY fills at the ask and
    exits at the bid; SELL fills at the bid and exits at the ask.
  * Swap: today's HFM swap rates, charged per server midnight held (Wednesday x3 for FX and
    gold, every night for BTC). Rates were lower before 2022, so older swaps are overstated.
  * Stop first if a bar reaches stop and target; gaps fill at the open; entries at the next
    bar's open (no same-bar fills on signals).
  * Stress = spread x1.5. Gross = no spread and no swap (the edge before any cost).

Method: each history (after warm-up) is split by time; variants are picked on the older 70%
and judged once on the newest 30%. The "default" variant is the published rule fixed in
advance, so its result over the full history is not tuned at all.
"""
import json
import math
import os
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from fetch_mt5_history import us_dst

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "research_data", "mt5")
REPORTS = os.path.join(HERE, "reports")

# Today's HFM demo swaps, in price units per night (BTC: annual rate on price).
SWAP = {
    "XAUUSD": {"long": 0.7286, "short": 0.0},
    "EURUSD": {"long": 0.000081, "short": 0.0},
    "USDJPY": {"long": 0.0, "short": 0.0232},
    "BTCUSD": {"long_rate": 0.08, "short_rate": 0.04},
}
START = {"XAUUSD": "2008-01-01", "EURUSD": "2005-01-01", "USDJPY": "2005-01-01", "BTCUSD": "2017-01-01"}
TRAIN_FRAC = 0.7


# ------------------------------------------------------------------ data

def floor_spread(sym):
    h1 = pd.read_csv(os.path.join(DATA, f"{sym}_1h.csv"))
    h1["time"] = pd.to_datetime(h1["time"], utc=True)
    recent = h1[h1["time"] >= h1["time"].iloc[-1] - pd.Timedelta(days=365)]
    return float(recent["spread"].median())


def load(sym, interval, floor):
    df = pd.read_csv(os.path.join(DATA, f"{sym}_{interval}.csv"))
    df["time"] = pd.to_datetime(df["time"], utc=True)
    df = df[df["time"] >= pd.Timestamp(START[sym], tz="UTC")].reset_index(drop=True)
    df["spread"] = df["spread"].clip(lower=floor)
    return df


class Bars:
    """Numpy view of one history plus the bits the simulator needs."""

    def __init__(self, sym, df, bar_secs):
        self.sym, self.df, self.n = sym, df, len(df)
        self.o, self.h, self.l, self.c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
        self.sp = df["spread"].to_numpy(float)
        self.t = df["time"].to_numpy("datetime64[s]").astype("int64")      # UTC open, epoch seconds
        self.bar = bar_secs
        self.crypto = sym == "BTCUSD"


def _server_day(ts):
    """Server date ordinal (HFM: New York + 7h) of a UTC epoch second."""
    dt = datetime.fromtimestamp(int(ts), tz=timezone.utc).replace(tzinfo=None)
    off = 3 if us_dst(dt) else 2
    return (ts + off * 3600) // 86400


def swap_cost(B, side, t_in, t_out, price):
    """Swap in price units for a position held from t_in to t_out (epoch s)."""
    d0, d1 = _server_day(t_in), _server_day(t_out)
    if d1 <= d0:
        return 0.0
    s = SWAP[B.sym]
    if B.crypto:
        rate = s["long_rate"] if side > 0 else s["short_rate"]
        return (d1 - d0) * price * rate / 365.0
    per = s["long"] if side > 0 else s["short"]
    if per == 0:
        return 0.0
    nights = 0
    for d in range(d0, d1):                 # rollover at the end of server day d
        wd = (d + 3) % 7                    # 1970-01-01 was a Thursday -> Monday = 0
        nights += 3 if wd == 2 else (0 if wd >= 5 else 1)
    return nights * per


def sim(B, start, side, cost, dist=None, sl=None, tp_r=None, exit_idx=None, exit_flag=None,
        max_hold=None, entry=None):
    """One trade. Entry at the open of bar `start` (or at `entry` inside it, for stop orders).
    Returns dict(r, t_in, t_out) or None if the data ends first."""
    o, h, l, c = B.o, B.h, B.l, B.c
    sp = B.sp * cost["spm"]
    stop_entry = entry is not None
    e = entry if stop_entry else o[start]
    fill = e + sp[start] if side > 0 else e
    if sl is None:
        sl = e - side * dist
    risk = abs(e - sl)
    if risk <= 0:
        return None
    tp = e + side * tp_r * risk if tp_r else None
    t_in = B.t[start] + (B.bar // 2 if stop_entry else 0)
    for j in range(start, B.n):
        first = j == start
        px = t_out = None
        if exit_idx is not None and j >= exit_idx and not first:
            px, t_out = (o[j] if side > 0 else o[j] + sp[j]), B.t[j]
        elif side > 0:
            if not first and o[j] <= sl:
                px, t_out = o[j], B.t[j]
            elif l[j] <= sl:
                px, t_out = sl, B.t[j] + B.bar // 2
            elif tp is not None and not first and o[j] >= tp:
                px, t_out = o[j], B.t[j]
            elif tp is not None and h[j] >= tp and not stop_entry * first:
                px, t_out = tp, B.t[j] + B.bar // 2
        else:
            a_o, a_h, a_l = o[j] + sp[j], h[j] + sp[j], l[j] + sp[j]
            if not first and a_o >= sl:
                px, t_out = a_o, B.t[j]
            elif a_h >= sl:
                px, t_out = sl, B.t[j] + B.bar // 2
            elif tp is not None and not first and a_o <= tp:
                px, t_out = a_o, B.t[j]
            elif tp is not None and a_l <= tp and not stop_entry * first:
                px, t_out = tp, B.t[j] + B.bar // 2
        if px is None and ((exit_flag is not None and exit_flag[j] * side < 0)
                           or (max_hold and j - start + 1 >= max_hold)):
            px, t_out = (c[j] if side > 0 else c[j] + sp[j]), B.t[j] + B.bar
        if px is not None:
            pnl = (px - fill) if side > 0 else (fill - px)
            if cost["swap"]:
                pnl -= swap_cost(B, side, t_in, t_out, e)
            return {"r": pnl / risk, "t_in": int(t_in), "t_out": int(t_out), "side": side, "j": j}
    return None


# ------------------------------------------------------------------ indicators

def atr(B, n):
    pc = np.r_[B.c[0], B.c[:-1]]
    tr = np.maximum(B.h - B.l, np.maximum(abs(B.h - pc), abs(B.l - pc)))
    return pd.Series(tr).ewm(alpha=1 / n, adjust=False).mean().to_numpy()


def sma(x, n):
    return pd.Series(x).rolling(n).mean().to_numpy()


def rsi(x, n):
    d = pd.Series(x).diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return (100 - 100 / (1 + up / dn)).to_numpy()


def daily_range_h1(B):
    """Average 24-hour range over ~20 days, from H1 bars up to each bar's close."""
    rng = pd.Series(B.h).rolling(24).max() - pd.Series(B.l).rolling(24).min()
    return rng.rolling(480).mean().to_numpy()


# ------------------------------------------------------------------ strategies

def hours_index(B):
    """(day ordinal, hour) -> bar index, UTC."""
    day = B.t // 86400
    hour = (B.t % 86400) // 3600
    return {(int(d), int(hh)): i for i, (d, hh) in enumerate(zip(day, hour))}


def session_trades(B, side, E, X, k, cost, ctx):
    """Enter at the open of the E:00 UTC bar, leave at the open of the X:00 bar."""
    idx, dr = ctx["hidx"], ctx["drange"]
    out = []
    days = sorted({d for d, _ in idx})
    for d in days:
        i = idx.get((d, E))
        if i is None or i < 500 or np.isnan(dr[i - 1]):
            continue
        dx = d if X > E else d + 1
        x = idx.get((dx, X))
        if x is None or x <= i or x - i > 24:
            continue
        tr = sim(B, i, side, cost, dist=k * dr[i - 1], exit_idx=x)
        if tr:
            out.append(tr)
    return out


def asian_breakout(B, W, slmode, rr, cost, ctx):
    idx = ctx["hidx"]
    out = []
    for d in sorted({d for d, _ in idx}):
        rng = [idx.get((d, hh)) for hh in range(0, 7)]
        if any(r is None for r in rng):
            continue
        hi = max(B.h[r] for r in rng)
        lo = min(B.l[r] for r in rng)
        if hi <= lo:
            continue
        exit_i = idx.get((d, 20))
        if exit_i is None:
            continue
        for hh in range(7, W):
            j = idx.get((d, hh))
            if j is None:
                continue
            up, dn = B.h[j] >= hi, B.l[j] <= lo
            if up and dn:
                break                                   # ambiguous bar: skip the day
            if up or dn:
                side = 1 if up else -1
                lvl = hi if up else lo
                stop = (lo if up else hi) if slmode == "opposite" else (hi + lo) / 2
                e = max(lvl, B.o[j]) if up else min(lvl, B.o[j])  # gap through the level fills at the open
                tr = sim(B, j, side, cost, sl=stop, tp_r=rr, exit_idx=exit_i, entry=e)
                if tr:
                    out.append(tr)
                break
    return out


def run_positions(B, warm, signal_at, cost, stop_k, a, exit_flag=None, max_hold=None, exit_idx_fn=None):
    """One position at a time. signal_at(i) -> side or 0 at bar i's close; entry next open."""
    out, i = [], warm
    while i < B.n - 1:
        side = signal_at(i)
        if side:
            xi = exit_idx_fn(i) if exit_idx_fn else None
            tr = sim(B, i + 1, side, cost, dist=stop_k * a[i], exit_flag=exit_flag, max_hold=max_hold,
                     exit_idx=xi)
            if tr is None:
                break
            out.append(tr)
            back = 1 if xi is not None and tr["j"] == xi else 0   # left at an open: re-signal on the bar before
            i = max(tr["j"] - back, i + 1)
            continue
        i += 1
    return out


def turtle(B, N, M, cost, ctx):
    a = ctx["atr20"]
    hiN = pd.Series(B.h).rolling(N).max().shift(1).to_numpy()
    loN = pd.Series(B.l).rolling(N).min().shift(1).to_numpy()
    hiM = pd.Series(B.h).rolling(M).max().shift(1).to_numpy()
    loM = pd.Series(B.l).rolling(M).min().shift(1).to_numpy()
    # exit_flag: -1 closes longs (close below M-low), +1 closes shorts (close above M-high)
    flag = np.where(B.c < loM, -1, np.where(B.c > hiM, 1, 0))

    def sig(i):
        if B.c[i] > hiN[i]:
            return 1
        if B.c[i] < loN[i]:
            return -1
        return 0
    return run_positions(B, max(N, M) + 20, sig, cost, 2.0, a, exit_flag=_flag(flag))


def _flag(flag):
    """sim() exits a long when flag < 0 and a short when flag > 0."""
    return np.where(flag < 0, -1, np.where(flag > 0, 1, 0))


def tsmom(B, L, k, cost, ctx):
    a = ctx["atr20"]
    months = pd.to_datetime(B.t, unit="s").to_period("M").to_numpy()
    last = np.r_[months[1:] != months[:-1], False]       # last bar of each month
    ends = np.flatnonzero(last)

    def sig(i):
        if not last[i] or i < L:
            return 0
        return 1 if B.c[i] > B.c[i - L] else -1

    def exit_at(i):
        nxt = ends[ends > i]
        return int(nxt[0]) + 1 if len(nxt) and nxt[0] + 1 < B.n else None
    return run_positions(B, L + 1, sig, cost, k, a, exit_idx_fn=exit_at)


def ma_trend(B, mode, cost, ctx):
    a = ctx["atr20"]
    if mode.startswith("sma50"):
        up = B.c > sma(B.c, 50)
        warm = 60
    else:
        up = sma(B.c, 20) > sma(B.c, 100)
        warm = 110
    both = mode.endswith("ls")
    flag = np.where(up, 1, -1)                            # long exits when trend turns down

    def sig(i):
        if i < warm:
            return 0
        if up[i] and not up[i - 1]:
            return 1
        if both and (not up[i]) and up[i - 1]:
            return -1
        return 0
    return run_positions(B, warm, sig, cost, 3.0, a, exit_flag=flag)


def rsi2(B, T, k, cost, ctx):
    a, r2, s200, s5 = ctx["atr20"], ctx["rsi2"], ctx["sma200"], ctx["sma5"]
    flag = np.where(B.c > s5, -1, np.where(B.c < s5, 1, 0))  # long exits above SMA5, short below

    def sig(i):
        if np.isnan(s200[i]):
            return 0
        if B.c[i] > s200[i] and r2[i] < T:
            return 1
        if B.c[i] < s200[i] and r2[i] > 100 - T:
            return -1
        return 0
    return run_positions(B, 210, sig, cost, k, a, exit_flag=flag, max_hold=10)


# Strategy table: (name, symbols, interval, variants, default, runner, min tune trades, source)
def grid(**kw):
    keys = list(kw)
    out = [{}]
    for k in keys:
        out = [dict(v, **{k: x}) for v in out for x in kw[k]]
    return out


STRATS = [
    ("gold_overnight_long", ["XAUUSD"], "1h",
     grid(side=[1], E=[22, 23, 0, 1], X=[6, 7, 8], k=[0.5, 1.0]), dict(side=1, E=23, X=7, k=1.0), "session",
     "Blose, Gondhalekar & Kort 2014/2018"),
    ("gold_day_short", ["XAUUSD"], "1h",
     grid(side=[-1], E=[7, 8, 13], X=[19, 20], k=[0.5, 1.0]), dict(side=-1, E=8, X=20, k=1.0), "session",
     "Blose, Gondhalekar & Kort 2014/2018"),
    ("eurusd_europe_short", ["EURUSD"], "1h",
     grid(side=[-1], E=[6, 7, 8], X=[11, 12, 13], k=[0.5, 1.0]), dict(side=-1, E=7, X=12, k=1.0), "session",
     "Breedon & Ranaldo 2013"),
    ("eurusd_us_long", ["EURUSD"], "1h",
     grid(side=[1], E=[12, 13, 14], X=[18, 19, 20], k=[0.5, 1.0]), dict(side=1, E=13, X=19, k=1.0), "session",
     "Breedon & Ranaldo 2013"),
    ("usdjpy_tokyo_long", ["USDJPY"], "1h",
     grid(side=[1], E=[23, 0, 1], X=[5, 6, 7], k=[0.5, 1.0]), dict(side=1, E=0, X=6, k=1.0), "session",
     "Breedon & Ranaldo 2013"),
    ("usdjpy_us_short", ["USDJPY"], "1h",
     grid(side=[-1], E=[12, 13, 14], X=[18, 19, 20], k=[0.5, 1.0]), dict(side=-1, E=13, X=19, k=1.0), "session",
     "Breedon & Ranaldo 2013"),
    ("asian_breakout", ["XAUUSD", "EURUSD", "USDJPY"], "1h",
     grid(W=[11, 13], slmode=["opposite", "mid"], rr=[1.0, 2.0]), dict(W=11, slmode="opposite", rr=2.0), "asian",
     "YouTube/forum London breakout"),
    ("turtle", ["XAUUSD", "EURUSD", "USDJPY", "BTCUSD"], "1d",
     [dict(N=20, M=10), dict(N=55, M=20), dict(N=20, M=20), dict(N=55, M=10)], dict(N=20, M=10), "turtle",
     "Turtle System 1/2 (Faith 2003)"),
    ("tsmom", ["XAUUSD", "EURUSD", "USDJPY", "BTCUSD"], "1d",
     grid(L=[63, 126, 252], k=[3.0, 5.0]), dict(L=252, k=5.0), "tsmom", "Moskowitz, Ooi & Pedersen 2012"),
    ("ma_trend", ["XAUUSD", "EURUSD", "USDJPY", "BTCUSD"], "1d",
     [dict(mode=m) for m in ("sma50_long", "sma50_ls", "x20_100_long", "x20_100_ls")], dict(mode="sma50_long"),
     "ma", "Grayscale 2023 / classic MA rules"),
    ("rsi2", ["XAUUSD", "EURUSD", "USDJPY", "BTCUSD"], "1d",
     grid(T=[5, 10], k=[2.0, 3.0]), dict(T=10, k=3.0), "rsi2", "Connors & Alvarez 2008"),
]

MIN_TUNE = {"1h": 100, "1d": 20}
BAR = {"1h": 3600, "1d": 86400}


def run(kind, B, v, cost, ctx):
    if kind == "session":
        return session_trades(B, v["side"], v["E"], v["X"], v["k"], cost, ctx)
    if kind == "asian":
        return asian_breakout(B, v["W"], v["slmode"], v["rr"], cost, ctx)
    if kind == "turtle":
        return turtle(B, v["N"], v["M"], cost, ctx)
    if kind == "tsmom":
        return tsmom(B, v["L"], v["k"], cost, ctx)
    if kind == "ma":
        return ma_trend(B, v["mode"], cost, ctx)
    return rsi2(B, v["T"], v["k"], cost, ctx)


# ------------------------------------------------------------------ stats

def stats(rs):
    r = np.asarray(rs, float)
    n = len(r)
    if n == 0:
        return {"n": 0, "win": 0.0, "total": 0.0, "avg": 0.0, "t": 0.0, "dd": 0.0}
    sd = r.std(ddof=1) if n > 1 else 0.0
    eq = np.cumsum(r)
    return {"n": n, "win": round(float((r > 0).mean() * 100), 1), "total": round(float(r.sum()), 1),
            "avg": round(float(r.mean()), 3), "t": round(float(r.mean() / sd * math.sqrt(n)) if sd else 0.0, 2),
            "dd": round(float((np.maximum.accumulate(eq) - eq).max()), 1)}


def split(trades, cut):
    tune = [x["r"] for x in trades if x["t_out"] < cut]
    test = [x["r"] for x in trades if x["t_in"] >= cut]
    return tune, test


def vtxt(v):
    return ", ".join(f"{k}={x}" for k, x in v.items() if k != "side")


def main():
    t0 = time.time()
    NORMAL, STRESS, GROSS = {"spm": 1.0, "swap": True}, {"spm": 1.5, "swap": True}, {"spm": 0.0, "swap": False}
    RAW = {"spm": 0.5, "swap": True}       # rough raw/Zero account: half the all-in cost of today's spread
    floors = {s: floor_spread(s) for s in START}
    cache, rows, tested = {}, [], 0
    for name, syms, interval, variants, default, kind, source in STRATS:
        for sym in syms:
            key = (sym, interval)
            if key not in cache:
                B = Bars(sym, load(sym, interval, floors[sym]), BAR[interval])
                ctx = {"atr20": atr(B, 20), "rsi2": rsi(B.c, 2), "sma200": sma(B.c, 200), "sma5": sma(B.c, 5)}
                if interval == "1h":
                    ctx.update(hidx=hours_index(B), drange=daily_range_h1(B))
                cache[key] = (B, ctx)
            B, ctx = cache[key]
            warm = 500 if interval == "1h" else 260
            cut = int(B.t[warm] + TRAIN_FRAC * (B.t[-1] - B.t[warm]))
            per_var = []
            for v in variants:
                tested += 1
                tr = run(kind, B, v, NORMAL, ctx)
                tune, test = split(tr, cut)
                per_var.append((v, tr, stats(tune), stats(test)))
            ok = [p for p in per_var if p[2]["n"] >= MIN_TUNE[interval]] or per_var
            v, tr, st_tune, st_test = max(ok, key=lambda p: p[2]["avg"])
            test_stress = stats(split(run(kind, B, v, STRESS, ctx), cut)[1])
            test_gross = stats(split(run(kind, B, v, GROSS, ctx), cut)[1])
            test_raw = stats(split(run(kind, B, v, RAW, ctx), cut)[1])
            dv = next(p for p in per_var if p[0] == default)
            d_full = stats([x["r"] for x in dv[1]])
            d_stress_full = stats([x["r"] for x in run(kind, B, default, STRESS, ctx)])
            med_var_test = float(np.median([p[3]["avg"] for p in per_var]))
            test_side = {s: stats(split([x for x in tr if x["side"] == s], cut)[1])["total"] for s in (1, -1)}
            row = dict(strategy=name, symbol=sym, tf=interval.upper(), source=source, picked=vtxt(v),
                       tune=st_tune, test=st_test, stress=test_stress, gross=test_gross, raw=test_raw,
                       test_from=str(pd.to_datetime(cut, unit="s").date()),
                       test_to=str(pd.to_datetime(int(B.t[-1]), unit="s").date()),
                       data_from=str(pd.to_datetime(int(B.t[warm]), unit="s").date()),
                       default=vtxt(default), default_test=dv[3], default_full=d_full,
                       default_full_stress=d_stress_full, median_variant_test_avg=round(med_var_test, 3),
                       variants=len(variants), buy_r=test_side[1], sell_r=test_side[-1],
                       spread_floor=floors[sym])
            t, s = st_test, test_stress
            row["candidate"] = t["n"] >= 100 and t["avg"] > 0 and t["t"] >= 2 and s["avg"] > 0
            dfl, dfs = d_full, d_stress_full
            row["default_holds"] = dfl["n"] >= 100 and dfl["avg"] > 0 and dfl["t"] >= 2 and dfs["avg"] > 0 \
                and dv[3]["avg"] > 0
            rows.append(row)
            print(f"{name:20s} {sym:7s} test n={t['n']:4d} avg={t['avg']:+.3f} t={t['t']:+.2f} "
                  f"stress={s['avg']:+.3f} | default full n={dfl['n']} avg={dfl['avg']:+.3f} t={dfl['t']:+.2f}")
    secs = time.time() - t0
    os.makedirs(REPORTS, exist_ok=True)
    with open(os.path.join(REPORTS, "strategy_lab.json"), "w") as f:
        json.dump({"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "variants_tested": tested,
                   "spread_floors": floors, "rows": rows}, f, indent=1)
    write_report(rows, tested, floors, secs)


def f3(x):
    return f"{x:+.3f}"


def write_report(rows, tested, floors, secs):
    L = []
    w = L.append
    w("# Strategy lab: published strategies on HFM MT5 data (held-out, real spread and swap)\n")
    w(f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC in {secs / 60:.1f} min by `python strategy_lab.py`. "
      "Read-only: no orders, no signals posted, no paid data.\n")
    w("Method and costs are described at the top of `strategy_lab.py`. In short: entries at the next bar's open, "
      "BUY at the ask and SELL out at the ask, spread never below the last year's median "
      f"({', '.join(f'{s} {v:.5g}' for s, v in floors.items())}), today's HFM swaps charged every rollover, stop "
      "first when a bar touches both levels. Variants are picked on the older 70% of each history and judged once "
      "on the newest 30%. **Stress** = 1.5x spread. **Raw-account** = 0.5x spread, a rough stand-in for a raw "
      "spread + commission account such as HFM Zero. **Gross** = no spread, no swap, the ceiling no account can beat. **Default** = the published rule, "
      "fixed in advance, so its full-history result has no tuning in it.\n")
    w(f"{tested} variants were tested over {len(rows)} strategy/symbol pairs, so a few t-stats near 2 are expected "
      "by luck alone.\n")
    cands = [r for r in rows if r["candidate"]]
    holds = [r for r in rows if r["default_holds"]]
    w("## Verdict\n")
    w(f"- Tuned picks passing the held-out bar (100+ test trades, avg R > 0, t >= 2, positive at 1.5x spread): "
      f"**{len(cands)}**" + (": " + ", ".join(f"{r['strategy']} {r['symbol']}" for r in cands) if cands else ""))
    w(f"- Untuned published rules holding up over the full history (100+ trades, avg > 0, t >= 2, positive at "
      f"1.5x spread, and positive on the newest 30%): **{len(holds)}**" +
      (": " + ", ".join(f"{r['strategy']} {r['symbol']}" for r in holds) if holds else ""))
    w("")
    w("## Held-out results (tuned pick)\n")
    w("| Strategy | Symbol | TF | Picked on older 70% | Tune n / avg R | Test period | Trades | Win % | Avg R | t | "
      "Total R | Max DD R | Buy R / Sell R | Stress avg R | Raw-account avg R | Gross avg R | Median variant avg R | Pass |")
    w("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in sorted(rows, key=lambda r: -r["test"]["t"]):
        t = r["test"]
        w(f"| {r['strategy']} | {r['symbol']} | {r['tf']} | {r['picked']} | {r['tune']['n']} / {f3(r['tune']['avg'])} | "
          f"{r['test_from']} to {r['test_to']} | {t['n']} | {t['win']} | {f3(t['avg'])} | {t['t']} | {t['total']} | "
          f"{t['dd']} | {r['buy_r']} / {r['sell_r']} | {f3(r['stress']['avg'])} | {f3(r['raw']['avg'])} | "
          f"{f3(r['gross']['avg'])} | "
          f"{f3(r['median_variant_test_avg'])} | {'YES' if r['candidate'] else 'no'} |")
    w("\n## Published default rule, no tuning\n")
    w("| Strategy | Symbol | Rule | Source | History | Trades | Avg R | t | Total R | Max DD R | Avg R at 1.5x spread | "
      "Newest-30% avg R / t | Holds |")
    w("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in sorted(rows, key=lambda r: -r["default_full"]["t"]):
        d, ds, dt = r["default_full"], r["default_full_stress"], r["default_test"]
        w(f"| {r['strategy']} | {r['symbol']} | {r['default']} | {r['source']} | {r['data_from']} to {r['test_to']} | "
          f"{d['n']} | {f3(d['avg'])} | {d['t']} | {d['total']} | {d['dd']} | {f3(ds['avg'])} | "
          f"{f3(dt['avg'])} / {dt['t']} | {'YES' if r['default_holds'] else 'no'} |")
    w("")
    with open(os.path.join(REPORTS, "strategy_lab.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()

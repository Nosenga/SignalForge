"""Adaptive engine study (Dec 25): should SignalForge learn per symbol which setup to trust?

Godfrey's idea: when a signal loses, review it, test the same moment with the other setups, and if one of
them would have won, put that setup first for this symbol next time. Tested here as a replay of history in
which every policy may only use trades that had CLOSED before the moment it decides (no look-ahead).

Read-only research on saved MT5 history (research_data/mt5_scan). No server, no MT5.
Trades: every one of the 9 setups on D1 / H4 / H1 / M15 for every symbol with history, live rules
(stop 2.5 ATR, TP 2R, 100-candle expiry, H4 trend filter below H4), walk-forward costs (spread x factor,
slippage, swap). A "strategy" below = setup + timeframe, ranked separately for each symbol.

Policies, fixed before looking at results:
  all        send every signal (the old WATCH_ALL behaviour)
  react      Godfrey's version: per symbol send only the top-priority strategy. When a SENT signal loses,
             look at the other strategies' signals on that symbol that opened while it was open and have
             closed by now; if one won, the best of them becomes the new top priority.
  react_any  same, but any loss (sent or not) of the top strategy triggers the review
  rank30     per symbol, send a signal only if its strategy has the best average R of the symbol's
             strategies over each one's last 30 closed trades, and that average is above 0
  pos30      send a signal if its own strategy averaged above 0 over its last 30 closed trades
  pos100     same over the last 100 closed trades
Judged on the newest half of each symbol's history (the older half is warm-up for the learners), after costs.

python adaptive_study.py [budget_seconds]  -> reports/adaptive_study.md  (trade cache: reports/adaptive_parts)
"""
import bisect
import json
import os
import sys
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

import numpy as np

import strategy_lab as L
import symbol_scan as S
import target_study as T
import walkforward_live as W
import walkforward_all as WA
from scale_out_study import candles
from strategies import ema_trend

TFS = ["1d", "4h", "1h", "15min"]
PARTS = os.path.join(L.REPORTS, "adaptive_parts")
POLICIES = ["all", "react", "react_any", "rank30", "pos30", "pos100"]


def build(sym, digits, cm, specs):
    sf, slip, swap, est = WA.costs(sym, cm, specs)
    if swap:
        L.SWAP[sym] = swap
    h1floor = S._floor(sym, "1h")
    h4 = S.load(sym, "4h", h1floor)
    if sym == "XAUUSD":
        h4 = h4[h4["time"] >= T.H4_START].reset_index(drop=True)
    trend_at = ema_trend.trend_lookup(candles(h4), 14400)
    out = []
    for interval in TFS:
        if interval == "1d":
            df = WA.daily_from_h1(S.load(sym, "1h", h1floor))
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
        names = WA.names_for(interval)
        ta = trend_at if interval not in ("1d", "4h") else (lambda t: None)
        if interval == "1d":
            sig = W.signals(digits, "4h", df, ta, set(n.replace("_D1", "_H4") for n in names))
            sig = [(i, sd, d, n.replace("_H4", "_D1")) for i, sd, d, n in sig]
        else:
            sig = W.signals(digits, interval, df, ta, set(names))
        half = (sym, interval) in W.SCALE_OUT
        for i, side, dist, name in sig:
            m = W.manage(B, i, side, dist, half, sf, slip)
            if m is None:
                continue
            r, t_out = m
            t_in = int(B.t[i + 1])
            r -= L.swap_cost(B, side, t_in, int(t_out), B.o[i + 1]) / dist
            out.append((t_in, int(t_out), name, int(side), float(r)))
    out.sort()
    return dict(sym=sym, est=est, trades=out)


# ------------------------------------------------------------------ policies (one symbol at a time)
def replay(trades, policy):
    """trades sorted by entry. Returns list of (t_in, r) that the policy would have sent."""
    sent = []
    closed = defaultdict(deque)          # strategy -> recent closed R (only known once closed)
    pending = []                         # (t_out, idx) of all trades not yet closed, for learning
    top = None
    sent_flag = [False] * len(trades)
    k = 0
    tins = [x[0] for x in trades]
    means30 = {}
    order = sorted(range(len(trades)), key=lambda j: trades[j][1])   # by exit time
    ex = 0

    def learn_until(t):
        nonlocal ex, top
        while ex < len(order) and trades[order[ex]][1] <= t:
            j = order[ex]
            ex += 1
            t_in, t_out, name, side, r = trades[j]
            q = closed[name]
            q.append(r)
            if len(q) > 100:
                q.popleft()
            if len(q) >= 30:
                means30[name] = float(np.mean(list(q)[-30:]))
            if policy in ("react", "react_any") and r <= 0 and name == top and (sent_flag[j] or policy == "react_any"):
                # review: other strategies that opened while this one was open and have closed by now
                best, best_r = None, 0.0
                for t2_in, t2_out, n2, s2, r2 in trades[bisect.bisect_left(tins, t_in):]:
                    if t2_in > t_out:
                        break
                    if n2 != name and t2_in >= t_in and t2_out <= t_out and r2 > best_r:
                        best, best_r = n2, r2
                if best:
                    top = best

    for j, (t_in, t_out, name, side, r) in enumerate(trades):
        learn_until(t_in)
        take = False
        if policy == "all":
            take = True
        elif policy in ("react", "react_any"):
            if top is None:
                top = name
            take = name == top
        elif policy in ("pos30", "pos100"):
            n = 30 if policy == "pos30" else 100
            q = list(closed[name])[-n:]
            take = len(q) >= n and np.mean(q) > 0
        elif policy == "rank30":
            take = name in means30 and means30[name] > 0 and means30[name] == max(means30.values())
        if take:
            sent_flag[j] = True
            sent.append((t_in, r))
    return sent


def stats(rs):
    r = np.array(rs, float)
    n = len(r)
    if n < 2:
        return dict(n=n, avg=float(r.mean()) if n else 0.0, t=0.0, total=float(r.sum()), win=0.0)
    se = r.std(ddof=1) / np.sqrt(n)
    return dict(n=n, avg=float(r.mean()), t=float(r.mean() / se) if se else 0.0, total=float(r.sum()),
                win=float((r > 0.05).mean() * 100))


def main():
    t0 = time.time()
    budget = float(sys.argv[1]) if len(sys.argv) > 1 else 1e9
    cm = json.load(open(W.COSTS))["symbols"]
    cm = {k: v for k, v in cm.items() if v}
    specs = json.load(open(os.path.join(S.SCAN, "specs.json")))
    syms = dict(S.BASE)
    for k, v in specs.items():
        syms.setdefault(k, v["digits"])
    os.makedirs(PARTS, exist_ok=True)
    for sym, digits in syms.items():
        if not os.path.exists(S.path(sym, "4h")) or not os.path.exists(S.path(sym, "1h")):
            continue
        part = os.path.join(PARTS, f"{sym}.json")
        if os.path.exists(part):
            continue
        if time.time() - t0 > budget:
            print("budget used, run again", flush=True)
            return
        json.dump(build(sym, digits, cm, specs), open(part, "w"))
        print(sym, round(time.time() - t0), flush=True)
    rows = [json.load(open(os.path.join(PARTS, f))) for f in sorted(os.listdir(PARTS))]
    write(rows)


def write(rows):
    res = {p: [] for p in POLICIES}
    per_sym = []
    winners = defaultdict(int)
    for row in rows:
        tr = [tuple(x) for x in row["trades"]]
        if len(tr) < 200:
            continue
        cut = tr[0][0] + 0.5 * (tr[-1][0] - tr[0][0])
        line = {"sym": row["sym"]}
        for p in POLICIES:
            s = [r for t, r in replay(tr, p) if t >= cut]
            res[p] += s
            line[p] = stats(s)
        per_sym.append(line)
        # which strategy the slow ranking would trust at the end (information for a dashboard)
        best = max(POLICIES[1:], key=lambda p: line[p]["total"])
        winners[best] += 1
    out = ["# SignalForge adaptive engine study (full costs, newest half of history)\n",
           f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by `python adaptive_study.py`. Read-only. "
           f"{len(per_sym)} symbols, 9 setups x D1/H4/H1/M15. Method at the top of `adaptive_study.py`.\n",
           "## All symbols together\n", "| Policy | Signals sent | Avg R / signal | t | Total R | Win % | Symbols positive |",
           "|---|---|---|---|---|---|---|"]
    for p in POLICIES:
        s = stats(res[p])
        pos = sum(1 for x in per_sym if x[p]["n"] and x[p]["total"] > 0)
        out.append(f"| {p} | {s['n']} | {s['avg']:+.3f} | {s['t']:+.2f} | {s['total']:+.0f} | {s['win']:.0f} | {pos} of {len(per_sym)} |")
    out += ["\n## Per symbol (avg R per signal, signals in brackets)\n",
            "| Symbol | " + " | ".join(POLICIES) + " |", "|---|" + "---|" * len(POLICIES)]
    for x in sorted(per_sym, key=lambda x: -x["rank30"]["total"]):
        out.append(f"| {x['sym']} | " + " | ".join(f"{x[p]['avg']:+.2f} ({x[p]['n']})" for p in POLICIES) + " |")
    with open(os.path.join(L.REPORTS, "adaptive_study.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    json.dump(per_sym, open(os.path.join(L.REPORTS, "adaptive_study.json"), "w"))


if __name__ == "__main__":
    main()

"""ML filter ("meta-labeling") for SignalForge. Free and local: scikit-learn, no LLM, no paid API.

The strategies still decide WHEN and WHICH WAY. The model only answers, per signal,
"is this one likely to win?", and a signal it scores too low is not posted. It never
invents trades. Same method as ScalpForge's scalpforge/ml_filter.py.

    python fetch_mt5_history.py      # once, with a Python that has MetaTrader5 (see that file)
    python ml_filter.py              # train + held-out test; sends nothing, posts nothing

How it avoids fooling itself:
1. Every signal of the LIVE setups (ACTIVE_STRATEGIES: SL 2.5xATR or SMC structure stop,
   TP 2R, M15/H1 only with the H4 trend) on XAUUSD, EURUSD, USDJPY is replayed on MT5
   history using the real strategy code, with the real MT5 spread: BUY fills at the ask,
   SELL exits at the ask. Label = "won" (R > 0). A signal expires after SIGNAL_EXPIRY_BARS
   candles, like live tracking, and is closed at market.
2. Features use only candles up to the signal candle's close, and only OHLC (no volume or
   spread), because live SignalForge candles come from Twelve Data, which has neither.
3. Time split over all signals: train = oldest 50%, validation = next 20%, test = newest
   30%. A trade still open at a boundary is dropped (embargo), so no outcome leaks.
4. The score threshold is chosen on validation only. The test set is used once.
5. On test, the filtered signals are compared with the plain signals (no filter) and with
   1000 RANDOM filters that skip the same share. Every signal counts as its own trade,
   because SignalForge posts them all and you could take each one.

It PASSES only if, on test: 100+ trades, average R > 0, t >= 2, more total R than the plain
signals, better than 95% of random filters, and still positive with 1.5x spread.
Live, ml_score.py only SHOWS the model's score on each signal and tracks it (never blocks).

Output: reports/ml_filter.md, reports/ml_filter.json, ml_state/ml_filter.pkl
"""
import json
import os
import pickle
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from market_data.base import Candle
from strategies import ema_trend, smc

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "research_data", "mt5")
REPORTS_DIR = os.path.join(HERE, "reports")
MODEL_PATH = os.path.join(HERE, "ml_state", "ml_filter.pkl")

SYMBOLS = ["XAUUSD", "EURUSD", "USDJPY"]
DIGITS = {"XAUUSD": 2, "EURUSD": 5, "USDJPY": 3}
INTERVALS = {"4h": 14400, "1h": 3600, "15min": 900}
HTF = "4h"
SL_ATR, RR = 2.5, 2.0                       # config.py defaults
EXPIRY = 100                                # config.py signal_expiry_bars
ACTIVE = set(filter(None, os.getenv(
    "ML_ACTIVE", "EMA_Pullback_H4,EMA_Trend_H4,SMC_Sweep_H4,EMA_Trend_H1,EMA_Pullback_M15,SMC_Sweep_M15").split(",")))
WARMUP = 400
TRAIN, VALID = 0.50, 0.70
N_RANDOM = 1000
STRATS = sorted(ACTIVE)
STRAT_IDS = {n: i for i, n in enumerate(STRATS)}
SYM_IDS = {s: i for i, s in enumerate(SYMBOLS)}
TF_IDS = {"15min": 0, "1h": 1, "4h": 2}


# ------------------------------------------------------------------ data

def load(symbol, interval):
    df = pd.read_csv(os.path.join(DATA_DIR, f"{symbol}_{interval}.csv"))
    df["time"] = pd.to_datetime(df["time"], utc=True)
    return df.reset_index(drop=True)


def candles_of(df):
    return [Candle(t.to_pydatetime(), o, h, l, c) for t, o, h, l, c in
            zip(df["time"], df["open"], df["high"], df["low"], df["close"])]


# ------------------------------------------------------------------ features

def _ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def _atr(df, n=14):
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def _rsi(c, n):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)


def features(df: pd.DataFrame) -> pd.DataFrame:
    """One row per candle, from that candle's close and earlier only. OHLC only."""
    c, h, l, o = df["close"], df["high"], df["low"], df["open"]
    a, a100 = _atr(df), _atr(df, 100)
    e20, e50, e200 = _ema(c, 20), _ema(c, 50), _ema(c, 200)
    mid, sd = c.rolling(20).mean(), c.rolling(20).std()
    t = df["time"]
    f = pd.DataFrame({
        "atr_pct": a / c * 100,
        "atr_ratio": a / a100,
        "hour": t.dt.hour,
        "dow": t.dt.day_of_week,
        "trend_20_50": (e20 - e50) / a,
        "trend_50_200": (e50 - e200) / a,
        "dist_200": (c - e200) / a,
        "slope_50": (e50 - e50.shift(10)) / a,
        "rsi14": _rsi(c, 14),
        "rsi2": _rsi(c, 2),
        "ret1": (c - c.shift(1)) / a,
        "ret5": (c - c.shift(5)) / a,
        "ret20": (c - c.shift(20)) / a,
        "bb_pos": (c - mid) / (2 * sd),
        "bb_width": 4 * sd / a,
        "range_pos": (c - l.rolling(20).min()) / (h.rolling(20).max() - l.rolling(20).min()),
        "body": (c - o) / a,
        "upper_wick": (h - np.maximum(c, o)) / a,
        "lower_wick": (np.minimum(c, o) - l) / a,
    }, index=df.index)
    return f.replace([np.inf, -np.inf], np.nan)


def signal_features(f_row: dict, symbol, interval, strategy, side, entry, sl, atr_now) -> dict:
    """Features of one signal = candle features made side-relative, plus what the signal is."""
    sign = 1 if side == "BUY" else -1
    row = dict(f_row)
    for k in ("trend_20_50", "trend_50_200", "dist_200", "slope_50", "ret1", "ret5", "ret20", "bb_pos", "body"):
        row[k] = row[k] * sign                       # "with the trade" is positive for BUY and SELL
    row["rsi14"] = 50 + (row["rsi14"] - 50) * sign
    row["rsi2"] = 50 + (row["rsi2"] - 50) * sign
    row["range_pos"] = row["range_pos"] if sign > 0 else 1 - row["range_pos"]
    row.update(strat_id=STRAT_IDS[strategy], sym_id=SYM_IDS[symbol], tf_id=TF_IDS[interval],
               side=sign, sl_atr=abs(entry - sl) / atr_now if atr_now else np.nan)
    return row


FEATURES = ["atr_pct", "atr_ratio", "hour", "dow", "trend_20_50", "trend_50_200", "dist_200", "slope_50",
            "rsi14", "rsi2", "ret1", "ret5", "ret20", "bb_pos", "bb_width", "range_pos", "body",
            "upper_wick", "lower_wick", "strat_id", "sym_id", "tf_id", "side", "sl_atr"]


# ------------------------------------------------------------------ outcomes

def outcome(df, i, side, entry, sl, tp, spread_mult=1.0):
    """Replay one signal with spread. Bars are bid prices; ask = bid + spread.
    BUY fills at the ask and exits on the bid; SELL fills at the bid and exits on the ask.
    Both SL and TP in one candle counts as a loss. Returns (R, exit index) or None if the
    data ends before the trade is decided."""
    sp = df["spread"].to_numpy() * spread_mult
    hi, lo, cl = df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy()
    risk = abs(entry - sl)
    if risk <= 0:
        return None
    if side == "BUY":
        fill = entry + sp[i]
        for j in range(i + 1, min(i + 1 + EXPIRY, len(df))):
            if lo[j] <= sl:
                return (sl - fill) / risk, j
            if hi[j] >= tp:
                return (tp - fill) / risk, j
        j = i + EXPIRY
        return ((cl[j] - fill) / risk, j) if j < len(df) else None
    fill = entry
    for j in range(i + 1, min(i + 1 + EXPIRY, len(df))):
        if hi[j] + sp[j] >= sl:
            return (fill - sl) / risk, j
        if lo[j] + sp[j] <= tp:
            return (fill - tp) / risk, j
    j = i + EXPIRY
    return ((fill - cl[j] - sp[j]) / risk, j) if j < len(df) else None


# ------------------------------------------------------------------ signals

def build_signals(data):
    """Every live-setup signal in the history, with features and outcomes (normal and 1.5x spread)."""
    rows = []
    for sym in SYMBOLS:
        h4 = candles_of(data[(sym, HTF)])
        trend_at = ema_trend.trend_lookup(h4, INTERVALS[HTF])
        for interval, secs in INTERVALS.items():
            df = data[(sym, interval)]
            cs = candles_of(df)
            ind = ema_trend.compute(cs)
            feats = features(df).to_dict("records")
            smc_sigs, _ = smc.scan(cs, ind, DIGITS[sym], start=WARMUP)
            step = pd.Timedelta(seconds=secs)
            for i in range(WARMUP, len(cs) - 1):
                found = []
                ev = ema_trend.evaluate_at(cs, DIGITS[sym], i, ind)
                if ev.side:
                    found.append((ev, ema_trend.strategy_name(ev.setup, interval)))
                if i in smc_sigs:
                    found.append((smc_sigs[i], smc.strategy_name(interval)))
                for ev, name in found:
                    if name not in ACTIVE:
                        continue
                    close_t = cs[i].time + step.to_pytimedelta()
                    if interval != HTF and trend_at(close_t) != ("up" if ev.side == "BUY" else "down"):
                        continue
                    res = outcome(df, i, ev.side, ev.entry, ev.sl, ev.tp)
                    res15 = outcome(df, i, ev.side, ev.entry, ev.sl, ev.tp, 1.5)
                    if res is None or res15 is None:
                        continue
                    row = signal_features(feats[i], sym, interval, name, ev.side, ev.entry, ev.sl,
                                          ind["atr"][i])
                    row.update(symbol=sym, interval=interval, strategy=name, time=pd.Timestamp(close_t),
                               exit_time=df["time"].iloc[res[1]] + step, r=res[0], r_stress=res15[0],
                               won=int(res[0] > 0))
                    rows.append(row)
        print(f"  {sym}: {sum(1 for r in rows if r['symbol'] == sym)} signals")
    return pd.DataFrame(rows).sort_values("time").reset_index(drop=True)


# ------------------------------------------------------------------ model + stats

def make_model():
    from sklearn.ensemble import HistGradientBoostingClassifier
    return HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200,
                                          min_samples_leaf=80, l2_regularization=1.0, random_state=7)


def stats(r: pd.Series) -> dict:
    r = pd.Series(r, dtype=float)
    n = len(r)
    if n == 0:
        return {"trades": 0, "win_pct": 0.0, "total_r": 0.0, "avg_r": 0.0, "t": 0.0, "max_dd_r": 0.0}
    eq = r.cumsum()
    sd = r.std(ddof=1) if n > 1 else 0.0
    return {"trades": n, "win_pct": round(float((r > 0).mean() * 100), 1), "total_r": round(float(r.sum()), 1),
            "avg_r": round(float(r.mean()), 3), "t": round(float(r.mean() / sd * np.sqrt(n)) if sd else 0.0, 2),
            "max_dd_r": round(float((eq.cummax() - eq).max()), 1)}


def main():
    t0 = time.time()
    data = {(s, i): load(s, i) for s in SYMBOLS for i in INTERVALS}
    for (s, i), df in data.items():
        print(f"{s} {i}: {len(df)} bars {df['time'].iloc[0]:%Y-%m-%d} -> {df['time'].iloc[-1]:%Y-%m-%d}")
    print("Building signals...")
    sig = build_signals(data)

    t1, t2 = sig["time"].quantile(TRAIN), sig["time"].quantile(VALID)
    tr = sig[(sig["exit_time"] < t1)].copy()
    va = sig[(sig["time"] >= t1) & (sig["exit_time"] < t2)].copy()
    te = sig[sig["time"] >= t2].copy()

    model = make_model().fit(tr[FEATURES], tr["won"])
    from sklearn.metrics import roc_auc_score
    for d in (tr, va, te):
        d["p"] = model.predict_proba(d[FEATURES])[:, 1]
    auc = {k: round(float(roc_auc_score(d["won"], d["p"])), 3) for k, d in (("train", tr), ("valid", va), ("test", te))}

    # threshold: best validation total R among quantiles keeping >= 15% of signals
    best_thr, best_r = 0.0, None
    for q in np.arange(0.0, 0.86, 0.05):
        thr = float(np.quantile(va["p"], q))
        tot = va.loc[va["p"] >= thr, "r"].sum()
        if best_r is None or tot > best_r:
            best_thr, best_r = thr, tot
    take_share = float((va["p"] >= best_thr).mean())

    keep = te["p"] >= best_thr
    st = {"plain": stats(te["r"]), "ml": stats(te.loc[keep, "r"]),
          "plain_stress": stats(te["r_stress"]), "ml_stress": stats(te.loc[keep, "r_stress"])}
    rng = np.random.default_rng(11)
    rvals = te["r"].to_numpy()
    rand_totals = np.array([rvals[rng.random(len(rvals)) < take_share].sum() for _ in range(N_RANDOM)])
    beats_random = float((rand_totals < st["ml"]["total_r"]).mean())
    passed = bool(st["ml"]["trades"] >= 100 and st["ml"]["avg_r"] > 0 and st["ml"]["t"] >= 2
                  and st["ml"]["total_r"] > st["plain"]["total_r"] and beats_random >= 0.95
                  and st["ml_stress"]["avg_r"] > 0)

    per_strategy = {}
    for name in STRATS:
        d = te[te["strategy"] == name]
        per_strategy[name] = {"plain": stats(d["r"]), "ml": stats(d.loc[d["p"] >= best_thr, "r"])}
    per_symbol = {}
    for sym in SYMBOLS:
        d = te[te["symbol"] == sym]
        per_symbol[sym] = {"plain": stats(d["r"]), "ml": stats(d.loc[d["p"] >= best_thr, "r"])}

    summary = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "passed": passed, "threshold": best_thr, "take_share_valid": round(take_share, 3),
        "take_share_test": round(float(keep.mean()), 3),
        "auc": auc, "signals": {"all": len(sig), "train": len(tr), "valid": len(va), "test": len(te)},
        "periods": {"train": f"{sig['time'].min():%Y-%m-%d} to {t1:%Y-%m-%d}",
                    "valid": f"{t1:%Y-%m-%d} to {t2:%Y-%m-%d}",
                    "test": f"{t2:%Y-%m-%d} to {sig['time'].max():%Y-%m-%d}"},
        "test": st, "per_strategy": per_strategy, "per_symbol": per_symbol,
        "beats_random_share": round(beats_random, 3),
        "random_median_total_r": round(float(np.median(rand_totals)), 1),
        "random_p95_total_r": round(float(np.quantile(rand_totals, 0.95)), 1),
        "base_win_rate": {"train": round(float(tr["won"].mean()), 3), "test": round(float(te["won"].mean()), 3)},
        "settings": {"sl_atr": SL_ATR, "rr": RR, "expiry_bars": EXPIRY, "htf": HTF, "active": STRATS},
        "features": FEATURES, "data": "MT5 (HFM demo) bid candles with real spread",
    }
    os.makedirs(REPORTS_DIR, exist_ok=True)
    with open(os.path.join(REPORTS_DIR, "ml_filter.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, default=str)
    # The model is always saved with its verdict; the live engine refuses one that did not pass.
    os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)
    fit_on = pd.concat([tr, va])
    final = make_model().fit(fit_on[FEATURES], fit_on["won"])
    with open(MODEL_PATH, "wb") as f:
        pickle.dump({"model": final, "threshold": best_thr, "features": FEATURES, "summary": summary,
                     # what ml_score.py needs to score live signals the same way
                     "strat_ids": STRAT_IDS, "sym_ids": SYM_IDS, "tf_ids": TF_IDS,
                     "bands": [float(np.quantile(va["p"], 1 / 3)), float(np.quantile(va["p"], 2 / 3))],
                     "base_win_rate": float(fit_on["won"].mean())}, f)
    write_report(summary, time.time() - t0)
    print(json.dumps({k: summary[k] for k in ("passed", "auc", "beats_random_share", "signals")}, default=str))
    for k, v in st.items():
        print(k, v)


def write_report(sm, secs):
    st = sm["test"]

    def row(label, x):
        return (f"| {label} | {x['trades']} | {x['win_pct']} | {x['total_r']:+.1f} | {x['avg_r']:+.3f} | "
                f"{x['t']} | {x['max_dd_r']} |")
    L = [
        "# SignalForge ML filter (held-out, real MT5 spread)", "",
        f"Generated {sm['generated']} in {secs / 60:.1f} min by `python ml_filter.py`. Free and local "
        "(scikit-learn). No LLM, no paid service, no Twelve Data credits.", "",
        f"A gradient-boosted classifier scores each signal of the live setups ({', '.join(sm['settings']['active'])}) "
        "on XAUUSD, EURUSD and USDJPY "
        "(MT5 history, real spread) and drops low scores. Train = oldest 50% of signals, validation = next 20% "
        "(threshold chosen here), test = newest 30%, used once. Trades open across a boundary are dropped.", "",
        f"## Verdict: {'PASSED' if sm['passed'] else 'DID NOT PASS'}", "",
        ("The filter beat the plain signals and random filters on held-out data. It can be switched on with "
         "ML_FILTER=true." if sm["passed"] else
         "The filter did not clear every bar on held-out data, so it never filters signals. ml_score.py still "
         "shows its score on each live signal as an unproven, advisory number and tracks it against real results "
         "(ML_SCORE=true, dashboard tab 'By ML score')."), "",
        f"- Periods: train {sm['periods']['train']}, validation {sm['periods']['valid']}, "
        f"**test {sm['periods']['test']}**",
        f"- Prediction quality (AUC, 0.5 = coin flip): train {sm['auc']['train']}, validation "
        f"{sm['auc']['valid']}, **test {sm['auc']['test']}**",
        f"- Signals: train {sm['signals']['train']}, validation {sm['signals']['valid']}, test {sm['signals']['test']}",
        f"- Threshold keeps about {sm['take_share_valid']:.0%} of signals on validation "
        f"({sm['take_share_test']:.0%} on test)",
        f"- Random filters skipping the same share: median {sm['random_median_total_r']:+.1f}R, 95th percentile "
        f"{sm['random_p95_total_r']:+.1f}R; the model beat **{sm['beats_random_share']:.0%}** of them", "",
        "## Held-out test, all live setups", "",
        "| Signals | Trades | Win % | Total R | Avg R | t | Max DD R |", "|---|---|---|---|---|---|---|",
        row("Plain (no filter)", st["plain"]), row("With ML filter", st["ml"]),
        row("Plain, 1.5x spread", st["plain_stress"]), row("ML, 1.5x spread", st["ml_stress"]), "",
        "## Per setup (held-out)", "",
        "| Setup | Plain trades | Plain avg R | Plain total R | ML trades | ML avg R | ML total R |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, d in sm["per_strategy"].items():
        L.append(f"| {name} | {d['plain']['trades']} | {d['plain']['avg_r']:+.3f} | {d['plain']['total_r']:+.1f} | "
                 f"{d['ml']['trades']} | {d['ml']['avg_r']:+.3f} | {d['ml']['total_r']:+.1f} |")
    L += ["", "## Per symbol (held-out)", "",
          "| Symbol | Plain trades | Plain avg R | ML trades | ML avg R | ML t |", "|---|---|---|---|---|---|"]
    for sym, d in sm["per_symbol"].items():
        L.append(f"| {sym} | {d['plain']['trades']} | {d['plain']['avg_r']:+.3f} | {d['ml']['trades']} | "
                 f"{d['ml']['avg_r']:+.3f} | {d['ml']['t']} |")
    L += ["", "Pass bar: 100+ test trades, average R > 0, t >= 2, more total R than the plain signals, better "
          "than 95% of random filters, and still positive with 1.5x spread.", "",
          "Notes: every signal counts as its own trade (SignalForge posts them all). MT5 H4 candles start at "
          "broker-server midnight, not UTC midnight like Twelve Data's, so H4 signals here are close to but not "
          "identical with the live ones. The live setups were picked on Twelve Data history that overlaps this "
          "test window, so the plain numbers may flatter the plain signals.", ""]
    with open(os.path.join(REPORTS_DIR, "ml_filter.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L))


# ------------------------------------------------------------------ live use

def load_live_model():
    """The saved model, only if it passed its held-out test. None otherwise."""
    if not os.path.exists(MODEL_PATH):
        return None
    with open(MODEL_PATH, "rb") as f:
        m = pickle.load(f)
    return m if m.get("summary", {}).get("passed") else None


if __name__ == "__main__":
    main()

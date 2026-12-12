# SignalForge ML filter (held-out, real MT5 spread)

Generated 2026-12-12T10:52:19+00:00 in 0.2 min by `python ml_filter.py`. Free and local (scikit-learn). No LLM, no paid service, no Twelve Data credits.

A gradient-boosted classifier scores each signal of the live setups (EMA_Pullback_H4, EMA_Trend_H1, EMA_Trend_H4, SMC_Sweep_H4) on XAUUSD, EURUSD and USDJPY (MT5 history, real spread) and drops low scores. Train = oldest 50% of signals, validation = next 20% (threshold chosen here), test = newest 30%, used once. Trades open across a boundary are dropped.

## Verdict: DID NOT PASS

The filter did not clear every bar on held-out data, so it stays OFF. ML_FILTER=true is refused while the saved model has this verdict.

- Periods: train 2009-06-26 to 2021-09-23, validation 2021-09-23 to 2023-10-18, **test 2023-10-18 to 2026-12-10**
- Prediction quality (AUC, 0.5 = coin flip): train 0.826, validation 0.496, **test 0.501**
- Signals: train 1883, validation 751, test 1133
- Threshold keeps about 95% of signals on validation (95% on test)
- Random filters skipping the same share: median +74.0R, 95th percentile +90.4R; the model beat **3%** of them

## Held-out test, all live setups

| Signals | Trades | Win % | Total R | Avg R | t | Max DD R |
|---|---|---|---|---|---|---|
| Plain (no filter) | 1133 | 36.5 | +77.8 | +0.069 | 1.6 | 43.6 |
| With ML filter | 1075 | 35.9 | +54.8 | +0.051 | 1.16 | 39.3 |
| Plain, 1.5x spread | 1133 | 36.0 | +44.9 | +0.040 | 0.93 | 45.4 |
| ML, 1.5x spread | 1075 | 35.3 | +22.7 | +0.021 | 0.48 | 43.4 |

## Per setup (held-out)

| Setup | Plain trades | Plain avg R | Plain total R | ML trades | ML avg R | ML total R |
|---|---|---|---|---|---|---|
| EMA_Pullback_H4 | 499 | +0.105 | +52.1 | 474 | +0.094 | +44.6 |
| EMA_Trend_H1 | 413 | +0.027 | +11.1 | 391 | +0.011 | +4.1 |
| EMA_Trend_H4 | 180 | +0.053 | +9.5 | 170 | +0.009 | +1.6 |
| SMC_Sweep_H4 | 41 | +0.125 | +5.1 | 40 | +0.112 | +4.5 |

## Per symbol (held-out)

| Symbol | Plain trades | Plain avg R | ML trades | ML avg R | ML t |
|---|---|---|---|---|---|
| XAUUSD | 357 | +0.148 | 335 | +0.117 | 1.47 |
| EURUSD | 381 | -0.012 | 366 | -0.019 | -0.26 |
| USDJPY | 395 | +0.075 | 374 | +0.061 | 0.81 |

Pass bar: 100+ test trades, average R > 0, t >= 2, more total R than the plain signals, better than 95% of random filters, and still positive with 1.5x spread.

Notes: every signal counts as its own trade (SignalForge posts them all). MT5 H4 candles start at broker-server midnight, not UTC midnight like Twelve Data's, so H4 signals here are close to but not identical with the live ones. The live setups were picked on Twelve Data history that overlaps this test window, so the plain numbers may flatter the plain signals.

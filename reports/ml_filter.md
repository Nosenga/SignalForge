# SignalForge ML filter (held-out, real MT5 spread)

Generated 2026-12-14T14:29:30+00:00 in 0.2 min by `python ml_filter.py`. Free and local (scikit-learn). No LLM, no paid service, no Twelve Data credits.

A gradient-boosted classifier scores each signal of the live setups (EMA_Pullback_H4, EMA_Pullback_M15, EMA_Trend_H1, EMA_Trend_H4, SMC_Sweep_H4, SMC_Sweep_M15) on XAUUSD, EURUSD and USDJPY (MT5 history, real spread) and drops low scores. Train = oldest 50% of signals, validation = next 20% (threshold chosen here), test = newest 30%, used once. Trades open across a boundary are dropped.

## Verdict: DID NOT PASS

The filter did not clear every bar on held-out data, so it never filters signals. ml_score.py still shows its score on each live signal as an unproven, advisory number and tracks it against real results (ML_SCORE=true, dashboard tab 'By ML score').

- Periods: train 2009-06-26 to 2025-02-20, validation 2025-02-20 to 2025-11-22, **test 2025-11-22 to 2026-12-11**
- Prediction quality (AUC, 0.5 = coin flip): train 0.788, validation 0.499, **test 0.516**
- Signals: train 3443, validation 1376, test 2069
- Threshold keeps about 20% of signals on validation (17% on test)
- Random filters skipping the same share: median -69.6R, 95th percentile -27.1R; the model beat **64%** of them

## Held-out test, all live setups

| Signals | Trades | Win % | Total R | Avg R | t | Max DD R |
|---|---|---|---|---|---|---|
| Plain (no filter) | 2069 | 31.0 | -344.7 | -0.167 | -5.45 | 356.9 |
| With ML filter | 358 | 31.3 | -61.0 | -0.170 | -2.31 | 65.1 |
| Plain, 1.5x spread | 2069 | 30.1 | -493.0 | -0.238 | -7.81 | 503.3 |
| ML, 1.5x spread | 358 | 30.7 | -84.7 | -0.237 | -3.21 | 85.6 |

## Per setup (held-out)

| Setup | Plain trades | Plain avg R | Plain total R | ML trades | ML avg R | ML total R |
|---|---|---|---|---|---|---|
| EMA_Pullback_H4 | 176 | +0.120 | +21.2 | 47 | +0.439 | +20.6 |
| EMA_Pullback_M15 | 1533 | -0.226 | -346.4 | 231 | -0.333 | -76.9 |
| EMA_Trend_H1 | 160 | +0.027 | +4.3 | 47 | +0.155 | +7.3 |
| EMA_Trend_H4 | 60 | -0.013 | -0.8 | 15 | -0.221 | -3.3 |
| SMC_Sweep_H4 | 11 | -0.318 | -3.5 | 3 | -0.024 | -0.1 |
| SMC_Sweep_M15 | 129 | -0.150 | -19.4 | 15 | -0.577 | -8.7 |

## Per symbol (held-out)

| Symbol | Plain trades | Plain avg R | ML trades | ML avg R | ML t |
|---|---|---|---|---|---|
| XAUUSD | 684 | +0.016 | 120 | -0.041 | -0.32 |
| EURUSD | 653 | -0.170 | 80 | -0.202 | -1.31 |
| USDJPY | 732 | -0.335 | 158 | -0.253 | -2.3 |

Pass bar: 100+ test trades, average R > 0, t >= 2, more total R than the plain signals, better than 95% of random filters, and still positive with 1.5x spread.

Notes: every signal counts as its own trade (SignalForge posts them all). MT5 H4 candles start at broker-server midnight, not UTC midnight like Twelve Data's, so H4 signals here are close to but not identical with the live ones. The live setups were picked on Twelve Data history that overlaps this test window, so the plain numbers may flatter the plain signals.

# M5 study: SignalForge setups on 5-minute candles (held-out, real spread and swap)

Generated 2026-12-14 12:30 UTC by `python m5_study.py`. Read-only.

HFM MT5 M5 history, about 2025-07-23 to 2026-12-14; older 70% before about 2026-07-14, newest 30% after. Entry next bar open, stop 2.5 x ATR14, TP 2R, spread never below the last year's median, today's swap.

8 variants tested, so a pass needs **t >= 2.5** on the newest 30% (Bonferroni, one-sided 5%), 100+ trades, positive at 1.5x spread and positive on the older 70%.

| Symbol | Variant | Spread vs typical stop | Older 70%: trades / avg R | Newest 30%: trades | Win % | Avg R | t | Total R | Max DD R | Avg R at 1.5x spread | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| XAUUSD | EMA_Pullback_M5 | 3% | 1421 / +0.023 | 544 | 38.4 | +0.097 | 1.61 | 53.0 | 37.2 | +0.086 | no |
| XAUUSD | EMA_Trend_M5 | 3% | 441 / -0.023 | 176 | 40.9 | +0.145 | 1.36 | 25.5 | 15.8 | +0.140 | no |
| XAUUSD | SMC_Sweep_M5 | 3% | 116 / -0.134 | 52 | 28.8 | -0.157 | -0.85 | -8.2 | 8.2 | -0.154 | no |
| XAUUSD | Top-down (H4+H1+M15 agree) | 3% | 1380 / +0.040 | 515 | 37.5 | +0.080 | 1.3 | 41.4 | 32.1 | +0.076 | no |
| USDJPY | EMA_Pullback_M5 | 21% | 1307 / -0.341 | 453 | 27.2 | -0.446 | -6.93 | -202.1 | 209.6 | -0.571 | no |
| USDJPY | EMA_Trend_M5 | 21% | 449 / -0.317 | 171 | 29.2 | -0.399 | -3.89 | -68.2 | 76.5 | -0.540 | no |
| USDJPY | SMC_Sweep_M5 | 21% | 92 / -0.189 | 24 | 62.5 | +0.692 | 2.25 | 16.6 | 2.6 | +0.476 | no |
| USDJPY | Top-down (H4+H1+M15 agree) | 21% | 1294 / -0.412 | 392 | 26.8 | -0.522 | -7.45 | -204.7 | 217.0 | -0.657 | no |

"Spread vs typical stop" = the spread floor as a share of the median stop distance: every trade starts that much of 1R behind.

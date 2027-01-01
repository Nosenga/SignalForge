# Strategy study: new SignalForge setups (held-out, real spread and swap)

Generated 2026-12-14 14:37 UTC in 0.2 min by `python strategy_study.py`. Read-only.

Setups (rules in `strategies/extra.py`, fixed before this run): Donchian_Break, SR_Retest, Session_Break (below H4 only), RSI2_Dip, BB_Squeeze. HFM MT5 history. Entry next bar open, TP 2R, 100-bar expiry, spread never below the last year's median, today's swap. Below H4 the H4 trend must agree (live rule).

38 setup x symbol x timeframe combinations tested, so a pass needs **t >= 3.01** on the newest 30% (Bonferroni, one-sided 5%), plus 100+ trades, positive at 1.5x spread and positive on the older 70%. Promising = t >= 2 with the rest; not enough to go live.

**Passed: 1**: Donchian_Break_M15 on XAUUSD

| Symbol | Setup | Newest 30% from | Spread vs typical stop | Older 70%: trades / avg R | Newest 30%: trades | Win % | Avg R | t | Total R | Max DD R | Avg R at 1.5x spread | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| USDJPY | RSI2_Dip_H4 | 2023-03-01 | 2% | 633 / -0.075 | 296 | 36.5 | +0.027 | 0.33 | 8.0 | 48.5 | +0.020 | no |
| USDJPY | BB_Squeeze_H4 | 2023-03-01 | 3% | 81 / +0.112 | 30 | 36.7 | +0.060 | 0.22 | 1.8 | 5.2 | +0.049 | no |
| USDJPY | Donchian_Break_H4 | 2023-03-01 | 3% | 899 / -0.077 | 357 | 35.3 | -0.003 | -0.04 | -1.1 | 49.9 | -0.011 | no |
| USDJPY | SR_Retest_H4 | 2023-03-01 | 5% | 312 / -0.182 | 133 | 33.8 | -0.045 | -0.37 | -6.0 | 23.4 | -0.065 | no |
| USDJPY | BB_Squeeze_H1 | 2024-07-20 | 6% | 125 / -0.110 | 51 | 47.1 | +0.354 | 1.68 | 18.1 | 4.2 | +0.333 | no |
| USDJPY | Session_Break_H1 | 2024-07-20 | 5% | 418 / +0.013 | 167 | 40.7 | +0.084 | 0.79 | 14.1 | 10.9 | +0.068 | no |
| USDJPY | Donchian_Break_H1 | 2024-07-20 | 5% | 1225 / +0.060 | 531 | 36.2 | +0.018 | 0.29 | 9.3 | 45.8 | -0.000 | no |
| USDJPY | SR_Retest_H1 | 2024-07-20 | 11% | 441 / -0.058 | 202 | 34.7 | -0.046 | -0.46 | -9.3 | 39.1 | -0.088 | no |
| USDJPY | RSI2_Dip_H1 | 2024-07-20 | 5% | 1198 / -0.128 | 506 | 30.0 | -0.164 | -2.75 | -83.0 | 105.5 | -0.191 | no |
| USDJPY | Session_Break_M15 | 2026-05-06 | 4% | 118 / +0.026 | 50 | 36.0 | -0.069 | -0.47 | -3.4 | 7.3 | -0.099 | no |
| USDJPY | BB_Squeeze_M15 | 2026-05-06 | 12% | 103 / -0.347 | 41 | 22.0 | -0.514 | -2.67 | -21.1 | 23.8 | -0.591 | no |
| USDJPY | RSI2_Dip_M15 | 2026-05-06 | 9% | 868 / -0.083 | 403 | 31.0 | -0.278 | -4.13 | -112.1 | 122.7 | -0.366 | no |
| USDJPY | Donchian_Break_M15 | 2026-05-06 | 9% | 1045 / -0.071 | 431 | 29.7 | -0.270 | -4.18 | -116.2 | 119.0 | -0.345 | no |
| USDJPY | SR_Retest_M15 | 2026-05-06 | 20% | 347 / -0.144 | 154 | 26.6 | -0.520 | -4.78 | -80.0 | 79.0 | -0.668 | no |
| USDJPY | Session_Break_M5 | 2026-07-22 | 5% | 83 / +0.088 | 30 | 46.7 | +0.093 | 0.58 | 2.8 | 4.8 | +0.067 | no |
| USDJPY | BB_Squeeze_M5 | 2026-07-22 | 26% | 184 / -0.473 | 76 | 25.0 | -0.608 | -3.88 | -46.2 | 44.8 | -0.756 | no |
| USDJPY | SR_Retest_M5 | 2026-07-22 | 42% | 692 / -0.660 | 239 | 26.4 | -0.572 | -6.56 | -136.6 | 135.1 | -0.822 | no |
| USDJPY | Donchian_Break_M5 | 2026-07-22 | 20% | 2065 / -0.315 | 741 | 28.1 | -0.398 | -8.03 | -294.7 | 313.6 | -0.528 | no |
| USDJPY | RSI2_Dip_M5 | 2026-07-22 | 21% | 1794 / -0.323 | 633 | 27.5 | -0.419 | -8.03 | -265.0 | 274.0 | -0.552 | no |
| XAUUSD | Donchian_Break_H4 | 2024-04-12 | 1% | 550 / -0.146 | 256 | 46.5 | +0.309 | 3.38 | 79.1 | 23.7 | +0.306 | no |
| XAUUSD | RSI2_Dip_H4 | 2024-04-12 | 1% | 452 / -0.092 | 170 | 42.9 | +0.180 | 1.65 | 30.7 | 12.2 | +0.178 | no |
| XAUUSD | SR_Retest_H4 | 2024-04-12 | 3% | 228 / -0.043 | 75 | 41.3 | +0.205 | 1.2 | 15.4 | 9.2 | +0.200 | no |
| XAUUSD | BB_Squeeze_H4 | 2024-04-12 | 2% | 48 / -0.204 | 22 | 45.5 | +0.337 | 1.06 | 7.4 | 5.2 | +0.334 | no |
| XAUUSD | Donchian_Break_H1 | 2024-06-04 | 3% | 1114 / -0.048 | 607 | 44.5 | +0.273 | 4.56 | 165.5 | 32.4 | +0.267 | no |
| XAUUSD | Session_Break_H1 | 2024-06-04 | 3% | 461 / -0.021 | 195 | 45.1 | +0.258 | 2.52 | 50.3 | 10.3 | +0.253 | no |
| XAUUSD | SR_Retest_H1 | 2024-06-04 | 5% | 479 / -0.137 | 210 | 41.4 | +0.197 | 1.92 | 41.5 | 13.7 | +0.187 | no |
| XAUUSD | RSI2_Dip_H1 | 2024-06-04 | 3% | 1152 / -0.067 | 490 | 38.2 | +0.101 | 1.56 | 49.6 | 41.1 | +0.096 | no |
| XAUUSD | BB_Squeeze_H1 | 2024-06-04 | 3% | 132 / +0.002 | 56 | 41.1 | +0.197 | 0.99 | 11.0 | 8.1 | +0.191 | no |
| XAUUSD | Donchian_Break_M15 | 2026-04-25 | 2% | 1188 / +0.122 | 525 | 42.9 | +0.263 | 4.09 | 138.1 | 23.8 | +0.262 | PASS |
| XAUUSD | Session_Break_M15 | 2026-04-25 | 1% | 116 / +0.001 | 52 | 57.7 | +0.317 | 2.18 | 16.5 | 2.0 | +0.315 | no |
| XAUUSD | SR_Retest_M15 | 2026-04-25 | 4% | 434 / -0.059 | 207 | 35.3 | +0.031 | 0.3 | 6.4 | 18.0 | +0.028 | no |
| XAUUSD | RSI2_Dip_M15 | 2026-04-25 | 2% | 958 / +0.072 | 404 | 34.4 | +0.016 | 0.23 | 6.4 | 29.0 | +0.014 | no |
| XAUUSD | BB_Squeeze_M15 | 2026-04-25 | 2% | 103 / +0.048 | 50 | 32.0 | -0.033 | -0.17 | -1.7 | 14.7 | -0.035 | no |
| XAUUSD | Session_Break_M5 | 2026-07-14 | 1% | 84 / -0.006 | 34 | 55.9 | +0.222 | 1.41 | 7.6 | 2.0 | +0.220 | no |
| XAUUSD | Donchian_Break_M5 | 2026-07-14 | 3% | 2263 / +0.048 | 899 | 37.4 | +0.062 | 1.3 | 55.7 | 46.6 | +0.051 | no |
| XAUUSD | BB_Squeeze_M5 | 2026-07-14 | 4% | 185 / -0.144 | 70 | 31.4 | -0.068 | -0.41 | -4.8 | 18.6 | -0.073 | no |
| XAUUSD | SR_Retest_M5 | 2026-07-14 | 6% | 822 / -0.070 | 364 | 32.7 | -0.032 | -0.43 | -11.5 | 37.5 | -0.047 | no |
| XAUUSD | RSI2_Dip_M5 | 2026-07-14 | 3% | 1762 / +0.020 | 730 | 33.6 | -0.070 | -1.36 | -51.4 | 107.2 | -0.081 | no |

"Spread vs typical stop" = the spread floor as a share of the median stop distance: every trade starts that much of 1R behind. Win = R > +0.05.

## Sanity checks: Donchian_Break_M15 on XAUUSD

| | Older 70%: trades / avg R | Newest 30%: trades / avg R |
|---|---|---|
| BUY only | 1068 / +0.168 | 84 / +0.077 |
| SELL only | 120 / -0.288 | 441 / +0.298 |
| The setup | 1188 / +0.122 | 525 / +0.263 |
| Random entries with the H4 trend, same stop (20 draws): mean / best | +0.050 / +0.110 | +0.114 / +0.206 |

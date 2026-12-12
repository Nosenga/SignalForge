# Strategy lab: published strategies on HFM MT5 data (held-out, real spread and swap)

Generated 2026-12-12 11:10 UTC in 0.1 min by `python strategy_lab.py`. Read-only: no orders, no signals posted, no paid data.

Method and costs are described at the top of `strategy_lab.py`. In short: entries at the next bar's open, BUY at the ask and SELL out at the ask, spread never below the last year's median (XAUUSD 0.34, EURUSD 0.00016, USDJPY 0.022, BTCUSD 59.898), today's HFM swaps charged every rollover, stop first when a bar touches both levels. Variants are picked on the older 70% of each history and judged once on the newest 30%. **Stress** = 1.5x spread. **Raw-account** = 0.5x spread, a rough stand-in for a raw spread + commission account such as HFM Zero. **Gross** = no spread, no swap, the ceiling no account can beat. **Default** = the published rule, fixed in advance, so its full-history result has no tuning in it.

204 variants were tested over 25 strategy/symbol pairs, so a few t-stats near 2 are expected by luck alone.

## Verdict

- Tuned picks passing the held-out bar (100+ test trades, avg R > 0, t >= 2, positive at 1.5x spread): **0**
- Untuned published rules holding up over the full history (100+ trades, avg > 0, t >= 2, positive at 1.5x spread, and positive on the newest 30%): **1**: tsmom BTCUSD

## Held-out results (tuned pick)

| Strategy | Symbol | TF | Picked on older 70% | Tune n / avg R | Test period | Trades | Win % | Avg R | t | Total R | Max DD R | Buy R / Sell R | Stress avg R | Raw-account avg R | Gross avg R | Median variant avg R | Pass |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| gold_overnight_long | XAUUSD | 1H | E=23, X=8, k=1.0 | 1511 / +0.005 | 2024-06-06 to 2026-12-11 | 648 | 52.9 | +0.025 | 1.71 | 16.4 | 7.2 | 16.4 / 0.0 | +0.022 | +0.028 | +0.031 | +0.017 | no |
| tsmom | USDJPY | 1D | L=252, k=3.0 | 175 / -0.006 | 2020-08-28 to 2026-12-09 | 75 | 54.7 | +0.178 | 1.46 | 13.4 | 5.9 | 18.9 / -5.5 | +0.175 | +0.182 | +0.231 | +0.088 | no |
| asian_breakout | XAUUSD | 1H | W=13, slmode=opposite, rr=2.0 | 1278 / -0.030 | 2024-06-06 to 2026-12-11 | 471 | 51.2 | +0.063 | 1.42 | 29.6 | 18.7 | 27.5 / 2.1 | +0.054 | +0.077 | +0.093 | +0.024 | no |
| ma_trend | USDJPY | 1D | mode=x20_100_long | 32 / +0.325 | 2020-08-28 to 2026-12-09 | 8 | 62.5 | +2.558 | 1.33 | 20.5 | 1.5 | 20.5 / 0.0 | +2.554 | +2.562 | +2.566 | +0.568 | no |
| asian_breakout | USDJPY | 1H | W=13, slmode=opposite, rr=2.0 | 1237 / +0.002 | 2024-07-22 to 2026-12-11 | 517 | 48.4 | +0.040 | 0.95 | 20.4 | 14.7 | 25.0 / -4.6 | +0.019 | +0.059 | +0.085 | -0.048 | no |
| ma_trend | BTCUSD | 1D | mode=sma50_long | 59 / +1.387 | 2024-03-04 to 2026-12-10 | 30 | 16.7 | +0.201 | 0.93 | 6.0 | 1.8 | 6.0 / 0.0 | +0.197 | +0.205 | +0.247 | -0.197 | no |
| ma_trend | XAUUSD | 1D | mode=sma50_ls | 240 / -0.129 | 2021-07-23 to 2026-12-09 | 75 | 20.0 | +0.151 | 0.91 | 11.3 | 4.6 | 14.8 / -3.5 | +0.149 | +0.153 | +0.291 | +1.459 | no |
| turtle | BTCUSD | 1D | N=55, M=20 | 29 / +2.946 | 2024-03-04 to 2026-12-10 | 13 | 46.2 | +0.370 | 0.77 | 4.8 | 1.1 | 5.2 / -0.4 | +0.365 | +0.375 | +0.465 | +0.085 | no |
| tsmom | XAUUSD | 1D | L=126, k=5.0 | 156 / -0.070 | 2021-07-23 to 2026-12-09 | 64 | 53.1 | +0.041 | 0.49 | 2.6 | 5.6 | 4.0 / -1.4 | +0.040 | +0.042 | +0.140 | +0.035 | no |
| tsmom | EURUSD | 1D | L=63, k=3.0 | 184 / +0.046 | 2020-08-28 to 2026-12-09 | 75 | 48.0 | +0.042 | 0.39 | 3.2 | 6.1 | -2.5 / 5.6 | +0.039 | +0.045 | +0.082 | -0.046 | no |
| rsi2 | EURUSD | 1D | T=5, k=2.0 | 83 / -0.014 | 2020-08-28 to 2026-12-09 | 36 | 66.7 | +0.014 | 0.17 | 0.5 | 3.4 | -1.6 / 2.1 | +0.009 | +0.020 | +0.042 | -0.006 | no |
| asian_breakout | EURUSD | 1H | W=13, slmode=opposite, rr=2.0 | 1345 / +0.026 | 2024-07-22 to 2026-12-11 | 559 | 44.2 | +0.004 | 0.08 | 2.1 | 30.9 | -3.4 / 5.5 | -0.033 | +0.046 | +0.089 | -0.194 | no |
| turtle | USDJPY | 1D | N=55, M=10 | 73 / -0.199 | 2020-08-28 to 2026-12-09 | 33 | 39.4 | -0.014 | -0.04 | -0.4 | 9.6 | 5.4 / -5.8 | -0.018 | -0.009 | +0.065 | -0.010 | no |
| rsi2 | USDJPY | 1D | T=5, k=2.0 | 100 / +0.067 | 2020-08-28 to 2026-12-09 | 33 | 60.6 | -0.011 | -0.09 | -0.4 | 3.9 | -1.4 / 1.1 | -0.016 | -0.006 | +0.019 | -0.015 | no |
| rsi2 | BTCUSD | 1D | T=10, k=2.0 | 125 / -0.065 | 2024-03-04 to 2026-12-10 | 56 | 64.3 | -0.022 | -0.28 | -1.2 | 4.5 | 2.4 / -3.7 | -0.027 | -0.016 | -0.003 | +0.005 | no |
| tsmom | BTCUSD | 1D | L=252, k=3.0 | 77 / +0.379 | 2024-03-04 to 2026-12-10 | 32 | 40.6 | -0.066 | -0.31 | -2.1 | 4.8 | -0.6 / -1.5 | -0.069 | -0.063 | -0.000 | -0.069 | no |
| turtle | XAUUSD | 1D | N=55, M=10 | 60 / -0.178 | 2021-07-23 to 2026-12-09 | 27 | 25.9 | -0.154 | -0.53 | -4.2 | 7.7 | 1.4 / -5.6 | -0.157 | -0.152 | +0.113 | +0.105 | no |
| ma_trend | EURUSD | 1D | mode=x20_100_ls | 48 / +0.276 | 2020-08-28 to 2026-12-09 | 22 | 13.6 | -0.249 | -0.6 | -5.5 | 11.5 | -6.5 / 1.0 | -0.252 | -0.245 | -0.116 | -0.176 | no |
| rsi2 | XAUUSD | 1D | T=10, k=3.0 | 140 / -0.046 | 2021-07-23 to 2026-12-09 | 50 | 60.0 | -0.037 | -0.61 | -1.9 | 5.1 | 0.2 / -2.1 | -0.039 | -0.035 | -0.003 | -0.015 | no |
| gold_day_short | XAUUSD | 1H | E=8, X=19, k=1.0 | 1468 / -0.016 | 2024-06-06 to 2026-12-11 | 634 | 46.8 | -0.013 | -0.64 | -8.2 | 24.1 | 0.0 / -8.2 | -0.016 | -0.010 | -0.007 | -0.014 | no |
| eurusd_europe_short | EURUSD | 1H | E=6, X=12, k=1.0 | 1444 / -0.005 | 2024-07-22 to 2026-12-11 | 621 | 49.9 | -0.009 | -0.66 | -5.7 | 10.5 | 0.0 / -5.7 | -0.021 | +0.003 | +0.014 | -0.019 | no |
| usdjpy_us_short | USDJPY | 1H | E=13, X=18, k=1.0 | 1437 / -0.036 | 2024-07-22 to 2026-12-11 | 621 | 41.9 | -0.017 | -1.04 | -10.3 | 17.1 | 0.0 / -10.3 | -0.026 | -0.007 | +0.002 | -0.037 | no |
| eurusd_us_long | EURUSD | 1H | E=12, X=18, k=1.0 | 1437 / -0.020 | 2024-07-22 to 2026-12-11 | 621 | 46.4 | -0.025 | -1.42 | -15.3 | 19.1 | -15.3 / 0.0 | -0.037 | -0.013 | -0.001 | -0.049 | no |
| usdjpy_tokyo_long | USDJPY | 1H | E=23, X=7, k=1.0 | 1443 / -0.016 | 2024-07-22 to 2026-12-11 | 618 | 47.9 | -0.028 | -1.94 | -17.5 | 19.5 | -17.5 / 0.0 | -0.038 | -0.019 | -0.010 | -0.046 | no |
| turtle | EURUSD | 1D | N=55, M=20 | 60 / +0.264 | 2020-08-28 to 2026-12-09 | 32 | 18.8 | -0.503 | -3.15 | -16.1 | 16.6 | -6.5 / -9.6 | -0.507 | -0.499 | -0.420 | -0.357 | no |

## Published default rule, no tuning

| Strategy | Symbol | Rule | Source | History | Trades | Avg R | t | Total R | Max DD R | Avg R at 1.5x spread | Newest-30% avg R / t | Holds |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tsmom | BTCUSD | L=252, k=5.0 | Moskowitz, Ooi & Pedersen 2012 | 2017-09-18 to 2026-12-10 | 110 | +0.197 | 2.28 | 21.6 | 4.4 | +0.190 | +0.012 / 0.08 | YES |
| ma_trend | BTCUSD | mode=sma50_long | Grayscale 2023 / classic MA rules | 2017-09-18 to 2026-12-10 | 90 | +1.025 | 1.88 | 92.2 | 4.9 | +1.009 | +0.201 / 0.93 | no |
| turtle | BTCUSD | N=20, M=10 | Turtle System 1/2 (Faith 2003) | 2017-09-18 to 2026-12-10 | 100 | +0.961 | 1.5 | 96.1 | 9.7 | +0.939 | -0.199 / -0.82 | no |
| gold_overnight_long | XAUUSD | E=23, X=7, k=1.0 | Blose, Gondhalekar & Kort 2014/2018 | 2018-07-26 to 2026-12-11 | 2159 | +0.008 | 1.22 | 17.5 | 7.9 | +0.001 | +0.027 / 1.92 | no |
| ma_trend | USDJPY | mode=sma50_long | Grayscale 2023 / classic MA rules | 2006-01-01 to 2026-12-09 | 219 | +0.109 | 1.08 | 23.9 | 11.1 | +0.104 | +0.268 / 1.44 | no |
| asian_breakout | EURUSD | W=11, slmode=opposite, rr=2.0 | YouTube/forum London breakout | 2018-12-24 to 2026-12-11 | 1827 | +0.023 | 0.79 | 41.3 | 47.3 | -0.034 | +0.019 / 0.37 | no |
| asian_breakout | USDJPY | W=11, slmode=opposite, rr=2.0 | YouTube/forum London breakout | 2018-12-24 to 2026-12-11 | 1535 | +0.010 | 0.4 | 15.6 | 34.9 | -0.022 | +0.033 / 0.76 | no |
| rsi2 | USDJPY | T=10, k=3.0 | Connors & Alvarez 2008 | 2006-01-01 to 2026-12-09 | 237 | +0.007 | 0.23 | 1.6 | 4.2 | +0.003 | -0.019 / -0.31 | no |
| tsmom | USDJPY | L=252, k=5.0 | Moskowitz, Ooi & Pedersen 2012 | 2006-01-01 to 2026-12-09 | 251 | +0.007 | 0.19 | 1.9 | 10.6 | +0.005 | +0.066 / 0.8 | no |
| asian_breakout | XAUUSD | W=11, slmode=opposite, rr=2.0 | YouTube/forum London breakout | 2018-07-26 to 2026-12-11 | 1560 | -0.010 | -0.34 | -15.0 | 63.5 | -0.030 | +0.052 / 1.09 | no |
| ma_trend | XAUUSD | mode=sma50_long | Grayscale 2023 / classic MA rules | 2009-01-01 to 2026-12-09 | 158 | -0.047 | -0.53 | -7.4 | 25.1 | -0.050 | +0.390 / 1.23 | no |
| tsmom | EURUSD | L=252, k=5.0 | Moskowitz, Ooi & Pedersen 2012 | 2006-01-01 to 2026-12-09 | 251 | -0.027 | -0.69 | -6.7 | 12.4 | -0.029 | -0.044 / -0.64 | no |
| ma_trend | EURUSD | mode=sma50_long | Grayscale 2023 / classic MA rules | 2006-01-01 to 2026-12-09 | 201 | -0.046 | -0.95 | -9.2 | 19.2 | -0.049 | -0.104 / -1.03 | no |
| turtle | EURUSD | N=20, M=10 | Turtle System 1/2 (Faith 2003) | 2006-01-01 to 2026-12-09 | 185 | -0.100 | -1.07 | -18.4 | 31.5 | -0.103 | -0.247 / -2.32 | no |
| rsi2 | EURUSD | T=10, k=3.0 | Connors & Alvarez 2008 | 2006-01-01 to 2026-12-09 | 234 | -0.036 | -1.29 | -8.4 | 10.8 | -0.039 | -0.034 / -0.7 | no |
| tsmom | XAUUSD | L=252, k=5.0 | Moskowitz, Ooi & Pedersen 2012 | 2009-01-01 to 2026-12-09 | 215 | -0.061 | -1.31 | -13.1 | 25.6 | -0.062 | +0.022 / 0.27 | no |
| gold_day_short | XAUUSD | E=8, X=20, k=1.0 | Blose, Gondhalekar & Kort 2014/2018 | 2018-07-26 to 2026-12-11 | 1943 | -0.017 | -1.38 | -33.3 | 47.9 | -0.024 | -0.016 / -0.75 | no |
| rsi2 | XAUUSD | T=10, k=3.0 | Connors & Alvarez 2008 | 2009-01-01 to 2026-12-09 | 190 | -0.043 | -1.4 | -8.2 | 14.4 | -0.046 | -0.037 / -0.61 | no |
| turtle | XAUUSD | N=20, M=10 | Turtle System 1/2 (Faith 2003) | 2009-01-01 to 2026-12-09 | 150 | -0.193 | -1.63 | -29.0 | 44.1 | -0.198 | -0.059 / -0.25 | no |
| turtle | USDJPY | N=20, M=10 | Turtle System 1/2 (Faith 2003) | 2006-01-01 to 2026-12-09 | 186 | -0.209 | -1.67 | -38.9 | 48.7 | -0.215 | +0.060 / 0.22 | no |
| eurusd_europe_short | EURUSD | E=7, X=12, k=1.0 | Breedon & Ranaldo 2013 | 2018-12-24 to 2026-12-11 | 2065 | -0.013 | -1.74 | -27.0 | 32.9 | -0.025 | -0.009 / -0.72 | no |
| rsi2 | BTCUSD | T=10, k=3.0 | Connors & Alvarez 2008 | 2017-09-18 to 2026-12-10 | 167 | -0.066 | -1.89 | -11.1 | 10.3 | -0.076 | -0.056 / -0.88 | no |
| eurusd_us_long | EURUSD | E=13, X=19, k=1.0 | Breedon & Ranaldo 2013 | 2018-12-24 to 2026-12-11 | 2056 | -0.030 | -3.12 | -61.8 | 63.2 | -0.042 | -0.041 / -2.46 | no |
| usdjpy_us_short | USDJPY | E=13, X=19, k=1.0 | Breedon & Ranaldo 2013 | 2018-12-24 to 2026-12-11 | 2056 | -0.034 | -3.62 | -69.0 | 68.9 | -0.047 | -0.025 / -1.52 | no |
| usdjpy_tokyo_long | USDJPY | E=0, X=6, k=1.0 | Breedon & Ranaldo 2013 | 2018-12-24 to 2026-12-11 | 2064 | -0.030 | -4.24 | -61.5 | 62.7 | -0.043 | -0.035 / -2.71 | no |


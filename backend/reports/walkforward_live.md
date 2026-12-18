# SignalForge walk-forward audit of the live setups (full costs)

Generated 2026-12-18 16:55 UTC by `python walkforward_live.py`. Read-only; nothing was switched on or off.

Method and costs: see the top of `walkforward_live.py` (ScalpForge cost_model.json: real spread uplift, slippage on market fills, HFM swap, US summer time). The live rules have no settings to tune, so all 4 time windows are traded with the same fixed rules. Note: the setups were chosen after earlier tests on parts of this same history, so this is a robustness check, not a clean out-of-sample test.

**PASS** = 100+ trades, 95% CI above zero, positive in 3 of 4 windows, positive at 1.5x spread.

**Passed: 1 of 11**

| Symbol | Setup | Trades | Win % | Avg R | 95% CI | Total R | Windows + | Per window: avg R (trades) | 1.5x spread | No costs | Buys / Sells avg R | Pass |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| XAUUSD | EMA_Pullback_H4 (scale-out) | 443 | 53.0 | +0.019 | -0.085 to +0.122 | +8.3 | 3/4 | -0.37 (115) / +0.01 (104) / +0.15 (116) / +0.29 (108) | +0.010 | +0.049 | +0.05 (260) / -0.02 (183) |  |
| XAUUSD | EMA_Trend_H4 (scale-out) | 185 | 50.3 | -0.030 | -0.187 to +0.126 | -5.6 | 2/4 | -0.14 (57) / -0.24 (49) / +0.13 (35) / +0.21 (44) | -0.042 | +0.010 | +0.01 (94) / -0.07 (91) |  |
| XAUUSD | SMC_Sweep_H4 (scale-out) | 27 | 51.9 | +0.111 | -0.329 to +0.550 | +3.0 | 3/4 | -0.66 (4) / +0.57 (7) / +0.17 (9) / +0.02 (7) | +0.107 | +0.134 | +0.30 (14) / -0.10 (13) |  |
| XAUUSD | All 4H live (scale-out) | 655 | 52.2 | +0.009 | -0.076 to +0.093 | +5.7 | 2/4 | -0.30 (176) / -0.04 (160) / +0.15 (160) / +0.26 (159) | -0.001 | +0.042 | +0.05 (368) / -0.04 (287) |  |
| XAUUSD | EMA_Trend_H1 | 361 | 40.2 | +0.068 | -0.081 to +0.218 | +24.7 | 3/4 | -0.24 (91) / +0.10 (93) / +0.16 (85) / +0.27 (92) | +0.056 | +0.144 | +0.18 (204) / -0.08 (157) |  |
| XAUUSD | Donchian_Break_M15 | 1714 | 40.4 | +0.132 | +0.063 to +0.202 | +226.6 | 4/4 | +0.07 (420) / +0.04 (428) / +0.22 (426) / +0.19 (440) | +0.121 | +0.187 | +0.13 (1152) / +0.15 (562) | PASS |
| USDJPY | EMA_Pullback_H4 | 677 | 35.3 | -0.037 | -0.144 to +0.070 | -24.8 | 2/4 | -0.22 (177) / -0.21 (158) / +0.07 (168) / +0.21 (174) | -0.057 | +0.006 | +0.19 (403) / -0.37 (274) |  |
| USDJPY | EMA_Trend_H4 | 245 | 31.4 | -0.182 | -0.355 to -0.010 | -44.7 | 1/4 | -0.17 (62) / -0.32 (59) / +0.00 (66) / -0.27 (58) | -0.204 | -0.144 | +0.02 (124) / -0.39 (121) |  |
| USDJPY | SMC_Sweep_H4 | 51 | 35.3 | -0.026 | -0.419 to +0.367 | -1.3 | 2/4 | +0.51 (15) / -0.77 (10) / -0.66 (8) / +0.22 (18) | -0.038 | +0.001 | +0.19 (33) / -0.43 (18) |  |
| USDJPY | All 4H live | 973 | 34.3 | -0.073 | -0.161 to +0.016 | -70.8 | 2/4 | -0.16 (254) / -0.26 (227) / +0.03 (242) / +0.10 (250) | -0.093 | -0.032 | +0.15 (560) / -0.38 (413) |  |
| USDJPY | EMA_Trend_H1 | 330 | 37.0 | +0.025 | -0.128 to +0.178 | +8.2 | 2/4 | -0.23 (77) / -0.02 (74) / +0.26 (90) / +0.05 (89) | -0.005 | +0.083 | +0.09 (203) / -0.09 (127) |  |

Windows (start dates) per timeframe:

- XAUUSD 4H: 2018-01-22 | 2020-04-13 | 2022-07-03 | 2024-09-21 | 2026-12-11
- XAUUSD 1H: 2018-07-19 | 2020-08-24 | 2022-09-30 | 2024-11-05 | 2026-12-11
- XAUUSD 15MIN: 2024-11-05 | 2025-05-15 | 2025-11-23 | 2026-06-03 | 2026-12-11
- USDJPY 4H: 2014-05-06 | 2017-06-29 | 2020-08-23 | 2023-10-17 | 2026-12-11
- USDJPY 1H: 2018-12-18 | 2020-12-16 | 2022-12-15 | 2024-12-12 | 2026-12-11

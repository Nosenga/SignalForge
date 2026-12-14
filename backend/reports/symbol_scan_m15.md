# Symbol scan: SignalForge M15 setups on other HFM symbols (held-out, real spread and swap)

Generated 2026-12-12 14:00 UTC by `python symbol_scan.py m15`. Read-only.

Setups: M15 = EMA_Pullback, SMC_Sweep with the H4 trend filter (switched off live). M15 history is short (about 15 months for new symbols), so the newest 30% is only about 4-5 months. Current exit (TP 2R). Spread never below the last year's median; today's HFM swap.

17 new symbols x 1 timeframe(s) tested, so the bar for a real candidate is **t >= 2.75** on the newest 30% (Bonferroni, one-sided 5%), plus 100+ trades, positive at 1.5x spread and positive on the older 70%. Promising = t >= 2 with the rest.

| Symbol | TF | Median spread | Older 70%: trades / avg R | Newest 30% from | Trades | Win % | Avg R | t | Total R | Max DD R | Avg R at 1.5x spread | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| GER40 | 15MIN | 1.2 | 347 / -0.285 | 2026-07-01 | 156 | 35.9 | +0.032 | 0.28 | 5.0 | 20.8 | +0.018 | no |
| BTCUSD | 15MIN | 59.898 | 652 / +0.024 | 2026-07-10 | 318 | 37.1 | +0.020 | 0.25 | 6.4 | 65.5 | -0.049 | no |
| USA500 | 15MIN | 0.5 | 415 / -0.037 | 2026-07-27 | 164 | 36.6 | +0.019 | 0.18 | 3.2 | 20.8 | +0.008 | no |
| USA100 | 15MIN | 2.1 | 413 / +0.011 | 2026-07-27 | 156 | 35.9 | +0.013 | 0.11 | 2.0 | 40.9 | -0.012 | no |
| AUDJPY | 15MIN | 0.027 | 457 / -0.330 | 2026-08-03 | 177 | 36.7 | +0.005 | 0.05 | 0.9 | 29.4 | -0.101 | no |
| XAUUSD | 15MIN | 0.34 | 739 / +0.168 | 2026-04-25 | 336 | 33.0 | -0.017 | -0.23 | -5.8 | 53.6 | -0.019 | (current) |
| XAGUSD | 15MIN | 0.071 | 480 / -0.046 | 2026-07-27 | 178 | 33.1 | -0.033 | -0.31 | -5.8 | 50.7 | -0.107 | no |
| GBPJPY | 15MIN | 0.029 | 452 / -0.241 | 2026-08-03 | 137 | 34.3 | -0.076 | -0.64 | -10.4 | 23.7 | -0.195 | no |
| GBPUSD | 15MIN | 0.00019 | 352 / -0.258 | 2026-08-03 | 194 | 35.1 | -0.067 | -0.67 | -12.9 | 62.1 | -0.197 | no |
| EURUSD | 15MIN | 0.00016 | 667 / -0.262 | 2026-05-06 | 326 | 32.5 | -0.081 | -1.05 | -26.5 | 50.7 | -0.154 | (reference) |
| USDCAD | 15MIN | 0.0002 | 416 / +0.015 | 2026-08-03 | 219 | 35.2 | -0.098 | -1.06 | -21.6 | 39.0 | -0.188 | no |
| USA30 | 15MIN | 3.8 | 414 / +0.030 | 2026-07-27 | 150 | 31.3 | -0.127 | -1.14 | -19.1 | 27.2 | -0.137 | no |
| AUDUSD | 15MIN | 0.00016 | 452 / -0.229 | 2026-08-03 | 207 | 30.9 | -0.150 | -1.58 | -31.1 | 53.6 | -0.270 | no |
| USOIL | 15MIN | 0.11 | 402 / -0.143 | 2026-07-27 | 174 | 33.3 | -0.180 | -1.58 | -31.4 | 39.1 | -0.247 | no |
| NZDUSD | 15MIN | 0.0002 | 354 / -0.279 | 2026-08-03 | 201 | 29.4 | -0.198 | -2.1 | -39.9 | 52.6 | -0.303 | no |
| USDCHF | 15MIN | 0.00019 | 386 / -0.319 | 2026-08-03 | 215 | 34.4 | -0.223 | -2.4 | -48.0 | 46.8 | -0.318 | no |
| CADJPY | 15MIN | 0.032 | 409 / -0.245 | 2026-08-03 | 176 | 31.8 | -0.244 | -2.41 | -42.9 | 47.6 | -0.381 | no |
| EURGBP | 15MIN | 0.00015 | 400 / -0.427 | 2026-08-03 | 230 | 28.3 | -0.236 | -2.7 | -54.3 | 53.3 | -0.415 | no |
| EURJPY | 15MIN | 0.023 | 454 / -0.183 | 2026-08-03 | 161 | 24.8 | -0.335 | -3.25 | -54.0 | 59.7 | -0.376 | no |
| USDJPY | 15MIN | 0.022 | 710 / -0.153 | 2026-05-06 | 341 | 30.2 | -0.299 | -4.09 | -102.0 | 113.8 | -0.383 | (current) |

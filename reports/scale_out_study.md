# Scale-out exit on every SignalForge setup (held-out, real spread and swap)

Generated 2026-12-12 12:15 UTC by `python scale_out_study.py`. Read-only.

**Current** = TP at 2R, stop stays put. **Scale-out** = close half at 1R, stop on the rest to entry, rest to 2R. Same costs as `target_study.py`; M15/H1 signals need the H4 trend to agree. Win = R > +0.05.

Rule: scale-out is switched on for a SYMBOL:interval only if, with its live setups pooled, it beats the current exit on both the older 70% and the newest 30%, and is positive on the newest 30%.

## Decision per symbol and timeframe (live setups pooled)

| Symbol | TF | Newest 30% from | Trades | Current win % / avg R / t | Scale-out win % / avg R / t | Older 70%: current / scale-out avg R | Scale-out on? |
|---|---|---|---|---|---|---|---|
| XAUUSD | 4h | 2024-04-10 | 191 | 48.7 / +0.383 / 3.6 | 58.6 / +0.233 / 2.88 | -0.081 / -0.049 | no |
| XAUUSD | 1h | 2024-06-04 | 110 | 42.7 / +0.235 / 1.69 | 54.5 / +0.130 / 1.21 | +0.054 / +0.015 | no |
| XAUUSD | 15min | 2026-04-25 | 336 | 33.0 / -0.017 / -0.23 | 51.5 / +0.021 / 0.36 | +0.168 / +0.043 | no |
| EURUSD | 4h | 2023-03-01 | 293 | 33.1 / -0.059 / -0.72 | 46.8 / -0.092 / -1.48 | -0.074 / -0.015 | no |
| EURUSD | 1h | 2024-07-20 | 101 | 33.7 / -0.055 / -0.39 | 49.5 / -0.024 / -0.21 | -0.025 / -0.077 | no |
| EURUSD | 15min | 2026-05-06 | 326 | 32.5 / -0.081 / -1.05 | 44.2 / -0.126 / -2.09 | -0.262 / -0.202 | no |
| USDJPY | 4h | 2023-03-01 | 309 | 39.5 / +0.133 / 1.6 | 52.1 / +0.054 / 0.86 | -0.161 / -0.114 | no |
| USDJPY | 1h | 2024-07-20 | 109 | 40.4 / +0.142 / 1.02 | 52.3 / +0.086 / 0.78 | -0.016 / +0.009 | no |
| USDJPY | 15min | 2026-05-06 | 341 | 30.2 / -0.299 / -4.09 | 44.6 / -0.255 / -4.32 | -0.153 / -0.100 | no |

## Every setup

| Symbol | TF | Setup | Live? | Older 70%: n / current avg / scale-out avg | Newest 30%: n | Current win % / avg R | Scale-out win % / avg R | Scale-out at 1.5x spread |
|---|---|---|---|---|---|---|---|---|
| XAUUSD | 4h | EMA_Pullback_H4 | yes | 318 / -0.063 / -0.045 | 128 | 51.6 / +0.486 | 60.2 / +0.270 | +0.260 |
| XAUUSD | 4h | EMA_Trend_H4 | yes | 131 / -0.149 / -0.087 | 54 | 42.6 / +0.157 | 57.4 / +0.173 | +0.172 |
| XAUUSD | 4h | SMC_Sweep_H4 | yes | 18 / +0.108 / +0.163 | 9 | 44.4 / +0.279 | 44.4 / +0.057 | +0.056 |
| XAUUSD | 1h | EMA_Pullback_H1 | no | 827 / -0.071 / -0.022 | 368 | 38.3 / +0.109 | 51.9 / +0.079 | +0.074 |
| XAUUSD | 1h | EMA_Trend_H1 | yes | 251 / +0.054 / +0.015 | 110 | 42.7 / +0.235 | 54.5 / +0.130 | +0.112 |
| XAUUSD | 1h | SMC_Sweep_H1 | no | 50 / +0.127 / -0.027 | 18 | 22.2 / -0.277 | 50.0 / -0.092 | -0.097 |
| XAUUSD | 15min | EMA_Pullback_M15 | yes | 687 / +0.155 / +0.033 | 309 | 34.0 / +0.010 | 51.8 / +0.038 | +0.029 |
| XAUUSD | 15min | EMA_Trend_M15 | no | 213 / +0.021 / +0.002 | 91 | 40.7 / +0.203 | 57.1 / +0.193 | +0.198 |
| XAUUSD | 15min | SMC_Sweep_M15 | yes | 52 / +0.341 / +0.180 | 27 | 22.2 / -0.335 | 48.1 / -0.174 | -0.175 |
| EURUSD | 4h | EMA_Pullback_H4 | yes | 474 / -0.075 / +0.006 | 208 | 31.7 / -0.093 | 48.1 / -0.087 | -0.111 |
| EURUSD | 4h | EMA_Trend_H4 | yes | 182 / -0.061 / -0.064 | 68 | 38.2 / +0.072 | 42.6 / -0.113 | -0.130 |
| EURUSD | 4h | SMC_Sweep_H4 | yes | 31 / -0.137 / -0.049 | 17 | 29.4 / -0.159 | 47.1 / -0.066 | -0.071 |
| EURUSD | 1h | EMA_Pullback_H1 | no | 785 / -0.125 / -0.076 | 327 | 37.6 / +0.066 | 48.6 / +0.005 | -0.045 |
| EURUSD | 1h | EMA_Trend_H1 | yes | 245 / -0.025 / -0.077 | 101 | 33.7 / -0.055 | 49.5 / -0.024 | -0.036 |
| EURUSD | 1h | SMC_Sweep_H1 | no | 53 / +0.127 / -0.005 | 17 | 41.2 / +0.190 | 47.1 / +0.018 | -0.083 |
| EURUSD | 15min | EMA_Pullback_M15 | yes | 611 / -0.249 / -0.197 | 295 | 32.2 / -0.095 | 44.4 / -0.119 | -0.189 |
| EURUSD | 15min | EMA_Trend_M15 | no | 198 / -0.190 / -0.178 | 97 | 39.2 / +0.135 | 55.7 / +0.079 | +0.005 |
| EURUSD | 15min | SMC_Sweep_M15 | yes | 56 / -0.396 / -0.248 | 31 | 35.5 / +0.051 | 41.9 / -0.191 | -0.345 |
| USDJPY | 4h | EMA_Pullback_H4 | yes | 456 / -0.148 / -0.114 | 218 | 41.7 / +0.213 | 52.8 / +0.099 | +0.086 |
| USDJPY | 4h | EMA_Trend_H4 | yes | 174 / -0.205 / -0.137 | 71 | 32.4 / -0.110 | 50.7 / -0.079 | -0.099 |
| USDJPY | 4h | SMC_Sweep_H4 | yes | 31 / -0.111 / +0.016 | 20 | 40.0 / +0.121 | 50.0 / +0.041 | +0.032 |
| USDJPY | 1h | EMA_Pullback_H1 | no | 837 / -0.028 / -0.043 | 353 | 30.6 / -0.166 | 45.5 / -0.137 | -0.162 |
| USDJPY | 1h | EMA_Trend_H1 | yes | 221 / -0.016 / +0.009 | 109 | 40.4 / +0.142 | 52.3 / +0.086 | +0.069 |
| USDJPY | 1h | SMC_Sweep_H1 | no | 59 / +0.006 / +0.073 | 23 | 34.8 / -0.094 | 43.5 / -0.190 | -0.212 |
| USDJPY | 15min | EMA_Pullback_M15 | yes | 657 / -0.158 / -0.097 | 313 | 30.0 / -0.307 | 44.4 / -0.260 | -0.347 |
| USDJPY | 15min | EMA_Trend_M15 | no | 195 / -0.032 / -0.155 | 99 | 32.3 / -0.200 | 45.5 / -0.213 | -0.280 |
| USDJPY | 15min | SMC_Sweep_M15 | yes | 53 / -0.093 / -0.132 | 28 | 32.1 / -0.211 | 46.4 / -0.196 | -0.250 |

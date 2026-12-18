# Take-profit ladder study: 1R vs 2R vs 3R on the live setups (full costs)

Generated 2026-12-18 17:01 UTC by `python tp_ladder_study.py`. Whole history, same costs as walkforward_live.md (real spread uplift, slippage, swap). Each column = always exit the whole trade at that TP (or the stop / 100-candle expiry).

| Symbol | Setup | Trades | TP1 (1R): win % / avg R | TP2 (2R): win % / avg R | TP3 (3R): win % / avg R |
|---|---|---|---|---|---|
| XAUUSD | EMA_Pullback_H4 + EMA_Trend_H4 + SMC_Sweep_H4 (4H) | 655 | 53% / -0.024 | 39% / +0.025 | 32% / +0.024 |
| XAUUSD | EMA_Trend_H1 (1H) | 361 | 52% / -0.043 | 40% / +0.068 | 33% / +0.095 |
| XAUUSD | Donchian_Break_M15 (15MIN) | 1714 | 54% / +0.027 | 40% / +0.132 | 35% / +0.223 |
| USDJPY | EMA_Pullback_H4 + EMA_Trend_H4 + SMC_Sweep_H4 (4H) | 970 | 50% / -0.059 | 34% / -0.073 | 28% / -0.081 |
| USDJPY | EMA_Trend_H1 (1H) | 330 | 52% / -0.019 | 37% / +0.025 | 32% / +0.060 |

# SignalForge live signal review (25 Dec 2026)

Source: backend/lazytrader.db (read-only copy; server and MT5 not touched).
Closed signals: 242, from 10 to 22 Dec 2026 (about 2 weeks). 195 still open, not counted.
A WIN is +2R, a LOSS -1R, so you need about 34% wins just to break even.

## Overall
| Group | Closed | Wins | Win % | Avg R | Total R |
|---|---|---|---|---|---|
| All | 242 | 42 | 17% | -0.49 | -119.1 |
| Proven (gold Donchian M15 etc.) | 11 | 3 | 27% | -0.12 | -1.3 |
| Watch-only (WATCH_ALL: 47 symbols x 5 timeframes) | 231 | 39 | 17% | -0.51 | -117.8 |

## Symbols that won most often live (8+ closed)
| Symbol | Closed | Win % | Total R | Walk-forward on years of data (same setups) |
|---|---|---|---|---|
| GBPCAD | 12 | 50% | +6.0 | every setup loses: -0.43 to -0.59R a trade (M15), 0 of 29 combos positive |
| GBPJPY | 10 | 50% | +5.0 | -0.29 to -0.39R (M15) |
| XAGUSD | 8 | 50% | +4.0 | -0.05 to -0.10R (M15); best EMA_Trend_M15 +0.18R |
| EURJPY | 8 | 50% | +4.0 | -0.18 to -0.31R (M15) |
| XAUUSD | 20 | 30% | -2.8 | Donchian M15 +0.13R, passes 4 of 4 windows (only pass of 1,597) |

The live winners have 8-12 trades each; a 50% streak over 10 trades happens by luck about 1 time in 5 even for a losing setup, and years of data say these setups lose on those symbols.

## Worst live
CADCHF 1/20 (-17R), NZDCHF 0/15 (-15R), XRPUSD 0/11, BTCUSD 1/12, USDJPY 1/13, SOLUSD 0/9, CADJPY 1/10. All crypto: 1 win in 41.

By setup: every setup is negative live; least bad EMA_Pullback (-0.17R, 48 trades), worst MA_Cross (-0.81R) and SR_Retest (-0.77R).
By timeframe: M5 -0.31R (66), M15 -0.49R (132), H1 -0.79R (29), H4 -0.65R (13).

## Shortlist (walk-forward is the main evidence, live is too short)
Live (proven): Donchian_Break_M15:XAUUSD.
Watch-only, closest to passing in the walk-forward (positive average, not proven):
- XAUUSD: EMA_Pullback_H4 (+0.02R, 443), EMA_Trend_H1 (+0.07R, 361), Donchian_Break_D1 (+0.17R, 118)
- GBPUSD EMA_Trend_H1 (+0.12R, 369 trades, positive in 4 of 4 windows)
- HK50 SR_Retest_H1 (+0.22R, 141)
- USA100 EMA_Trend_H4 (+0.15R, 146, 3 of 4 windows)
- XAGUSD EMA_Trend_M15 (+0.18R, 174)
Drop: crypto, CHF crosses, CAD/NZD/AUD crosses, USDCNH, USDJPY, and WATCH_ALL.

# Signal engine (Twelve Data, H4 + H1 + M15)

## Setup
1. Get a free key at https://twelvedata.com/register
2. Add it to `.env` (see `.env.example` for all options):
   ```
   TWELVEDATA_API_KEY=your_key_here
   ```
3. Start the server from the project folder:
   ```
   .\venv\Scripts\python.exe -m uvicorn main:app --reload
   ```
4. Open http://127.0.0.1:8000/ for the dashboard (API docs at /docs).

The server scans XAUUSD and USDJPY (EURUSD is off by default since Dec 12, 2026: it lost money
in `reports/scale_out_study.md`; add it to `SIGNAL_SYMBOLS` to bring it back) once at startup and then about
90 seconds after every candle closes. "Scan now" on the dashboard runs it on demand (cached,
so it doesn't waste API credits). Usage: 3 symbols x (6 H4 + 24 H1 + 96 M15) = about 378 of the
free 800 calls/day. Each server restart costs up to 9 more.

## Gold (XAU/USD) on the free plan
If Twelve Data says XAU/USD needs a paid plan, the XAUUSD card shows that error. To use
OANDA for it instead, create a free OANDA practice account, generate an API token, and add:
```
FALLBACK_PROVIDER=oanda
OANDA_API_TOKEN=your_practice_token
```
To use OANDA for everything, set `DATA_PROVIDER=oanda`.

## Strategy (`strategies/ema_trend.py`)
Two setups, each on H1 and M15, saved as separate strategies you can switch on/off:
`EMA_Trend_H1`, `EMA_Pullback_H1`, `EMA_Trend_M15`, `EMA_Pullback_M15`.
- Cross BUY: EMA20 crosses above EMA50, close above EMA200, RSI14 > 50
- Pullback BUY: EMA20 > EMA50 > EMA200 already, the candle dips to touch EMA20 and closes
  back above it as a bullish candle, RSI14 > 50 (not repeated within 5 candles)
- SELL: mirror of both
- SL = 1.5 x ATR14 from entry, TP = 2 x SL distance. Entry = close of the signal candle.

## Strategy: smart money (`strategies/smc.py`)
`SMC_Sweep_H1` and `SMC_Sweep_M15`. Coded with fixed rules, so it won't match every SMC video:
1. Trend: only buys above EMA200, only sells below.
2. Swing high/low = 7-candle fractal, counted only after the 3 candles after it have closed.
3. Liquidity sweep: a candle wicks below the latest swing low but closes back above it.
4. Break of structure: within 20 candles, a close above the latest swing high.
5. Fair value gap: the latest 3-candle gap in that move (candle 1 high < candle 3 low).
6. Entry: within 15 candles, the first candle that dips into the gap and closes above its bottom.
7. SL: 0.25 x ATR beyond the sweep low (min 1 x ATR, skipped if it would be over 4 x ATR).
   TP: 2 x SL distance.
Sells are the exact mirror. It is selective, so expect fewer signals than the EMA setups.

## Past signals (backfill)
"Show past signals" on the dashboard (or `GET /api/backfill?days=21`) runs the strategy over
past candles and shows whether each signal would have hit TP or SL first, plus win rate and
net R per setup. These are historical "would-have" signals, never saved as live signals.
They ignore spread and slippage, and a candle that touches both SL and TP counts as a loss.
M15 history covers about 3 weeks, H1 about 3 months (max 90 days).

Signals are not guaranteed. Demo-test before trading real money.

## Endpoints added
- `POST /api/scan`: run a scan now
- `GET /api/backfill?days=21`: historical would-have signals with win/loss
- `GET /api/engine/status`: provider, API usage, last scan per symbol and timeframe, next scan time
- `GET /api/signals/verdict-stats`: closed signals grouped by insight verdict (is the verdict worth anything?)
- `GET /api/news`: high-impact events in the next 24h for the live symbols (ForexFactory, cached 1h)
- `GET /`: dashboard

## Tests
```
python -m unittest discover -s tests -v
```

## Backtest and current settings (Dec 10, 2026)
Data: Twelve Data history pulled with `GET /api/research/fetch-history` (9 credits) into
`research_data/`: H4 Feb 2024 to Dec 2026, H1 May to Dec 2026, M15 Oct 19 to Dec 10 2026.
Results include an estimated spread (XAU 0.35, EURUSD 1.2 pips, USDJPY 1.5 pips).

Bug found: Twelve Data returns weekend candles that MetaTrader doesn't have. On gold they
are almost flat, which shrank ATR (stops far too tight) and created fake signals. Weekend
candles are now dropped (`SKIP_WEEKEND_BARS=true`).

| Setup (all 3 pairs)   | Before: n, win%, net R      | After: n, win%, net R | Live? |
|-----------------------|-----------------------------|-----------------------|-------|
| EMA_Trend_M15         | 188, 28%, -65               | 59, 34%, -3           | off   |
| EMA_Pullback_M15      | 460, 30%, -122              | 198, 43%, +46         | on    |
| SMC_Sweep_M15         | 24, 42%, +4                 | 16, 44%, +4           | on    |
| EMA_Trend_H1          | 173, 31%, -24               | 78, 39%, +10          | on    |
| EMA_Pullback_H1       | 458, 27%, -129              | 231, 34%, -5          | off   |
| SMC_Sweep_H1          | 22, 32%, -2                 | 13, 31%, -2           | off   |
| EMA_Trend_H4          | (new)                       | 149, 38%, +17         | on    |
| EMA_Pullback_H4       | (new)                       | 381, 39%, +61         | on    |
| SMC_Sweep_H4          | (new)                       | 26, 38%, +4           | on    |

"After" = weekend candles dropped, SL 2.5 x ATR (was 1.5), RR 2, and M15/H1 signals only
when the H4 trend agrees (H4 close and EMA50 on the same side of EMA200).
Wider stops and the H4 filter were picked on the first 60% of each data set and still
helped on the last 40%. A London/NY session filter did not help consistently, so it's not used.

Caveats: deciding which setups are live used all the data, so expect live results to be
worse than the table. M15 and SMC have small samples (7 weeks; 16 to 26 trades). Even
the live set had losing months (e.g. Mar, Apr and Jul 2026). Treat this as a starting
point and keep checking the backfill.

## Telegram alerts (free)
1. In Telegram, open **@BotFather**, send `/newbot`, and pick a name. BotFather replies with a token.
2. Add it to `.env`: `TELEGRAM_BOT_TOKEN=123456:ABC...`
3. Open a chat with your new bot and send it any message (e.g. "hi").
4. Restart the server and open http://127.0.0.1:8000/api/telegram/chats. Copy your `chat_id`
   into `.env`: `TELEGRAM_CHAT_ID=123456789`
5. Restart, then click **Send test alert** on the dashboard (Live results panel).

You get a message for every new live signal (side, entry, SL, TP, setup, candle time in UTC+2)
and, with `TELEGRAM_NOTIFY_RESULTS=true`, another when it hits TP, SL or expires.
Telegram bots are free. Keep the token secret: it lives only in `.env`, which is gitignored.

## Bitcoin buy alert (free, no key, `btc_alert.py`)
Telegram message when a BTCUSDT (Binance) 4-hour candle closes above the last 55 candles' high while the daily
close is above its 50-day average. Stop 2 x ATR(14), target 3R, close after 10 days, no weekend signals, one trade
at a time. Also messages the stop, target or 10-day exit. Never places orders. UNPROVEN: buys made +0.44R a trade
in 2018-2026 after costs (149 trades, 41% wins), +0.38R since 2023, but buys-only was picked after seeing results.
SignalForge must be running at the candle close (02:00, 06:00, 10:00, 14:00, 18:00, 22:00 SAST); a signal more than
30 minutes old is reported as missed. `/pause` stops it too. Off switch: `BTC_ALERT=false` in `.env`.

## Automatic results
After every scan, open (PENDING) live signals are checked against the candles that were just
fetched, so this costs no extra API calls:
- **WIN**: TP touched first (+R = TP distance / SL distance, normally +2R)
- **LOSS**: SL touched first, or both in the same candle (-1R)
- **EXPIRED**: neither within `SIGNAL_EXPIRY_BARS` candles (100 = about 17 days on H4,
  4 days on H1, 1 day on M15); R is taken at that candle's close
The **Live results** panel shows win rate and net R per setup from these real signals.
"Mark closed" is still there for signals you closed yourself; those aren't counted.
Results use mid prices from the data provider, so your broker's fills and spread will differ a bit.

## Scale-out exit: half at TP1, stop to entry, rest to TP2
Gold H4 signals now carry two targets (from `reports/target_study.md`):
- **TP1** = 1R: close half, then move the stop on the other half to your entry price.
- **TP2** = the normal TP (2R): close the rest.

The Telegram alert lists both, and a separate "🎯 TP1 hit" message tells you when to close half
and move the stop (sent even if result messages are off). Results are scored the same way:
TP2 = **+1.5R**, TP1 then back to entry = **+0.5R** (a WIN), SL before TP1 = -1R. The stop moves
to entry from the candle after the one that reached TP1. Signals saved before this change keep
their single TP.

Settings (`.env`):
- `SCALE_OUT=XAUUSD:4h`: where it applies (comma-separated `SYMBOL:interval`, `all`, or blank = off)
- `SCALE_OUT_R=1.0`: TP1 distance in R
- `SCALE_OUT_FRACTION=0.5`: share closed at TP1

Why: in the study it won 59% of trades on 2024-2026 data (+0.23R per trade) against 49% for the
plain 2R target (+0.38R). It earns less per trade than the plain target but wins more often. On
true H4 data the gold setups lost a little in 2018 to early 2024 with every exit, so use a demo first.


## News guard (free, no key)
`news.py` reads ForexFactory's free weekly calendar (`nfs.faireconomy.media/ff_calendar_thisweek.json`),
at most once an hour, and keeps a copy in `news_cache.json` (gitignored).
For each new signal it looks at high-impact events for the symbol's currencies:
XAUUSD -> USD, USDJPY -> USD and JPY.

- `NEWS_GUARD=hold` (default): if an event falls between `NEWS_AFTER_MINUTES` (30) before the signal
  candle closed and `NEWS_BEFORE_MINUTES` (60) after it, the signal is saved as **HELD**. Telegram
  says "held back, do not enter", the dashboard shows it under "Held back (news)", and it is never
  tracked as WIN or LOSS.
- `NEWS_GUARD=flag`: the signal goes out as normal with a news warning.
- `NEWS_GUARD=off`: no calendar checks.
- Events within `NEWS_LOOKAHEAD_HOURS` (12) after the signal are mentioned as a heads-up either way.
- If the feed is down or rate-limited, signals still go out, with a note to check the calendar yourself.

## Plain-English "why" (free LLM, optional)
Each new signal gets a short explanation in Telegram and on the dashboard. Without a key it is
built from the strategy's own numbers. With a free key, an LLM writes it instead. The LLM only
explains: the strategy has already chosen the trade and its levels, and nothing it says can change,
block or approve a signal. Replies that read like a trade call ("don't take this") are thrown away.
If the provider is down, slow, rate-limited or the daily cap (`LLM_MAX_CALLS_PER_DAY`, 40) is used,
the rule-based text is used.

Free Gemini key (no card):
1. Go to https://aistudio.google.com/apikey and sign in with a Google account.
2. Click **Create API key** (accept the terms; let it create a project if it asks). Don't set up billing.
3. Copy the key and put it in `.env` only:
   ```
   LLM_PROVIDER=gemini
   LLM_API_KEY=your-key-here
   ```
4. Restart the server. The dashboard header shows "Explanations: gemini".

Alternatives, also free without a card: Groq (https://console.groq.com/keys, `LLM_PROVIDER=groq`)
or OpenRouter (https://openrouter.ai/keys, `LLM_PROVIDER=openrouter`, `:free` models).
`LLM_MODEL` overrides the default model if a provider retires one.

## Insight verdict (advisory)
Every new signal gets a verdict, **Supportive**, **Mixed** or **Cautious**, from `insight.py`. Each check
scores +1, 0 or -1:
- **Timeframes**: do the H4, H1 and M15 trends agree with the signal?
- **Other setups**: did another strategy fire on the same symbol, and which way?
- **News**: high-impact news inside the window counts against.
- **Funds (COT)**: CFTC's free weekly Commitments of Traders report (`positioning.py`). Are large
  speculators positioned the same way and adding? Gold uses gold futures; USDJPY uses yen futures
  (funds long yen = against a USDJPY BUY). A position in the top 10% of its one-year range counts
  against (crowded). Updated weekly, fetched at most every 12 hours, no account needed.
- **Retail crowd** (optional): Myfxbook's community outlook, read contrarian (most retail traders on
  your side = warning). Needs a free Myfxbook account (no card): put `MYFXBOOK_EMAIL` and
  `MYFXBOOK_PASSWORD` in `.env`, ideally with a password you use nowhere else.

Score 2 or more = Supportive, -1 or less = Cautious. The label is rule-based; the LLM only gets the
checks as context for its wording. The verdict is worked out after the signal is saved, so it can't
change, hold or block it. It is stored with each signal, and the Live results panel shows wins and
losses per verdict. Treat it as untested until Supportive clearly beats Cautious over 50+ signals each.
Trading "gurus" and tips are deliberately left out: their calls aren't tracked and can't be checked.

## MetaTrader 5 data and the M5 timeframe
`DATA_PROVIDER=mt5` reads candles straight from your MT5 terminal (`market_data/mt5.py`): free,
no daily limit, and the same HFM prices you trade. It is read-only (no orders, never shuts the
terminal down, so ScalpForge can share it). MT5 must be open and logged in, or set `MT5_LOGIN`,
`MT5_PASSWORD` and `MT5_SERVER` for auto-login. Candle times are converted from HFM server time
(UTC+2 winter, UTC+3 summer) with `MT5_SERVER_UTC_OFFSET_HOURS=auto`.
`FALLBACK_PROVIDER=twelvedata` takes over for H4/H1/M15 if MT5 is unreachable. M5 is never fetched
from Twelve Data: two symbols on M5 alone would use about 576 of the 800 free calls a day.

`SIGNAL_INTERVALS=4h,1h,15min,5min` adds M5 to the scan (every 5 minutes) and to the dashboard's
top-down view (H4 > H1 > M15 > M5, plus an "All aligned / Mixed" column). M5 setups use the H4
trend filter like M15 and H1.

**M5 signals are not live.** `reports/m5_study.md` (`python m5_study.py`) tested every M5 setup on
about 16 months of HFM M5 data with real spread, holding out the newest 30%. Nothing passed:
gold M5 was slightly positive but not significant (best t = 1.6, bar 2.5), and USDJPY M5 lost
heavily because the spread is about a fifth of a typical M5 stop. To make them live anyway, add
`EMA_Pullback_M5`, `EMA_Trend_M5` or `SMC_Sweep_M5` to `ACTIVE_STRATEGIES`.
Refresh the M5 history with `..\..\ScalpForge\.venv\Scripts\python.exe fetch_mt5_history.py 5min XAUUSD USDJPY`.

## ML score (advisory, free, local)
Every new live signal gets a score from a scikit-learn model (`ml_score.py`, trained by
`python ml_filter.py` on MT5 history with real spread): its estimated chance of winning and a
band, High / Mid / Low, compared with the other signals the model saw. It shows on the trade
cards, in the signal details and in Telegram ("🤖 ML score"). It never blocks, holds or changes
a signal. Switch it off with `ML_SCORE=false`.

Be honest about it: on the held-out year the model was no better than a coin flip (test AUC
0.52, `reports/ml_filter.md`). The dashboard tab "By ML score" (and `GET /api/signals/ml-stats`)
compares the predicted and actual win rate per band on real closed signals. Only take it
seriously if High clearly beats Low over 50+ closed signals each.
To retrain on fresh data: run `fetch_mt5_history.py` (see the file for which Python), then
`python ml_filter.py`. The engine picks up the new model file by itself.

## More setups (`strategies/extra.py`, added 2026-12-14)
Five extra setups, rules fixed before testing: `Donchian_Break` (20-candle breakout), `SR_Retest`
(broken swing high/low retested as support/resistance), `Session_Break` (Asian range 00:00-07:00 UTC
broken in the London morning, below H4 only), `RSI2_Dip` (RSI(2) dip in the EMA200 trend) and
`BB_Squeeze` (Bollinger squeeze breakout). Named like the others, e.g. `Donchian_Break_M15`.

`python strategy_study.py` -> `reports/strategy_study.md` tests all 38 setup x symbol x timeframe
combinations on HFM MT5 history with real spread and swap, newest 30% held out. Only
**Donchian_Break_M15 on XAUUSD** passed, so it is the only one switched on, for gold only:
`ACTIVE_STRATEGIES` now accepts `NAME:SYMBOL` (`Donchian_Break_M15:XAUUSD`). The others still
show in the backfill view for comparison.

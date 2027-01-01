# ⚡ SignalForge

**Part of the [TradeForge](https://github.com/Nosenga/TradeForge) family.** SignalForge is a self-hosted signal generator for manual traders. It scans XAUUSD and USDJPY around the clock (EURUSD is one setting away) and posts BUY/SELL signals with an entry, stop loss and take profit. You copy them into MetaTrader by hand.

![TradeForge family](https://img.shields.io/badge/family-TradeForge-blueviolet)
![Status](https://img.shields.io/badge/status-active-brightgreen)
![Python](https://img.shields.io/badge/python-3.14-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-teal)
![License](https://img.shields.io/badge/license-private-red)

> ⚠️ **Signals are not guaranteed.** They come from technical indicators, and past results don't predict future ones. Demo-trade first and only risk money you can afford to lose.

---

## 📋 Table of Contents

- [The TradeForge Family](#-the-tradeforge-family)
- [What is SignalForge?](#-what-is-signalforge)
- [Features](#-features)
- [Tech Stack](#️-tech-stack)
- [Architecture](#️-architecture)
- [Project Structure](#-project-structure)
- [Getting Started](#-getting-started)
- [Environment Variables](#-environment-variables)
- [API Endpoints](#-api-endpoints)
- [Trading Strategies](#-trading-strategies)
- [Backtest Results](#-backtest-results)
- [How the Scanner Works](#-how-the-scanner-works)
- [Roadmap](#️-roadmap)
- [Security Notes](#-security-notes)

---

## 🧩 The TradeForge Family

SignalForge is one of four projects in the **TradeForge** environment. Each lives in its own repo and runs on its own, but they share a look (the TradeForge theme), the same safety rule (paper, demo or testnet before any real money) and the same honesty rule (a win rate is only shown if a real backtest produced it). [TradeForge](https://github.com/Nosenga/TradeForge) is the umbrella platform and its README describes how they fit together.

| Project | Role | Markets | Stack | Local address | Status |
|---|---|---|---|---|---|
| [**TradeForge**](https://github.com/Nosenga/TradeForge) | Umbrella platform: bots, signals, backtesting, Learn | Forex, gold, BTC (MT5 or Twelve Data) | FastAPI + React + Supabase | API `:8001`, UI `:5173` | Paper and MT5 demo bots |
| [**SignalForge**](https://github.com/Nosenga/SignalForge) | Signals you copy into MetaTrader by hand | XAUUSD, EURUSD, USDJPY | FastAPI + SQLite | `:8000` | Live signals + Telegram alerts |
| [**ScalpForge**](https://github.com/Nosenga/ScalpForge) | Scalping bot for MT5 | Forex, gold, BTC (MT5 demo) | Python + MetaTrader5 | `:8765` | Watch-only: backtest found no edge |
| [**CryptoForge**](https://github.com/Nosenga/CryptoForge) | Binance Spot bot with exchange-side OCO | BTCUSDT, ETHUSDT | ASP.NET Core 8 + SQLite | `:5021` | Testnet validation, edge not proven |

📍 **You are here: SignalForge.** Every project has its own port, so all four can run at once on one PC.

---

## 🎯 What is SignalForge?

TradeForge, the umbrella platform, runs automated bots. SignalForge is its lighter sibling: it **only generates signals**, and **you** decide whether to take each trade in MetaTrader.

It:

- **Fetches** live candles from the Twelve Data API, with OANDA as a fallback
- **Scans** XAUUSD and USDJPY (EURUSD optional) on H4, H1 and M15 right after each candle closes
- **Generates** BUY/SELL signals with entry, stop loss and take profit (1:2 risk/reward)
- **Filters** M15 and H1 signals so they only fire in the direction of the H4 trend
- **Alerts** you on Telegram (free) the moment a new live signal fires
- **Tracks** every live signal automatically and marks it WIN, LOSS or EXPIRED
- **Backfills** past signals and shows which ones would have hit TP or SL
- **Stores** signals in SQLite and shows them on a simple dashboard
- **Still accepts** TradingView-style webhooks (the original backend)

Built so you can get trade ideas without staring at charts all day.

---

## ✨ Features

### 📊 Market Data
- **Twelve Data** as the main source (the free plan works for all 3 pairs, gold included)
- **OANDA v20** (free practice account) as an optional fallback for any symbol
- **Weekend candles removed**, since MetaTrader doesn't have them and they distort ATR
- **Free tier friendly**: about 378 of the 800 daily credits, with per-minute limiting and caching
- **No extra packages** for HTTP: uses the Python standard library

### 📈 Strategies
- **EMA Trend**: EMA20/EMA50 cross in the direction of EMA200, confirmed by RSI
- **EMA Pullback**: a dip to EMA20 inside an established trend, then a reclaim
- **SMC Sweep**: liquidity sweep, then break of structure, then a fair value gap retest
- **Higher-timeframe filter**: M15 and H1 trades only fire with the H4 trend
- **ATR-based risk**: SL = 2.5 × ATR14, TP = 2 × SL (SMC uses a structure-based stop)

### 🖥️ Dashboard
- **Market overview cards** per symbol and timeframe: trend, EMAs, RSI, ATR and SMC state
- **Signals table** with entry, SL, TP, strategy and a "Mark closed" button
- **Scan now** button (cached, so it doesn't waste credits)
- **Past signals (backfill)** with win rate and net R per setup, over the past 1 week to 3 months
- Times shown in your own time zone

### 🔔 Alerts & Live Results
- **Telegram bot alerts** for each new live signal: side, entry, SL, TP, setup and time
- **Result alerts** when a signal hits TP or SL, or expires
- **Automatic tracking** using candles already fetched (no extra API credits)
- **Live results panel** with win rate and net R per setup, from real signals only
- **Free**: Telegram bots cost nothing, and alerts switch off if no token is set

### 🧪 Research
- **History export**: `GET /api/research/fetch-history` saves up to 5,000 candles per symbol and timeframe to CSV (9 credits)
- **Offline tests**: 33 unit tests, no API key needed

---

## 🛠️ Tech Stack

| Technology | Purpose |
|------------|---------|
| **Python 3.14** | Core language |
| **FastAPI** | REST API + dashboard hosting |
| **SQLAlchemy + SQLite** | Signal storage |
| **pydantic-settings** | `.env` configuration |
| **Twelve Data API** | Primary market data |
| **OANDA v20 API** | Fallback market data (optional) |
| **Vanilla HTML/JS** | Dashboard (no build step) |
| **unittest** | Test suite |

---

## 🏗️ Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                DASHBOARD  (static/index.html)                │
│   Market cards | Signals table | Scan now | Past signals     │
└──────────────────────────────┬───────────────────────────────┘
                               │ HTTP (same origin)
                               ▼
┌──────────────────────────────────────────────────────────────┐
│                     FASTAPI BACKEND (main.py)                │
│                                                              │
│  ┌──────────────┐   ┌────────────────┐   ┌────────────────┐  │
│  │ Auto-scan    │──▶│ Signal Engine  │──▶│ Strategies     │  │
│  │ loop (after  │   │ cache, filters,│   │ EMA trend,     │  │
│  │ each close)  │   │ dedupe, store  │   │ pullback, SMC  │  │
│  └──────────────┘   └───────┬────────┘   └────────────────┘  │
│                             │                                │
│  ┌──────────────┐   ┌───────▼────────┐   ┌────────────────┐  │
│  │ Webhook      │   │ Market Data    │   │ Backfill       │  │
│  │ receiver     │   │ + rate limiter │   │ (would-have    │  │
│  │ (TradingView)│   │                │   │  signals)      │  │
│  └──────────────┘   └───────┬────────┘   └────────────────┘  │
└─────────────────────────────┼────────────────────────────────┘
                ┌─────────────┼──────────────┐
                ▼             ▼              ▼
          ┌──────────┐  ┌────────────┐  ┌──────────┐
          │  SQLite  │  │ Twelve Data│  │  OANDA   │
          │ signals  │  │  (primary) │  │(fallback)│
          └──────────┘  └────────────┘  └──────────┘
                               │
                               ▼
                 You → MetaTrader (manual entry)
```

---

## 📂 Project Structure

```
SignalForge/                   # local folder: signalforge
├── main.py                # FastAPI app, endpoints, auto-scan loop
├── config.py              # Settings from .env
├── database.py            # SQLAlchemy engine + session
├── models.py              # Strategy, Signal tables
├── schemas.py             # Pydantic request/response models
├── seed.py                # Creates the strategy rows
├── signal_engine.py       # Fetch → strategy → filter → store, tracking, backfill
├── notifier.py            # Telegram alerts
├── indicators.py          # EMA, RSI, ATR (Wilder)
├── market_data/
│   ├── base.py            # Candle, symbols, intervals, weekend filter
│   ├── twelvedata.py      # Twelve Data provider
│   ├── oanda.py           # OANDA v20 provider
│   ├── rate_limit.py      # Per-minute / per-day credit limiter
│   └── http.py            # Stdlib JSON-over-HTTPS helper
├── strategies/
│   ├── ema_trend.py       # EMA cross + pullback, HTF trend, outcomes
│   └── smc.py             # Sweep → BOS → FVG retest
├── static/
│   ├── index.html         # Dashboard page
│   ├── signalforge.css    # Its look, on top of tradeforge-theme.css
│   ├── signalforge.js     # Its behaviour
│   └── life.js            # Counters, candle clocks, live quotes
├── tests/
│   └── test_signal_engine.py
├── research_data/         # CSV history from /api/research/fetch-history
├── SIGNALS.md             # Strategy rules + backtest notes
├── requirements.txt
├── .env.example
├── .gitignore
├── start_signalforge.bat      # Starts SignalForge and opens the dashboard
├── start_signalforge.py       # The launcher behind it
└── README.md
```

---

## 🚀 Getting Started

### Prerequisites

- **Python 3.14+** (Windows)
- **Twelve Data API key**: free at https://twelvedata.com/register
- *(Optional)* an **OANDA practice account** token for the fallback

### Setup (Windows PowerShell)

```powershell
git clone https://github.com/Nosenga/SignalForge.git
cd SignalForge

# Create the virtual environment
python -m venv venv

# Install dependencies (no activation needed)
.\venv\Scripts\python.exe -m pip install -r requirements.txt

# Create your .env from the example, then add your key
copy .env.example .env
notepad .env

# (Optional) create the strategy rows
.\venv\Scripts\python.exe seed.py

# Start the server (port 8000)
.\venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000
```

After the first setup, one command starts SignalForge and opens the dashboard (or double-click the file):

```powershell
.\start_signalforge.bat
```

Press **Ctrl+C** to stop it. If it stops by itself, the window starts it again, and restarts it a few seconds after its code changes. The reason for a stop is in `logs/signalforge.log`.

> SignalForge uses whichever account is open in MetaTrader 5. The `MT5_LOGIN`, `MT5_PASSWORD` and `MT5_SERVER` settings are optional. If you fill them in, SignalForge switches MT5 to that account, which also affects TradeForge.

Open **http://127.0.0.1:8000/** for the dashboard and **http://127.0.0.1:8000/docs** for the interactive API docs.

> SignalForge keeps port 8000 so the rest of the family can run beside it: the TradeForge API uses 8001, ScalpForge 8765 and CryptoForge 5021.

> If PowerShell blocks `venv\Scripts\activate`, you don't need it: calling `.\venv\Scripts\python.exe` directly works the same.

### Run the tests

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

---

## 🔧 Environment Variables

### `.env`

**Market data**
```
TWELVEDATA_API_KEY=your_key_here
DATA_PROVIDER=twelvedata          # twelvedata | oanda
FALLBACK_PROVIDER=                # blank | oanda
OANDA_API_TOKEN=                  # only if using OANDA
OANDA_ENVIRONMENT=practice
```

**Scanner**
```
SIGNAL_SYMBOLS=XAUUSD,USDJPY      # add EURUSD to scan it too (off by default: lost money in testing)
SIGNAL_INTERVALS=4h,1h,15min
AUTO_SCAN=true
SCAN_DELAY_SECONDS=90             # wait after a candle closes
DEFAULT_LOT_SIZE=0.01
BACKFILL_DAYS=21
```

**Risk and filters**
```
SL_ATR_MULT=2.5
RISK_REWARD=2.0
SKIP_WEEKEND_BARS=true
HTF_FILTER=true
HTF_INTERVAL=4h
ACTIVE_STRATEGIES=EMA_Pullback_H4,EMA_Trend_H4,SMC_Sweep_H4,EMA_Trend_H1
```

**Telegram alerts (optional, free)**
```
TELEGRAM_BOT_TOKEN=               # from @BotFather
TELEGRAM_CHAT_ID=                 # see /api/telegram/chats
TELEGRAM_NOTIFY_RESULTS=true
DISPLAY_UTC_OFFSET_HOURS=2
SIGNAL_EXPIRY_BARS=100
```

**Original webhook backend**
```
WEBHOOK_SECRET=change_me_strong_random
DATABASE_URL=sqlite:///./lazytrader.db
CORS_ORIGINS=http://localhost:5173,http://localhost:3000
```

---

## 📡 API Endpoints

### Signals

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/signals?status=PENDING&strategy=EMA_Trend_H4` | List signals (latest 200) |
| POST | `/api/signals/{signal_id}/close` | Mark a signal closed |
| POST | `/api/scan` | Scan all symbols and timeframes now |
| GET | `/api/signals/stats` | Live results per setup (WIN / LOSS / EXPIRED, win rate, net R) |
| GET | `/api/backfill?days=21` | Past would-have signals with win/loss (nothing saved) |

### Engine & Strategies

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/engine/status` | Provider, credit usage, last scan per symbol/timeframe, next scan |
| GET | `/api/strategies` | List strategies |
| PUT | `/api/strategies/{strategy_id}/toggle` | Turn a strategy on/off |

### Telegram

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/telegram/test` | Send a test alert |
| GET | `/api/telegram/chats` | List chat ids that messaged your bot (setup helper) |

### Research & Webhooks

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/research/fetch-history?intervals=15min,1h,4h&bars=5000` | Save history to `research_data/*.csv` (~9 credits) |
| POST | `/webhook/{strategy_name}` | Receive a TradingView-style alert |
| GET | `/health` | Health check |
| GET | `/` | Dashboard |

Interactive docs: `http://127.0.0.1:8000/docs`

---

## 📈 Trading Strategies

Full rules are in [`SIGNALS.md`](SIGNALS.md). Sells mirror buys.

### 1. EMA Trend (`EMA_Trend_H4`, `_H1`, `_M15`)
- **Buy:** EMA20 crosses above EMA50, close above EMA200, RSI14 > 50
- **Live on:** H4, H1

### 2. EMA Pullback (`EMA_Pullback_H4`, `_H1`, `_M15`)
- **Buy:** EMA20 > EMA50 > EMA200, the candle dips to EMA20 and closes back above it as a bullish candle, RSI14 > 50. Not repeated within 5 candles.
- **Live on:** H4 (M15 off since Dec 14 2026: lost after spread)

### 3. SMC Sweep (`SMC_Sweep_H4`, `_H1`, `_M15`)
- **Buy:** above EMA200, a wick sweeps the last swing low and closes back above it, then a close above the last swing high (BOS) within 20 candles, then a retest of the fair value gap within 15 candles
- **Stop:** 0.25 × ATR beyond the sweep low (1 to 4 ATR)
- **Live on:** H4 (M15 off since Dec 14 2026: lost after spread)

### Shared rules
- **Entry:** close of the signal candle (enter at market and check the spread)
- **Stop loss:** 2.5 × ATR14 (EMA setups)
- **Take profit:** 2 × stop distance
- **H4 trend filter:** M15/H1 signals need H4 close and EMA50 on the same side of EMA200

---

## 🧪 Backtest Results

Tested on Twelve Data history: H4 Feb 2024 to Dec 2026, H1 May to Dec 2026, M15 Oct to Dec 2026, all 3 pairs, **with an estimated spread included**.

| | Trades | Win rate | Net |
|---|---|---|---|
| Original settings (SL 1.5 ATR, weekend candles, M15 + H1) | 1,325 | 29% | −338R |
| Current live setups | 848 | 40% | +141R |

A win is +2R and a loss is −1R, so breakeven is about 34% before costs.

**Read this before trusting the numbers:**
- Which setups are live was chosen after seeing all the data, so expect live results to be **worse**.
- M15 has only about 7 weeks of history, and the SMC setups have only 16 to 26 trades each.
- Even the live set had **losing months** (Mar, Apr and Jul 2026).
- Spread, slippage and news spikes in real trading will cost more than the estimate.

Use the **Past signals** panel to keep checking how each setup is doing.

---

## 🤖 How the Scanner Works

### The scan loop (after every M15 close)

```
┌──────────────────────────────────────────────────────────┐
│                                                          │
│  1. Wait until the next candle closes + 90 seconds       │
│                                                          │
│  2. For each timeframe (H4 → H1 → M15) and symbol:       │
│     - Fetch candles (skipped if cached and fresh)        │
│     - Drop the forming candle and weekend candles        │
│     - Run EMA Trend, EMA Pullback and SMC on the         │
│       last closed candle                                 │
│     - M15/H1: skip if the H4 trend disagrees             │
│     - Save new signals for live setups (deduplicated)    │
│     - Mark open signals WIN / LOSS / EXPIRED             │
│     - Send Telegram alerts                               │
│                                                          │
│  3. Dashboard refreshes every 60 seconds                 │
│                                                          │
└──────────────────────────────────────────────────────────┘
```

### Signal Lifecycle

```
1. Candle closes, setup found (e.g. BUY XAUUSD H4)
   ↓
2. Signal saved as PENDING with entry, SL, TP
   ↓
3. Telegram pings your phone, and it shows on the dashboard
   ↓
4. You decide, and enter it in MetaTrader yourself
   ↓
5. Each scan checks it: TP hit → WIN, SL hit → LOSS,
   neither after 100 candles → EXPIRED (Telegram tells you)
```

---

## 🗺️ Roadmap

```
[x] Phase 1: Webhook backend — TradingView alerts into SQLite
[x] Phase 2: Market data — Twelve Data + OANDA fallback + rate limiting
[x] Phase 3: Strategies — EMA trend, EMA pullback, SMC sweep
[x] Phase 4: Multi-timeframe — H4 + H1 + M15 with H4 trend filter
[x] Phase 5: Dashboard — market cards, signals table, scan now
[x] Phase 6: Backfill + backtest — would-have signals, win rate, net R
[x] Phase 7: Notifications — free Telegram alerts for new signals and results
[x] Phase 8: Auto result tracking — live signals marked WIN/LOSS/EXPIRED
[ ] Phase 9: Position sizing — lot size from account balance and risk %
[ ] Phase 10: TradeForge integration — show SignalForge signals inside the main platform
[ ] Phase 11: Deployment — run 24/7 on a small cloud server
```

---

## 🔒 Security Notes

- `.env` is gitignored, so API keys are never committed
- The Twelve Data key is sent in a request header, never in URLs or logs
- The Telegram bot token lives only in `.env`
- Webhooks require a shared secret
- CORS is restricted to localhost during development
- The server is meant to run locally. Don't expose it to the internet without adding authentication.

---

## 📝 License

Private - Personal Project

---

## 🙏 Acknowledgments

- Twelve Data — free market data API
- OANDA — practice account API
- FastAPI — modern Python backend
- SQLAlchemy — database toolkit

---
### Built because I am way too lazy to be physically analyzing the market all the GAWD DAMN TIME ✌️🫩 by Godfrey Nosenga

**The TradeForge family:** [TradeForge](https://github.com/Nosenga/TradeForge) · [SignalForge](https://github.com/Nosenga/SignalForge) · [ScalpForge](https://github.com/Nosenga/ScalpForge) · [CryptoForge](https://github.com/Nosenga/CryptoForge)

**Last Updated**: 2026-12-11

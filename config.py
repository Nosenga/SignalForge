from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    webhook_secret: str = "change_me_strong_random"
    database_url: str = "sqlite:///./lazytrader.db"
    cors_origins: str = "http://localhost:5173,http://localhost:3000"

    # --- Market data ---------------------------------------------------------
    # Which provider to use first, and which to try if it fails for a symbol
    # (e.g. XAU/USD not included in the Twelve Data free plan). Blank = none.
    data_provider: str = "twelvedata"        # mt5 | twelvedata | oanda  (mt5 = free, no limits, needed for M5)
    fallback_provider: str = ""              # "" | oanda | twelvedata

    twelvedata_api_key: str = ""             # set TWELVEDATA_API_KEY in .env
    twelvedata_calls_per_minute: int = 8     # free Basic plan limits
    twelvedata_calls_per_day: int = 800

    oanda_api_token: str = ""                # set OANDA_API_TOKEN in .env
    oanda_environment: str = "practice"      # practice | live

    # MetaTrader 5 (DATA_PROVIDER=mt5): reads candles from your MT5 terminal, read-only, no orders.
    # Leave the login blank to use whatever account the open terminal is logged in to.
    mt5_login: str = ""
    mt5_password: str = ""
    mt5_server: str = ""
    mt5_path: str = ""                       # terminal64.exe, only if MT5 is not found by itself
    mt5_server_utc_offset_hours: str = "auto"  # auto = HFM-style (UTC+2 winter, UTC+3 summer), or a fixed number
    mt5_symbol_suffix: str = ""              # e.g. ".r" if your broker names gold XAUUSD.r

    # --- Signal engine -------------------------------------------------------
    # EURUSD was dropped on 2026-12-12: it lost money on H4, H1 and M15 in reports/scale_out_study.md.
    # Add it back here (or SIGNAL_SYMBOLS in .env) to re-enable it.
    signal_symbols: str = "XAUUSD,USDJPY"
    # Timeframes to scan, comma separated: 15min, 30min, 1h, 4h.
    # Budget on the free plan: 3 symbols x (6 H4 + 24 H1 + 96 M15) = 378 calls/day of 800.
    signal_intervals: str = "4h,1h,15min"
    signal_interval: str = ""                # old single-timeframe setting; used only if signal_intervals is blank
    auto_scan: bool = True                   # scan automatically after each candle closes
    scan_delay_seconds: int = 90             # wait after the close so the provider has the final bar
    default_lot_size: float = 0.01           # shown when the lot size can't be worked out
    # --- Take-profit ladder and lot size (sizing.py, display only) -------------
    tp_r_levels: str = "1,2,3"               # TP1 / TP2 / TP3 in R (stop distances). Tracking still uses TP = 2R
    risk_percent: float = 1.0                # lot size so that the stop loses this % of the balance
    account_balance: float = 0.0             # 0 = read the balance from the open MT5 terminal
    backfill_days: int = 21                  # default look-back for the "past signals" view

    # --- Prop-firm challenge mode (challenge.py, display only, never trades) --------------------
    # Lot size for the challenge account on every open signal, and a tracker for the target and the
    # daily / max loss limits, from the closed trades you log on the Challenge page. Check your firm's
    # own rules: when the day resets and whether the daily limit counts from the day's start balance.
    challenge_mode: bool = False
    challenge_name: str = "Equity Edge $2,500"
    challenge_balance: float = 2500.0          # starting balance of the challenge account
    challenge_currency: str = "USD"
    challenge_risk_percent: float = 0.5        # risk per trade, % of the starting balance
    challenge_target_percent: float = 8.0      # profit target (0 = none, e.g. instant accounts)
    challenge_daily_loss_percent: float = 3.0  # max loss in one day
    challenge_max_loss_percent: float = 5.0    # max total loss (static, from the starting balance)
    challenge_daily_basis: str = "day_start"   # day_start = 3% of the balance at the start of the day | initial
    challenge_leverage: float = 30.0           # 1:30, for the margin estimate
    challenge_day_reset_utc_hour: int = 22     # the firm's "day" starts at this UTC hour (22 = midnight SAST)
    challenge_start: str = ""                  # YYYY-MM-DD: ignore logged trades before this date (new attempt)
    challenge_type: str = "evaluation"         # evaluation (has a target) | instant (funded at once, no target)
    challenge_trailing: bool = False           # max loss trails the highest balance (floor = peak - MAX_LOSS%)
    challenge_trailing_lock: bool = False      # once the trailing floor reaches the starting balance it stops there
    challenge_consistency_percent: float = 0.0 # e.g. 15: no single day may be more than 15% of total profit (0 = off)
    challenge_max_risk_percent: float = 0.0    # firm's max risk per trade, % of the starting balance (0 = off)
    challenge_profit_split: float = 0.0        # your share of the profit, % (e.g. 90) for the payout estimate

    # --- Risk / filters (chosen from a backtest on Twelve Data history, see SIGNALS.md) ---
    sl_atr_mult: float = 2.5                 # EMA setups: stop = 2.5 x ATR14 (was 1.5, too tight)
    risk_reward: float = 2.0                 # TP = 2 x stop distance
    skip_weekend_bars: bool = True           # Twelve Data sends weekend candles MetaTrader doesn't have
    htf_filter: bool = True                  # M15/H1 signals only when the H4 trend agrees
    htf_interval: str = "4h"
    # Setups that create live signals. Others still show in the backfill for comparison.
    # Leave blank to make every setup live.
    # NAME:SYMBOL = that symbol only. Donchian_Break_M15 passed on gold only (reports/strategy_study.md).
    # 2026-12-18 walk-forward with full costs (reports/walkforward_live.md): only gold Donchian_Break_M15 passed.
    # The other old live setups were demoted to the watch-only list below (Godfrey's choice).
    active_strategies: str = "Donchian_Break_M15:XAUUSD"
    # Watch-only tier: NAME:SYMBOL entries that did NOT pass the held-out test. 2026-12-16: GER40/HK50 Donchian M15
    # came closest (reports/symbol_scan_all.md). 2026-12-18 (Godfrey's rule): every combo with a win rate above 40%
    # on the newest 30% of history in reports/ma_cross_scan.md and symbol_scan_all.md. All were positive in R there,
    # but none passed: many have under 100 test trades (HK50 MA_Cross_H4 21, FRA40 31) or lost on the older 70%.
    # USDCNH H4 (43.6% wins but -0.05R) was left out because it lost money.
    # Their signals show on the dashboard marked UNPROVEN, are tracked separately (not in "All live signals"),
    # and are not sent to Telegram unless WATCH_TELEGRAM=true. Only these entries apply to watch-only symbols.
    # Blank = no watch-only tier. Needs DATA_PROVIDER=mt5 (indices are not on the free Twelve Data plan).
    watch_strategies: str = ("EMA_Pullback_H4:XAUUSD,EMA_Trend_H4:XAUUSD,SMC_Sweep_H4:XAUUSD,EMA_Trend_H1:XAUUSD,EMA_Pullback_H4:USDJPY,EMA_Trend_H4:USDJPY,SMC_Sweep_H4:USDJPY,EMA_Trend_H1:USDJPY,Donchian_Break_M15:GER40,Donchian_Break_M15:HK50,MA_Cross_H4:XAUUSD,MA_Cross_H4:USDJPY,MA_Cross_H4:EURUSD,MA_Cross_H4:AUDJPY,MA_Cross_H1:XAGUSD,MA_Cross_H4:USA100,MA_Cross_H4:USA30,MA_Cross_H4:JP225,MA_Cross_H4:FRA40,MA_Cross_H4:HK50,MA_Cross_H1:HK50,MA_Cross_H1:USOIL,MA_Cross_H4:UKOIL,EMA_Trend_H1:USA500,EMA_Trend_H1:XAGUSD,EMA_Trend_H1:USA30,EMA_Pullback_H4:HK50,EMA_Trend_H4:HK50,SMC_Sweep_H4:HK50")
    watch_telegram: bool = False
    # Scan everything: every symbol in market_data/base.py SYMBOLS on every SIGNAL_INTERVALS timeframe, every
    # setup. Anything not in ACTIVE_STRATEGIES is saved as watch-only (UNPROVEN): only gold Donchian_Break_M15
    # passed the walk-forward test (reports/walkforward_all.md). MT5 only (never uses Twelve Data credits).
    # Telegram for these is separate (WATCH_ALL_TELEGRAM) because there can be dozens a day.
    watch_all: bool = False
    watch_all_telegram: bool = False
    # EMA_Pullback_M15 and SMC_Sweep_M15 were switched off on 2026-12-14: they lost after real MT5 spread
    # (reports/ml_filter_all_setups.md). Add them back here or in .env to turn them on again.

    # --- Alerts & result tracking (free) -------------------------------------
    telegram_bot_token: str = ""             # from @BotFather; blank = alerts off
    telegram_chat_id: str = ""               # your chat id (GET /api/telegram/chats helps find it)
    telegram_notify_results: bool = True     # also message WIN / LOSS / EXPIRED
    forge_hub_key: str = ""                  # shared with TradeForge's .env; ForgeHub uses it to reach TradeForge
    # --- ForgeHub (the Telegram bot every Forge reports to; its listener runs here) ---
    forge_hub_commands: bool = True          # answer /status /pause /resume /today in your chat
    daily_summary_at: str = "21:00"          # send /today by itself at this local time; blank = off
    scalpforge_url: str = "http://127.0.0.1:8765"
    tradeforge_url: str = "http://127.0.0.1:8001"
    cryptoforge_url: str = "http://127.0.0.1:5021"
    btc_alert: bool = True                   # Bitcoin H4 trend breakout buys on Telegram (btc_alert.py); needs internet, not MT5
    display_utc_offset_hours: float = 2.0    # times in alerts (South Africa = UTC+2)
    signal_expiry_bars: int = 100            # a live signal expires after this many candles of its timeframe

    # --- Scale-out exit (reports/target_study.md) ------------------------------
    # Close part of the trade at TP1, move the stop on the rest to entry, let it run to TP2 (the normal TP).
    # Where it applies: comma-separated SYMBOL:interval pairs, "all", or blank to turn it off.
    scale_out: str = "XAUUSD:4h"
    scale_out_r: float = 1.0                 # TP1 = this many times the stop distance
    scale_out_fraction: float = 0.5          # share of the position closed at TP1

    # --- News guard (free ForexFactory calendar, news.py) ----------------------
    # hold = signals inside the news window are saved as HELD (not tracked, Telegram says don't enter)
    # flag = they go out as normal with a news warning; off = no calendar checks
    news_guard: str = "hold"
    news_impacts: str = "High"               # comma separated: High, Medium, Low
    news_before_minutes: int = 60            # window starts this long before an event...
    news_after_minutes: int = 30             # ...and ends this long after it
    news_lookahead_hours: float = 12         # also mention events coming up within this many hours

    # --- Signal explanations (free hosted LLM, explain.py) ---------------------
    # The LLM only explains signals; it never picks, changes or blocks one.
    llm_provider: str = "off"                # gemini | groq | openrouter | off (rule-based text only)
    llm_api_key: str = ""                    # set LLM_API_KEY in .env, never anywhere else
    llm_model: str = ""                      # blank = a sensible free default for the provider
    llm_timeout_seconds: float = 15
    llm_max_calls_per_day: int = 40          # stays well under free-tier daily limits

    # --- ML score (scikit-learn, ml_score.py) -----------------------------------
    # Shows each signal's estimated win chance from the model ml_filter.py trains, and tracks it
    # against real results. Advisory only: it never blocks a signal. Unproven so far
    # (coin-flip on held-out history, reports/ml_filter.md).
    ml_score: bool = True

    # --- Retail sentiment for the insight verdict (optional, free Myfxbook account) ---
    # CFTC COT positioning needs no account. Blank = sentiment is skipped.
    cot_data: bool = True                    # CFTC weekly positioning (free, no account)
    myfxbook_email: str = ""
    myfxbook_password: str = ""

    class Config:
        env_file = ".env"

settings = Settings()

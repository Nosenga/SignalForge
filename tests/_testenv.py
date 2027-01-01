"""Isolated settings for the offline tests: temp database, no auto-scan, no real keys, no network.

Imported first by each test module, before anything reads config.py (environment variables
override .env, so your real keys are never used by the tests).
"""
import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ.update({
    "DATABASE_URL": f"sqlite:///{os.path.join(_tmp, 'test.db')}",
    "AUTO_SCAN": "false",
    "TWELVEDATA_API_KEY": "",
    "DATA_PROVIDER": "twelvedata",  # never touch a real MT5 terminal from tests
    "FALLBACK_PROVIDER": "",
    "MT5_LOGIN": "", "MT5_PASSWORD": "", "MT5_SERVER": "", "MT5_PATH": "",
    "OANDA_API_TOKEN": "",
    "SIGNAL_SYMBOLS": "XAUUSD,EURUSD,USDJPY",   # the tests still cover EURUSD (off by default live)
    "SIGNAL_INTERVALS": "1h,15min",
    "SKIP_WEEKEND_BARS": "false",
    "HTF_FILTER": "false",
    "ACTIVE_STRATEGIES": "",
    "WATCH_STRATEGIES": "",       # watch-only tier off; test_watch_tier.py switches it on
    "WATCH_TELEGRAM": "false",
    "WATCH_ALL": "false",         # .env may switch these on; tests must not depend on it
    "WATCH_ALL_TELEGRAM": "false",
    "HTF_INTERVAL": "4h",
    "RISK_REWARD": "2.0",
    "DEFAULT_LOT_SIZE": "0.01",
    "TP_R_LEVELS": "1,2,3",
    "RISK_PERCENT": "1.0",
    "ACCOUNT_BALANCE": "0",
    "SCALE_OUT": "XAUUSD:4h",
    "ML_SCORE": "true",
    "TELEGRAM_NOTIFY_RESULTS": "true",
    "FORGE_HUB_KEY": "",
    "DISPLAY_UTC_OFFSET_HOURS": "2",
    "BACKFILL_DAYS": "21",
    "SCAN_DELAY_SECONDS": "90",
    "NEWS_IMPACTS": "High",
    "NEWS_BEFORE_MINUTES": "60",
    "NEWS_AFTER_MINUTES": "30",
    "NEWS_LOOKAHEAD_HOURS": "12",
    "LLM_TIMEOUT_SECONDS": "15",
    "LLM_MAX_CALLS_PER_DAY": "40",
    "CHALLENGE_MODE": "false",     # test_challenge.py switches it on
    "CHALLENGE_BALANCE": "2500", "CHALLENGE_CURRENCY": "USD", "CHALLENGE_RISK_PERCENT": "0.5",
    "CHALLENGE_TARGET_PERCENT": "8", "CHALLENGE_DAILY_LOSS_PERCENT": "3", "CHALLENGE_MAX_LOSS_PERCENT": "5",
    "CHALLENGE_DAILY_BASIS": "day_start", "CHALLENGE_LEVERAGE": "30", "CHALLENGE_DAY_RESET_UTC_HOUR": "22", "CHALLENGE_START": "",
    "CHALLENGE_TYPE": "evaluation", "CHALLENGE_TRAILING": "false", "CHALLENGE_TRAILING_LOCK": "false",
    "CHALLENGE_CONSISTENCY_PERCENT": "0", "CHALLENGE_MAX_RISK_PERCENT": "0", "CHALLENGE_PROFIT_SPLIT": "0",
    "SL_ATR_MULT": "1.5",
    "TELEGRAM_BOT_TOKEN": "",
    "BTC_ALERT": "false",
    "TELEGRAM_CHAT_ID": "",
    "SIGNAL_EXPIRY_BARS": "100",
    "NEWS_GUARD": "off",          # news tests switch it on with mock.patch and a fake calendar
    "LLM_PROVIDER": "off",
    "LLM_API_KEY": "",
    "LLM_MODEL": "",
    "COT_DATA": "false",          # no CFTC calls in tests (positioning tests fake the data)
    "MYFXBOOK_EMAIL": "",
    "MYFXBOOK_PASSWORD": "",
})
TMP_DIR = _tmp

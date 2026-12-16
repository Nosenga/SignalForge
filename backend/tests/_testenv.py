"""Isolated settings for the offline tests: temp database, no auto-scan, no real keys, no network.

Imported first by each test module, before anything reads config.py (environment variables
override backend/.env, so your real keys are never used by the tests).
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
    "SL_ATR_MULT": "1.5",
    "TELEGRAM_BOT_TOKEN": "",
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

"""Market data providers. Pick one with DATA_PROVIDER / FALLBACK_PROVIDER in .env."""
from typing import Optional

from config import settings
from .base import Candle, MarketDataProvider, ProviderError, SYMBOLS, INTERVALS, closed_candles, drop_weekend, interval_seconds
from .mt5 import MT5Provider
from .oanda import OandaProvider
from .twelvedata import TwelveDataProvider


def build_provider(name: str) -> Optional[MarketDataProvider]:
    name = (name or "").strip().lower()
    if not name:
        return None
    if name == "twelvedata":
        return TwelveDataProvider(
            settings.twelvedata_api_key,
            settings.twelvedata_calls_per_minute,
            settings.twelvedata_calls_per_day,
        )
    if name == "oanda":
        return OandaProvider(settings.oanda_api_token, settings.oanda_environment)
    if name == "mt5":
        return MT5Provider(settings.mt5_login.strip(), settings.mt5_password.strip(), settings.mt5_server.strip(),
                           settings.mt5_path.strip(), settings.mt5_server_utc_offset_hours, settings.mt5_symbol_suffix)
    raise ValueError(f"Unknown data provider '{name}' (use mt5, twelvedata or oanda)")

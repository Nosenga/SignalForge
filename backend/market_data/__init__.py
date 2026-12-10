"""Market data providers. Pick one with DATA_PROVIDER / FALLBACK_PROVIDER in .env."""
from typing import Optional

from config import settings
from .base import Candle, MarketDataProvider, ProviderError, SYMBOLS, INTERVALS, closed_candles, drop_weekend, interval_seconds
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
    raise ValueError(f"Unknown data provider '{name}' (use twelvedata or oanda)")

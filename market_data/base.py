"""Common types for market data providers.

Every provider returns the same Candle objects, so the strategy code never
needs to know where the data came from. To add a provider, subclass
MarketDataProvider and register it in market_data/__init__.py.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, List

# Canonical symbol -> provider-specific symbol + price precision (digits after the point)
SYMBOLS: Dict[str, Dict] = {
    "XAUUSD": {"twelvedata": "XAU/USD", "oanda": "XAU_USD", "digits": 2},
    "EURUSD": {"twelvedata": "EUR/USD", "oanda": "EUR_USD", "digits": 5},
    "USDJPY": {"twelvedata": "USD/JPY", "oanda": "USD_JPY", "digits": 3},
    # Watch-only (unproven) symbols, MT5 data only: reports/symbol_scan_all.md
    "GER40": {"digits": 2},
    "HK50": {"digits": 2},
    "XAGUSD": {"twelvedata": "XAG/USD", "digits": 3},
    "AUDJPY": {"twelvedata": "AUD/JPY", "digits": 3},
    "USA100": {"digits": 2},
    "USA30": {"digits": 2},
    "USA500": {"digits": 2},
    "USOIL": {"digits": 2},                    # HFM futures-based oil CFD
    "UKOIL": {"digits": 2},                    # HFM futures-based Brent CFD
    "JP225": {"mt5": "JP225.F", "digits": 2},  # HFM only lists the futures version
    "FRA40": {"mt5": "FRA40.F", "digits": 2},  # futures version: the one that was backtested
    # Scan-everything tier (WATCH_ALL): every other HFM symbol with history (research_data/mt5_scan/specs.json)
    "GBPUSD": {"digits": 5},
    "GBPJPY": {"digits": 3},
    "AUDUSD": {"digits": 5},
    "NZDUSD": {"digits": 5},
    "USDCAD": {"digits": 5},
    "USDCHF": {"digits": 5},
    "EURJPY": {"digits": 3},
    "EURGBP": {"digits": 5},
    "CADJPY": {"digits": 3},
    "USDCNH": {"digits": 5},
    "EURAUD": {"digits": 5},
    "GBPAUD": {"digits": 5},
    "AUDNZD": {"digits": 5},
    "EURCAD": {"digits": 5},
    "GBPCAD": {"digits": 5},
    "AUDCAD": {"digits": 5},
    "EURCHF": {"digits": 5},
    "GBPCHF": {"digits": 5},
    "CHFJPY": {"digits": 3},
    "NZDJPY": {"digits": 3},
    "EURNZD": {"digits": 5},
    "GBPNZD": {"digits": 5},
    "NZDCAD": {"digits": 5},
    "AUDCHF": {"digits": 5},
    "CADCHF": {"digits": 5},
    "NZDCHF": {"digits": 5},
    "UK100": {"mt5": "UK100.F", "digits": 2},
    "AUS200": {"digits": 2},
    "ETHUSD": {"mt5": "#ETHUSD", "digits": 3},
    "LTCUSD": {"mt5": "#LTCUSD", "digits": 5},
    "XRPUSD": {"mt5": "#XRPUSD", "digits": 5},
    "SOLUSD": {"mt5": "#SOLUSD", "digits": 3},
    "BTCUSD": {"mt5": "#BTCUSD", "digits": 3},
}

# Canonical interval -> provider-specific interval + length in seconds
INTERVALS: Dict[str, Dict] = {
    "5min":  {"twelvedata": "5min",  "oanda": "M5",  "mt5": "TIMEFRAME_M5",  "seconds": 300},
    "15min": {"twelvedata": "15min", "oanda": "M15", "mt5": "TIMEFRAME_M15", "seconds": 900},
    "30min": {"twelvedata": "30min", "oanda": "M30", "mt5": "TIMEFRAME_M30", "seconds": 1800},
    "1h":    {"twelvedata": "1h",    "oanda": "H1",  "mt5": "TIMEFRAME_H1",  "seconds": 3600},
    "4h":    {"twelvedata": "4h",    "oanda": "H4",  "mt5": "TIMEFRAME_H4",  "seconds": 14400},
    "1d":    {"twelvedata": "1day",  "oanda": "D",   "mt5": "TIMEFRAME_D1",  "seconds": 86400},
}


@dataclass(frozen=True)
class Candle:
    time: datetime   # bar OPEN time, UTC
    open: float
    high: float
    low: float
    close: float


class ProviderError(Exception):
    """Raised when a provider cannot return data (bad key, plan limit, network...)."""


class MarketDataProvider:
    name = "base"

    def is_configured(self) -> bool:
        raise NotImplementedError

    def get_candles(self, symbol: str, interval: str, count: int) -> List[Candle]:
        """Return up to `count` candles, oldest first. May include the bar that is still forming."""
        raise NotImplementedError

    def usage(self) -> Dict:
        return {}


def provider_symbol(symbol: str, provider: str) -> str:
    try:
        return SYMBOLS[symbol][provider]
    except KeyError:
        raise ProviderError(f"Symbol {symbol} is not mapped for provider {provider}")


def interval_seconds(interval: str) -> int:
    try:
        return INTERVALS[interval]["seconds"]
    except KeyError:
        raise ProviderError(f"Unsupported interval {interval}")


CRYPTO = {"BTCUSD", "ETHUSD", "LTCUSD", "XRPUSD", "SOLUSD"}


def is_crypto(symbol: str) -> bool:
    """Crypto trades through the weekend, so its weekend candles are real and must be kept."""
    return symbol in CRYPTO


def is_weekend_bar(t: datetime) -> bool:
    """Forex/gold is closed from Friday ~21:00 UTC to Sunday ~21:00 UTC."""
    wd, h = t.weekday(), t.hour
    return wd == 5 or (wd == 6 and h < 21) or (wd == 4 and h >= 21)


def drop_weekend(candles: List[Candle]) -> List[Candle]:
    return [c for c in candles if not is_weekend_bar(c.time)]


def closed_candles(candles: List[Candle], interval: str, now: datetime = None) -> List[Candle]:
    """Drop the bar that is still forming, so signals only use fully closed candles."""
    now = now or datetime.now(timezone.utc)
    step = timedelta(seconds=interval_seconds(interval))
    return [c for c in candles if c.time + step <= now]

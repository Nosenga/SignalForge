"""Twelve Data provider (https://twelvedata.com/docs#time-series).

Free Basic plan: 8 API credits/minute, 800/day. One time_series call = 1 credit.
XAU/USD may require a paid plan; when it does, the error is raised as
ProviderError so the engine can try the fallback provider for that symbol.
"""
from datetime import datetime, timezone
from typing import List

from .base import Candle, INTERVALS, MarketDataProvider, ProviderError, provider_symbol
from .http import get_json
from .rate_limit import RateLimiter

BASE_URL = "https://api.twelvedata.com"


class TwelveDataProvider(MarketDataProvider):
    name = "twelvedata"

    def __init__(self, api_key: str, per_minute: int = 8, per_day: int = 800):
        self.api_key = api_key
        self.limiter = RateLimiter(per_minute, per_day)

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _time_series(self, symbol: str, interval: str, count: int) -> dict:
        self.limiter.acquire()
        data = get_json(
            f"{BASE_URL}/time_series",
            params={
                "symbol": provider_symbol(symbol, self.name),
                "interval": INTERVALS[interval][self.name],
                "outputsize": min(count, 5000),
                "timezone": "UTC",
                "order": "asc",
            },
            # Key goes in a header, so it never ends up in URLs or logs.
            headers={"Authorization": f"apikey {self.api_key}"},
        )
        if not isinstance(data, dict) or data.get("status") == "error":
            msg = data.get("message", "unknown error") if isinstance(data, dict) else "bad response"
            raise ProviderError(f"Twelve Data: {msg}")
        return data

    def get_candles(self, symbol: str, interval: str, count: int) -> List[Candle]:
        if not self.is_configured():
            raise ProviderError("TWELVEDATA_API_KEY is not set in backend/.env")
        try:
            data = self._time_series(symbol, interval, count)
        except ProviderError as e:
            # Credits used elsewhere (e.g. just before a server restart) count too:
            # if Twelve Data says this minute is used up, wait for the next one and retry once.
            if "current minute" not in str(e):
                raise
            self.limiter.fill_minute()
            data = self._time_series(symbol, interval, count)

        candles = []
        for v in data.get("values", []):
            fmt = "%Y-%m-%d %H:%M:%S" if len(v["datetime"]) > 10 else "%Y-%m-%d"
            t = datetime.strptime(v["datetime"], fmt).replace(tzinfo=timezone.utc)
            candles.append(Candle(t, float(v["open"]), float(v["high"]), float(v["low"]), float(v["close"])))
        candles.sort(key=lambda c: c.time)
        if not candles:
            raise ProviderError(f"Twelve Data returned no candles for {symbol}")
        return candles

    def usage(self) -> dict:
        return self.limiter.status()

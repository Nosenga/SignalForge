"""OANDA v20 REST provider (works with a free practice/demo account token).

Docs: https://developer.oanda.com/rest-live-v20/instrument-ep/
Uses mid prices and only returns completed candles.
"""
from datetime import datetime, timezone
from typing import List

from .base import Candle, INTERVALS, MarketDataProvider, ProviderError, provider_symbol
from .http import get_json

HOSTS = {
    "practice": "https://api-fxpractice.oanda.com",
    "live": "https://api-fxtrade.oanda.com",
}


class OandaProvider(MarketDataProvider):
    name = "oanda"

    def __init__(self, api_token: str, environment: str = "practice"):
        self.api_token = api_token
        self.host = HOSTS.get(environment, HOSTS["practice"])

    def is_configured(self) -> bool:
        return bool(self.api_token)

    def get_candles(self, symbol: str, interval: str, count: int) -> List[Candle]:
        if not self.is_configured():
            raise ProviderError("OANDA_API_TOKEN is not set in backend/.env")
        instrument = provider_symbol(symbol, self.name)
        data = get_json(
            f"{self.host}/v3/instruments/{instrument}/candles",
            params={"granularity": INTERVALS[interval][self.name], "count": min(count, 5000), "price": "M"},
            headers={"Authorization": f"Bearer {self.api_token}", "Accept-Datetime-Format": "UNIX"},
        )
        candles = []
        for c in data.get("candles", []):
            if not c.get("complete"):
                continue
            m = c["mid"]
            t = datetime.fromtimestamp(float(c["time"]), tz=timezone.utc)
            candles.append(Candle(t, float(m["o"]), float(m["h"]), float(m["l"]), float(m["c"])))
        if not candles:
            raise ProviderError(f"OANDA returned no candles for {symbol}")
        return candles

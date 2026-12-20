"""MetaTrader 5 market data (free, no API limits) through the official MetaTrader5 package.

Read-only: it only reads candles (copy_rates_from_pos) and symbol info. It never sends orders
and never calls mt5.shutdown(), so ScalpForge or anything else using the same terminal is not
disturbed. Windows only, and the MT5 terminal must be installed (it is started if closed).

Login: by default it attaches to the account the terminal is already logged in to. Optionally
set MT5_LOGIN, MT5_PASSWORD and MT5_SERVER in backend/.env to log in automatically. The password
is only handed to MetaTrader5 and never logged or shown.

Broker time: MT5 stamps candles in server time. MT5_SERVER_UTC_OFFSET_HOURS=auto (default) uses the
HFM-style rule, New York time + 7h (UTC+2 in winter, UTC+3 in summer). Set a number to force a fixed
offset for other brokers.
"""
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, List

from .base import Candle, MarketDataProvider, ProviderError, INTERVALS, SYMBOLS

log = logging.getLogger("mt5")
RETRY_AFTER_LOGIN_FAIL = 300           # seconds; repeated wrong passwords can get an account blocked


def _us_dst(t: datetime) -> bool:
    """US daylight saving: second Sunday of March 02:00 to first Sunday of November 02:00 (local)."""
    def nth_sunday(month, n):
        d = datetime(t.year, month, 1)
        d += timedelta(days=(6 - d.weekday()) % 7)
        return d + timedelta(weeks=n - 1)
    naive = t.replace(tzinfo=None)
    return nth_sunday(3, 2) <= naive < nth_sunday(11, 1)


def server_to_utc(server_ts: int, fixed_offset=None) -> datetime:
    """MT5 'epoch' seconds (really server wall-clock time) -> UTC datetime."""
    wall = datetime(1970, 1, 1) + timedelta(seconds=int(server_ts))
    if fixed_offset is not None:
        return (wall - timedelta(hours=fixed_offset)).replace(tzinfo=timezone.utc)
    ny = wall - timedelta(hours=7)                               # New York wall-clock time
    return (ny + timedelta(hours=4 if _us_dst(ny) else 5)).replace(tzinfo=timezone.utc)


class MT5Provider(MarketDataProvider):
    name = "mt5"

    def __init__(self, login: str = "", password: str = "", server: str = "", path: str = "",
                 utc_offset: str = "auto", suffix: str = ""):
        self._login = {}
        if login or password or server:
            if not (login and password and server):
                raise ValueError("Set all three of MT5_LOGIN, MT5_PASSWORD and MT5_SERVER in .env, or none")
            try:
                self._login = {"login": int(login), "password": password, "server": server}
            except ValueError:
                raise ValueError("MT5_LOGIN must be the account number (digits only)") from None
        self.path = path
        off = (utc_offset or "auto").strip().lower()
        self.fixed_offset = None if off in ("", "auto") else float(off)
        self.suffix = suffix
        self._lock = threading.Lock()
        self._checked = False
        self._retry_at = 0.0
        self.last_error = ""
        self.calls_today, self._day = 0, None

    # ------------------------------------------------------------- connection
    @staticmethod
    def _module():
        try:
            import MetaTrader5 as mt5
            return mt5
        except ImportError:
            return None

    def is_configured(self) -> bool:
        return self._module() is not None

    def _connect(self):
        mt5 = self._module()
        if mt5 is None:
            raise ProviderError("MetaTrader5 package not installed: run venv\\Scripts\\python.exe -m pip install MetaTrader5")
        if self.last_error and time.time() < self._retry_at:
            raise ProviderError(self.last_error)
        if mt5.terminal_info() is None:
            kw = {k: self._login[k] for k in ("login", "password", "server")} if self._login else {}
            ok = mt5.initialize(self.path, timeout=60000, **kw) if self.path else mt5.initialize(timeout=60000, **kw)
            if not ok:
                code, _ = mt5.last_error()
                self._fail(f"Could not reach MetaTrader 5 (error {code}). Is it installed and open"
                           + (", and are MT5_LOGIN / MT5_SERVER right?" if self._login else " and logged in?"))
            self._checked = False
        if self._login and not self._checked:
            acc = mt5.account_info()
            if acc is None or acc.login != self._login["login"]:
                if not mt5.login(self._login["login"], password=self._login["password"], server=self._login["server"]):
                    code, _ = mt5.last_error()
                    self._fail(f"MT5 login to {self._login['login']} on {self._login['server']} failed (error {code}). "
                               "Check MT5_LOGIN, MT5_PASSWORD and MT5_SERVER in .env.")
            self._checked = True
        self.last_error = ""
        return mt5

    def _fail(self, msg: str):
        self.last_error = msg                     # never contains the password
        self._retry_at = time.time() + RETRY_AFTER_LOGIN_FAIL
        raise ProviderError(msg)

    # ------------------------------------------------------------------ sizing
    def sizing_info(self, symbol: str) -> dict:
        """Read-only: account balance/currency and the symbol's tick value and volume limits, for lot sizing."""
        with self._lock:
            mt5 = self._connect()
            sym = SYMBOLS.get(symbol, {}).get("mt5", symbol) + self.suffix
            info, acc = mt5.symbol_info(sym), mt5.account_info()
            if info is None or acc is None:
                raise ProviderError(f"No MT5 symbol/account info for {sym}")
            return {"balance": float(acc.balance), "currency": acc.currency,
                    "tick_value": float(info.trade_tick_value), "tick_size": float(info.trade_tick_size),
                    "vol_min": float(info.volume_min), "vol_step": float(info.volume_step),
                    "vol_max": float(info.volume_max), "contract_size": float(info.trade_contract_size),
                    "currency_profit": info.currency_profit, "currency_base": info.currency_base,
                    "price": float(info.bid or info.last or 0)}

    # ------------------------------------------------------------------ live quotes
    def quotes(self, symbols) -> dict:
        """Read-only: latest bid/ask per symbol from the open terminal (for the dashboard's live prices)."""
        out = {}
        with self._lock:
            mt5 = self._connect()
            for symbol in symbols:
                sym = SYMBOLS.get(symbol, {}).get("mt5", symbol) + self.suffix
                t = mt5.symbol_info_tick(sym)
                if t is None or not t.bid:
                    continue
                out[symbol] = {"bid": float(t.bid), "ask": float(t.ask), "time": int(t.time)}
        return out

    # ------------------------------------------------------------------ data
    def get_candles(self, symbol: str, interval: str, count: int) -> List[Candle]:
        if interval not in INTERVALS:
            raise ProviderError(f"Unsupported interval {interval}")
        with self._lock:
            mt5 = self._connect()
            sym = SYMBOLS.get(symbol, {}).get("mt5", symbol) + self.suffix
            info = mt5.symbol_info(sym)
            if info is None:
                raise ProviderError(f"{sym} is not offered by this MT5 broker (check MT5_SYMBOL_SUFFIX)")
            if not info.visible:
                mt5.symbol_select(sym, True)
            tf = getattr(mt5, INTERVALS[interval]["mt5"])
            rates = None
            for n in (int(count), 1000, 500):          # the terminal refuses more bars than it holds
                rates = mt5.copy_rates_from_pos(sym, tf, 0, n)
                if rates is not None and len(rates):
                    break
            if rates is None or not len(rates):
                code, msg = mt5.last_error()
                raise ProviderError(f"MT5 returned no {interval} candles for {sym} (error {code}: {msg})")
            self._count()
        return [Candle(server_to_utc(r["time"], self.fixed_offset), float(r["open"]), float(r["high"]),
                       float(r["low"]), float(r["close"])) for r in rates]

    def _count(self):
        today = datetime.now(timezone.utc).date()
        if self._day != today:
            self._day, self.calls_today = today, 0
        self.calls_today += 1

    def usage(self) -> Dict:
        return {"calls_today": self.calls_today, "per_day_limit": None, "error": self.last_error or None}

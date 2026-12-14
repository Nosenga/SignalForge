"""Offline tests for the MT5 data provider and the M5 timeframe (no terminal needed: MetaTrader5 is faked).

Run from the backend folder:   python -m unittest discover -s tests -v
"""
import os
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _testenv  # noqa: E402,F401  (isolated settings; must load before config)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from market_data import MT5Provider, ProviderError, build_provider  # noqa: E402
from market_data import mt5 as M  # noqa: E402
from strategies import ema_trend, smc  # noqa: E402


def fake_mt5(rates=None, terminal=True, init_ok=True, account=123, login_ok=True, symbol=True):
    calls = {"initialize": [], "login": [], "shutdown": 0, "order_send": 0}
    m = types.SimpleNamespace(TIMEFRAME_M5=5, TIMEFRAME_M15=15, TIMEFRAME_M30=30, TIMEFRAME_H1=60, TIMEFRAME_H4=240)
    state = {"terminal": terminal}
    m.terminal_info = lambda: object() if state["terminal"] else None
    def initialize(*a, **kw):
        calls["initialize"].append(kw)
        state["terminal"] = init_ok
        return init_ok
    m.initialize = initialize
    m.account_info = lambda: types.SimpleNamespace(login=account)
    m.login = lambda login, password, server: calls["login"].append((login, server)) or login_ok
    m.last_error = lambda: (-10003, "IPC initialize failed")
    m.symbol_info = lambda s: types.SimpleNamespace(visible=True) if symbol else None
    m.symbol_select = lambda s, on: True
    m.copy_rates_from_pos = lambda s, tf, start, n: rates
    def boom(*a, **k):
        raise AssertionError("must never be called")
    m.shutdown = boom
    m.order_send = boom
    return m, calls


def rate(server_time: datetime, c=100.0):
    return {"time": int((server_time - datetime(1970, 1, 1)).total_seconds()), "open": c, "high": c + 1, "low": c - 1,
            "close": c}


class ServerTimeTests(unittest.TestCase):
    def test_hfm_winter_and_summer(self):
        winter = rate(datetime(2026, 12, 14, 14, 0))["time"]        # server 14:00 in December = 12:00 UTC
        summer = rate(datetime(2026, 7, 14, 14, 0))["time"]         # server 14:00 in July = 11:00 UTC
        self.assertEqual(M.server_to_utc(winter), datetime(2026, 12, 14, 12, tzinfo=timezone.utc))
        self.assertEqual(M.server_to_utc(summer), datetime(2026, 7, 14, 11, tzinfo=timezone.utc))
        self.assertEqual(M.server_to_utc(summer, fixed_offset=2), datetime(2026, 7, 14, 12, tzinfo=timezone.utc))


class ProviderTests(unittest.TestCase):
    def test_reads_candles_read_only(self):
        rates = [rate(datetime(2026, 12, 14, 14, 0)), rate(datetime(2026, 12, 14, 14, 5), 101.0)]
        m, calls = fake_mt5(rates)
        p = MT5Provider()
        with mock.patch.object(MT5Provider, "_module", staticmethod(lambda: m)):
            cs = p.get_candles("XAUUSD", "5min", 2000)
        self.assertEqual(cs[0].time, datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc))
        self.assertEqual(cs[1].close, 101.0)
        self.assertEqual(calls["initialize"], [])                  # attached to the open terminal
        self.assertEqual(p.usage()["calls_today"], 1)

    def test_closed_terminal_is_started_and_errors_are_clear(self):
        m, calls = fake_mt5([], terminal=False, init_ok=False)
        p = MT5Provider()
        with mock.patch.object(MT5Provider, "_module", staticmethod(lambda: m)):
            with self.assertRaises(ProviderError) as e:
                p.get_candles("XAUUSD", "1h", 10)
            self.assertIn("Could not reach MetaTrader 5", str(e.exception))
            with self.assertRaises(ProviderError):                 # backs off instead of hammering
                p.get_candles("XAUUSD", "1h", 10)
        self.assertEqual(len(calls["initialize"]), 1)

    def test_auto_login_never_leaks_password(self):
        m, calls = fake_mt5([rate(datetime(2026, 12, 14, 14))], account=999, login_ok=False)
        p = MT5Provider("123", "s3cret-not-real", "HFMarketsSC-Demo")
        with mock.patch.object(MT5Provider, "_module", staticmethod(lambda: m)):
            with self.assertRaises(ProviderError) as e:
                p.get_candles("XAUUSD", "1h", 10)
        self.assertEqual(calls["login"], [(123, "HFMarketsSC-Demo")])
        self.assertNotIn("s3cret", str(e.exception))
        self.assertNotIn("s3cret", repr(p.usage()))

    def test_partial_login_settings_rejected(self):
        with self.assertRaises(ValueError):
            MT5Provider("123", "", "")

    def test_missing_symbol(self):
        m, _ = fake_mt5([], symbol=False)
        with mock.patch.object(MT5Provider, "_module", staticmethod(lambda: m)):
            with self.assertRaises(ProviderError) as e:
                MT5Provider(suffix=".r").get_candles("XAUUSD", "1h", 10)
        self.assertIn("XAUUSD.r", str(e.exception))

    def test_build_provider(self):
        self.assertEqual(build_provider("mt5").name, "mt5")


class M5Tests(unittest.TestCase):
    def test_names(self):
        self.assertEqual(ema_trend.strategy_name("pullback", "5min"), "EMA_Pullback_M5")
        self.assertEqual(smc.strategy_name("5min"), "SMC_Sweep_M5")

    def test_twelvedata_never_used_for_m5(self):
        import signal_engine
        from test_signal_engine import FakeProvider
        eng = signal_engine.SignalEngine()
        td = FakeProvider("twelvedata", [])
        eng.primary, eng.fallback = td, None
        with self.assertRaises(ProviderError) as e:
            eng._get_candles("XAUUSD", "5min", datetime.now(timezone.utc))
        self.assertIn("mt5", str(e.exception))
        self.assertEqual(td.calls, 0)

    def test_m5_uses_h4_trend_filter(self):
        import signal_engine
        eng = signal_engine.SignalEngine()
        eng.htf = "4h"
        with mock.patch.object(eng, "_get_candles", return_value=("mt5", [], False)), \
             mock.patch.object(ema_trend, "trend_lookup", return_value="f") as tl:
            self.assertEqual(eng._htf_trend("XAUUSD", "5min", datetime.now(timezone.utc)), "f")
        tl.assert_called_once()


if __name__ == "__main__":
    unittest.main()

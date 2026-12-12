"""Offline tests for the signal engine (no API key or network needed).

Run from the backend folder:   python -m unittest discover -s tests -v
"""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _testenv  # noqa: E402,F401  (isolated settings; must load before config)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from indicators import atr, ema, rsi  # noqa: E402
from market_data.base import Candle, MarketDataProvider, ProviderError, closed_candles  # noqa: E402
from market_data.rate_limit import RateLimiter  # noqa: E402
from market_data import twelvedata  # noqa: E402
from strategies import ema_trend, smc  # noqa: E402

H = timedelta(hours=1)


def make_candles(closes, end_open=None, spread=0.5):
    end_open = end_open or (datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) - H)
    start = end_open - H * (len(closes) - 1)
    out, prev = [], closes[0]
    for k, c in enumerate(closes):
        o = prev
        out.append(Candle(start + H * k, o, max(o, c) + spread, min(o, c) - spread, c))
        prev = c
    return out


def buy_setup():
    """Long uptrend, a pullback that puts EMA20 under EMA50, then a rally -> bullish cross above EMA200."""
    closes = [100 + 0.2 * k for k in range(260)]            # uptrend to ~152
    closes += [closes[-1] - 0.6 * k for k in range(1, 31)]  # pullback to ~134 (still above EMA200)
    base = closes[-1]
    closes += [base + 0.9 * k for k in range(1, 41)]        # rally
    return closes


def first_signal_index(candles, digits=2, setup=None):
    ind = ema_trend.compute(candles)
    for i in range(ema_trend.MIN_BARS, len(candles)):
        ev = ema_trend.evaluate_at(candles, digits, i, ind)
        if ev.side and (setup is None or ev.setup == setup):
            return i, ev
    return None, None


def pullback_setup():
    """Strong uptrend (EMAs stacked), then a shallow 3-bar dip that tags EMA20 and a bullish reclaim."""
    closes = [100 + 0.3 * k for k in range(300)]
    top = closes[-1]
    closes += [top - 1.2, top - 2.4, top - 3.6, top - 1.0, top + 0.5, top + 1.5]
    return closes


class IndicatorTests(unittest.TestCase):
    def test_ema_seed_and_constant(self):
        self.assertEqual(ema([1, 2, 3], 3)[2], 2)
        self.assertIsNone(ema([1, 2, 3], 3)[1])
        self.assertAlmostEqual(ema([5.0] * 50, 10)[-1], 5.0)

    def test_rsi_extremes(self):
        self.assertEqual(rsi(list(range(30)))[-1], 100.0)
        self.assertEqual(rsi(list(range(30, 0, -1)))[-1], 0.0)

    def test_atr_constant_range(self):
        n = 40
        self.assertAlmostEqual(atr([11] * n, [9] * n, [10] * n)[-1], 2.0)


class StrategyTests(unittest.TestCase):
    def test_buy_signal_with_sl_tp(self):
        candles = make_candles(buy_setup())
        i, ev = first_signal_index(candles)
        self.assertIsNotNone(i, "expected a BUY signal in the rally")
        self.assertEqual(ev.side, "BUY")
        self.assertGreater(ev.indicators["close"], ev.indicators["ema200"])
        self.assertGreater(ev.indicators["rsi14"], 50)
        sl_dist = ev.entry - ev.sl
        self.assertAlmostEqual(sl_dist, 1.5 * ev.indicators["atr14"], delta=0.02)
        self.assertAlmostEqual(ev.tp - ev.entry, 2 * sl_dist, delta=0.02)

    def test_sell_signal_is_mirror(self):
        candles = make_candles([300 - c for c in buy_setup()])
        i, ev = first_signal_index(candles)
        self.assertEqual(ev.side, "SELL")
        self.assertGreater(ev.sl, ev.entry)
        self.assertLess(ev.tp, ev.entry)
        self.assertAlmostEqual(ev.entry - ev.tp, 2 * (ev.sl - ev.entry), delta=0.02)

    def test_pullback_buy(self):
        candles = make_candles(pullback_setup())
        i, ev = first_signal_index(candles, setup="pullback")
        self.assertIsNotNone(i, "expected a pullback BUY")
        self.assertEqual(ev.side, "BUY")
        c = candles[i]
        self.assertLessEqual(c.low, ev.indicators["ema20"] + 0.01)
        self.assertGreater(c.close, ev.indicators["ema20"])
        self.assertGreater(c.close, c.open)
        self.assertAlmostEqual(ev.tp - ev.entry, 2 * (ev.entry - ev.sl), delta=0.02)
        # cooldown: the next bars must not repeat the pullback signal
        ind = ema_trend.compute(candles)
        for j in range(i + 1, min(i + ema_trend.PULLBACK_COOLDOWN, len(candles))):
            self.assertNotEqual(ema_trend.evaluate_at(candles, 2, j, ind).setup, "pullback")

    def test_pullback_sell_mirror(self):
        candles = make_candles([400 - c for c in pullback_setup()])
        i, ev = first_signal_index(candles, setup="pullback")
        self.assertEqual(ev.side, "SELL")
        self.assertGreater(ev.sl, ev.entry)

    def test_strategy_names(self):
        self.assertEqual(ema_trend.strategy_name("cross", "1h"), "EMA_Trend_H1")
        self.assertEqual(ema_trend.strategy_name("pullback", "15min"), "EMA_Pullback_M15")

    def test_outcome_win_loss_open(self):
        t0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
        ev = ema_trend.Evaluation(bar_time=t0, side="BUY", entry=100, sl=98, tp=104)
        mk = lambda k, lo, hi: Candle(t0 + H * k, 100, hi, lo, 100)
        self.assertEqual(ema_trend.outcome([mk(0, 99, 101), mk(1, 99, 105)], 0, ev)["result"], "WIN")
        self.assertEqual(ema_trend.outcome([mk(0, 99, 101), mk(1, 97, 101)], 0, ev)["result"], "LOSS")
        self.assertEqual(ema_trend.outcome([mk(0, 99, 101), mk(1, 97, 105)], 0, ev)["result"], "LOSS")  # both -> loss
        self.assertEqual(ema_trend.outcome([mk(0, 99, 101), mk(1, 99, 101)], 0, ev)["result"], "OPEN")

    def test_no_signal_in_steady_trend(self):
        candles = make_candles([100 + 0.2 * k for k in range(320)])
        self.assertIsNone(first_signal_index(candles)[0])

    def test_needs_enough_bars(self):
        with self.assertRaises(ValueError):
            ema_trend.evaluate(make_candles([1.0] * 100), 5)


def smc_buy_candles():
    """Uptrend, swing high 195, swing low 187, sweep to 186.5, BOS above 195 with an FVG, retest of the FVG."""
    base = make_candles([100 + 0.3 * k for k in range(300)])
    bars = [
        (190, 191, 189.5, 190.8), (190.8, 193, 190.5, 192.5), (192.5, 195, 192, 194),      # swing high 195
        (194, 194.5, 191, 191.5), (191.5, 192, 189, 189.5), (189.5, 190, 187, 187.5),      # swing low 187
        (187.5, 190, 187.5, 189.5), (189.5, 191, 189, 190.5), (190.5, 192, 190, 191),
        (191, 191.5, 189, 189.5), (189.5, 190, 188, 188.5),
        (188.5, 189, 186.5, 188.0),                                                         # sweep
        (188, 190.5, 187.8, 190.3), (190.3, 194, 190.2, 193.8), (193.8, 197, 191.5, 196.5), # FVG + BOS
        (196.5, 197, 194, 194.5), (194.5, 195, 191.2, 192.5),                               # retest -> BUY
    ]
    t = base[-1].time
    return base + [Candle(t + H * (k + 1), *b) for k, b in enumerate(bars)]


class SmcTests(unittest.TestCase):
    def test_sweep_bos_fvg_buy(self):
        cs = smc_buy_candles()
        sigs, _ = smc.scan(cs, ema_trend.compute(cs), 2)
        self.assertIn(len(cs) - 1, sigs, f"expected BUY on the retest candle, got {sorted(sigs)}")
        ev = sigs[len(cs) - 1]
        self.assertEqual((ev.side, ev.setup, ev.entry), ("BUY", "smc", 192.5))
        self.assertLess(ev.sl, 186.5)                                   # stop beyond the sweep low
        self.assertAlmostEqual(ev.tp - ev.entry, 2 * (ev.entry - ev.sl), delta=0.02)
        self.assertEqual(smc.strategy_name("15min"), "SMC_Sweep_M15")

    def test_sell_is_mirror(self):
        cs = [Candle(c.time, 400 - c.open, 400 - c.low, 400 - c.high, 400 - c.close) for c in smc_buy_candles()]
        sigs, _ = smc.scan(cs, ema_trend.compute(cs), 2)
        ev = sigs[len(cs) - 1]
        self.assertEqual(ev.side, "SELL")
        self.assertGreater(ev.sl, 213.5)
        self.assertLess(ev.tp, ev.entry)

    def test_no_signal_without_retest(self):
        cs = smc_buy_candles()[:-2]                     # stop right after the BOS
        sigs, state = smc.scan(cs, ema_trend.compute(cs), 2)
        self.assertFalse(any(i >= len(cs) - 6 for i in sigs))
        self.assertIn("fair value gap", state)

    def test_no_signal_against_trend(self):
        cs = smc_buy_candles()
        flat = make_candles([400.0] * 300)              # EMA200 far above price -> no buys allowed
        t = flat[-1].time
        cs = flat + [Candle(t + H * (k + 1), c.open, c.high, c.low, c.close) for k, c in enumerate(cs[300:])]
        sigs, _ = smc.scan(cs, ema_trend.compute(cs), 2)
        self.assertFalse(any(e.side == "BUY" for e in sigs.values()))

    def test_no_lookahead(self):
        """Signals found on a prefix of the data must be identical on the full data."""
        cs = smc_buy_candles()
        ind = ema_trend.compute(cs)
        full, _ = smc.scan(cs, ind, 2)
        part, _ = smc.scan(cs[:-1], ema_trend.compute(cs[:-1]), 2)
        self.assertTrue(all(i in full for i in part))


class DataTests(unittest.TestCase):
    def test_closed_candles_drops_forming_bar(self):
        now = datetime(2026, 12, 10, 8, 30, tzinfo=timezone.utc)
        cs = make_candles([1, 2, 3], end_open=datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc))
        kept = closed_candles(cs, "1h", now)
        self.assertEqual([c.time.hour for c in kept], [6, 7])

    def test_rate_limiter_daily_cap(self):
        rl = RateLimiter(per_minute=10, per_day=2)
        rl.acquire(); rl.acquire()
        with self.assertRaises(ProviderError):
            rl.acquire()
        self.assertEqual(rl.status()["calls_today"], 2)

    def test_rate_limiter_minute_cap_fails_fast_with_short_wait(self):
        rl = RateLimiter(per_minute=1, per_day=100)
        rl.acquire()
        with self.assertRaises(ProviderError):
            rl.acquire(max_wait=0.0)

    def test_twelvedata_parsing_and_header(self):
        p = twelvedata.TwelveDataProvider("KEY")
        resp = {"status": "ok", "values": [
            {"datetime": "2026-12-10 06:00:00", "open": "1.1", "high": "1.2", "low": "1.0", "close": "1.15"},
            {"datetime": "2026-12-10 05:00:00", "open": "1.0", "high": "1.1", "low": "0.9", "close": "1.1"},
        ]}
        with mock.patch.object(twelvedata, "get_json", return_value=resp) as g:
            cs = p.get_candles("EURUSD", "1h", 300)
        self.assertEqual(g.call_args.kwargs["params"]["symbol"], "EUR/USD")
        self.assertEqual(g.call_args.kwargs["headers"]["Authorization"], "apikey KEY")
        self.assertNotIn("apikey", g.call_args.kwargs["params"])
        self.assertEqual([c.time.hour for c in cs], [5, 6])
        self.assertEqual(cs[-1].close, 1.15)

    def test_twelvedata_minute_limit_retries_once(self):
        p = twelvedata.TwelveDataProvider("KEY")
        err = twelvedata.ProviderError("HTTP 429: You have run out of API credits for the current minute.")
        ok = {"status": "ok", "values": [{"datetime": "2026-12-10 06:00:00", "open": "1", "high": "1", "low": "1", "close": "1"}]}
        with mock.patch.object(twelvedata, "get_json", side_effect=[err, ok]), \
             mock.patch.object(p.limiter, "acquire") as acq, \
             mock.patch.object(p.limiter, "fill_minute") as fill:
            cs = p.get_candles("EURUSD", "1h", 10)
        self.assertEqual(len(cs), 1)
        self.assertTrue(fill.called)        # marks the minute as used, so the retry waits for the next one
        self.assertEqual(acq.call_count, 2)

    def test_twelvedata_error_becomes_provider_error(self):
        p = twelvedata.TwelveDataProvider("KEY")
        err = {"status": "error", "code": 403, "message": "XAU/USD is available on Grow plan"}
        with mock.patch.object(twelvedata, "get_json", return_value=err):
            with self.assertRaisesRegex(ProviderError, "Grow"):
                p.get_candles("XAUUSD", "1h", 300)

    def test_missing_key(self):
        with self.assertRaisesRegex(ProviderError, "TWELVEDATA_API_KEY"):
            twelvedata.TwelveDataProvider("").get_candles("EURUSD", "1h", 10)


class FakeProvider(MarketDataProvider):
    def __init__(self, name, candles=None, fail=None):
        self.name, self.candles, self.fail, self.calls = name, candles, fail, 0

    def is_configured(self):
        return True

    def get_candles(self, symbol, interval, count):
        self.calls += 1
        if self.fail and symbol in self.fail:
            raise ProviderError("not on your plan")
        return self.candles


class EngineTests(unittest.TestCase):
    def setUp(self):
        from database import Base, SessionLocal, engine as db_engine
        import signal_engine
        Base.metadata.drop_all(bind=db_engine)
        Base.metadata.create_all(bind=db_engine)
        self.db = SessionLocal()
        self.mod = signal_engine
        # Candles where the most recent closed bar is the BUY signal bar
        full = buy_setup()
        i, _ = first_signal_index(make_candles(full))
        self.candles = make_candles(full[: i + 1])

    def tearDown(self):
        self.db.close()

    def test_scan_stores_signal_once_and_uses_fallback(self):
        from models import Signal
        eng = self.mod.SignalEngine()
        eng.primary = FakeProvider("twelvedata", self.candles, fail={"XAUUSD"})
        eng.fallback = FakeProvider("oanda", self.candles)
        eng.intervals = ["1h"]
        results = {r["symbol"]: r for r in eng.scan(self.db)}
        self.assertEqual(results["XAUUSD"]["provider"], "oanda")
        self.assertEqual(results["EURUSD"]["provider"], "twelvedata")
        for r in results.values():
            self.assertEqual(r["status"], "signal")
            self.assertEqual(r["side"], "BUY")
            self.assertEqual(r["strategy"], ema_trend.strategy_name(r["setup"], "1h"))
            self.assertTrue(r["new"])
        self.assertEqual(self.db.query(Signal).count(), 3)

        # Second scan: served from cache (no new API calls), no duplicate rows
        calls = eng.primary.calls
        results2 = eng.scan(self.db)
        self.assertEqual(eng.primary.calls, calls)
        self.assertTrue(all(r["from_cache"] and r["new"] is False for r in results2))
        self.assertEqual(self.db.query(Signal).count(), 3)

    def test_error_reported_when_all_providers_fail(self):
        eng = self.mod.SignalEngine()
        eng.primary = FakeProvider("twelvedata", self.candles, fail={"XAUUSD", "EURUSD", "USDJPY"})
        eng.fallback = None
        results = eng.scan(self.db)
        self.assertTrue(all(r["status"] == "error" and "not on your plan" in r["error"] for r in results))

    def test_stale_data_creates_no_signal(self):
        from models import Signal
        old = [Candle(c.time - timedelta(days=3), c.open, c.high, c.low, c.close) for c in self.candles]
        eng = self.mod.SignalEngine()
        eng.primary = FakeProvider("twelvedata", old)
        results = eng.scan(self.db)
        self.assertTrue(all(r["status"] == "no_signal" and "note" in r for r in results))
        self.assertEqual(self.db.query(Signal).count(), 0)


    def test_scans_both_timeframes_and_names_strategies(self):
        eng = self.mod.SignalEngine()
        self.assertEqual(eng.intervals, ["1h", "15min"])
        # Build M15 candles with the same prices, ending at the last closed 15-min bar
        last = eng.next_bar_close(interval="15min") - 2 * timedelta(minutes=15)
        fifteen = [Candle(last - timedelta(minutes=15) * (len(self.candles) - 1 - k), c.open, c.high, c.low, c.close)
                   for k, c in enumerate(self.candles)]
        class ByInterval(FakeProvider):
            def get_candles(s, symbol, interval, count):
                s.calls += 1
                return self.candles if interval == "1h" else fifteen
        eng.primary, eng.fallback = ByInterval("twelvedata"), None
        results = eng.scan(self.db)
        self.assertEqual(len(results), 6)
        names = {r["strategy"] for r in results if r.get("strategy")}
        self.assertTrue(any(n.endswith("_H1") for n in names))
        self.assertTrue(any(n.endswith("_M15") for n in names))
        self.assertEqual(eng.primary.calls, 6)

    def test_backfill_scores_history_without_saving(self):
        from models import Signal
        closes = buy_setup() + [buy_setup()[-1] + 0.9 * k for k in range(1, 60)]
        hist = make_candles([100.0] * 400 + closes)   # long flat warmup, then trend + rally
        eng = self.mod.SignalEngine()
        eng.intervals = ["1h"]
        eng.primary, eng.fallback = FakeProvider("twelvedata", hist), None
        b = eng.backfill(days=60)
        self.assertGreater(len(b["signals"]), 0)
        self.assertIn("WOULD", b["note"])
        allrow = [g for g in b["summary"] if g["strategy"] == "ALL"][0]
        self.assertEqual(allrow["signals"], len(b["signals"]))
        self.assertEqual(allrow["wins"] + allrow["losses"] + allrow["open"], allrow["signals"])
        self.assertTrue(all(s["result"] in ("WIN", "LOSS", "OPEN") for s in b["signals"]))
        self.assertEqual(self.db.query(Signal).count(), 0)
        # served from cache: one fetch per symbol only
        calls = eng.primary.calls
        eng.backfill(days=7)
        self.assertEqual(eng.primary.calls, calls)


    def test_inactive_strategy_not_saved(self):
        from models import Signal
        eng = self.mod.SignalEngine()
        eng.intervals, eng.active = ["1h"], {"EMA_Pullback_H4"}
        eng.primary, eng.fallback = FakeProvider("twelvedata", self.candles), None
        results = eng.scan(self.db)
        self.assertTrue(all(r["status"] == "signal" and "ACTIVE_STRATEGIES" in r["note"] for r in results))
        self.assertEqual(self.db.query(Signal).count(), 0)

    def test_htf_filter_blocks_counter_trend(self):
        from models import Signal
        eng = self.mod.SignalEngine()
        eng.intervals, eng.htf = ["1h"], "4h"
        h4_down = make_candles([500 - 0.5 * k for k in range(300)])          # H4 clearly down
        h4_down = [Candle(c.time - H * 3 * (len(h4_down) - 1 - k), c.open, c.high, c.low, c.close)
                   for k, c in enumerate(h4_down)]                            # 4-hour spacing
        class P(FakeProvider):
            def get_candles(s, symbol, interval, count):
                return h4_down if interval == "4h" else self.candles
        eng.primary, eng.fallback = P("twelvedata"), None
        results = eng.scan(self.db)
        self.assertTrue(all(r["status"] == "no_signal" and "skipped" in r["note"] for r in results))
        self.assertEqual(self.db.query(Signal).count(), 0)
        self.assertTrue(all(r["htf_trend"] == "down" for r in results))


class TrackingTests(unittest.TestCase):
    """Auto WIN / LOSS / EXPIRED marking of live signals, and Telegram alerts."""

    def setUp(self):
        from database import Base, SessionLocal, engine as db_engine
        import signal_engine
        Base.metadata.drop_all(bind=db_engine)
        Base.metadata.create_all(bind=db_engine)
        self.db = SessionLocal()
        self.eng = signal_engine.SignalEngine()
        self.eng.intervals = ["1h"]
        self.t0 = datetime(2026, 12, 8, 10, tzinfo=timezone.utc)      # signal candle closed 10:00 UTC

    def tearDown(self):
        self.db.close()

    def _signal(self, side="BUY", entry=100.0, sl=98.0, tp=104.0, tp1=None):
        import json as _json
        from models import Signal, Strategy
        st = Strategy(name="EMA_Trend_H1", is_active=True)
        self.db.add(st); self.db.commit()
        sig = Signal(strategy_id=st.id, symbol="EURUSD", side=side, entry_price=entry, sl_price=sl, tp_price=tp,
                     status="PENDING", timestamp=self.t0,
                     raw_payload=_json.dumps(dict({"source": "signal_engine", "interval": "1h"},
                                                  **({"tp1": tp1, "scale_out_fraction": 0.5} if tp1 else {}))))
        self.db.add(sig); self.db.commit()
        return sig

    def _cache(self, bars):
        cs = [Candle(self.t0 + H * k, 100, hi, lo, 100) for k, (lo, hi) in enumerate(bars)]
        self.eng._cache[("EURUSD", "1h")] = {"provider": "twelvedata", "candles": cs, "fetched_at": self.t0}

    def test_win(self):
        sig = self._signal()
        self._cache([(99, 101), (99.5, 104.5)])
        up = self.eng.track_open(self.db)
        self.assertEqual((up[0]["result"], up[0]["r"]), ("WIN", 2.0))
        self.db.refresh(sig)
        self.assertEqual(sig.status, "WIN")
        self.assertEqual(sig.result_r, 2.0)
        self.assertEqual(sig.exit_price, 104.0)

    def test_loss_and_both_touched_counts_as_loss(self):
        self._signal()
        self._cache([(97, 105)])
        up = self.eng.track_open(self.db)
        self.assertEqual((up[0]["result"], up[0]["r"]), ("LOSS", -1.0))

    def test_sell_win(self):
        self._signal(side="SELL", entry=100, sl=102, tp=96)
        self._cache([(99, 101), (95.5, 100)])
        self.assertEqual(self.eng.track_open(self.db)[0]["result"], "WIN")

    def test_still_open_then_expired(self):
        from config import settings
        sig = self._signal()
        self._cache([(99, 101)] * 3)
        self.assertEqual(self.eng.track_open(self.db), [])
        with mock.patch.object(settings, "signal_expiry_bars", 3):
            up = self.eng.track_open(self.db)
        self.assertEqual(up[0]["result"], "EXPIRED")
        self.assertEqual(up[0]["r"], 0.0)

    def test_candles_before_signal_ignored(self):
        self._signal()
        cs = [Candle(self.t0 - H, 100, 110, 90, 100)]                    # before the signal closed
        self.eng._cache[("EURUSD", "1h")] = {"provider": "x", "candles": cs, "fetched_at": self.t0}
        self.assertEqual(self.eng.track_open(self.db), [])

    def test_live_stats(self):
        self._signal(); self._cache([(99, 105)])
        self.eng.track_open(self.db)
        st = self.eng.live_stats(self.db)
        allrow = [g for g in st["summary"] if g["strategy"] == "ALL"][0]
        self.assertEqual((allrow["wins"], allrow["losses"], allrow["net_r"], allrow["win_rate"]), (1, 0, 2.0, 100.0))

    def test_alerts_sent_when_enabled(self):
        import notifier
        self._signal(); self._cache([(99, 105)])
        tracked = self.eng.track_open(self.db)
        new = [{"symbol": "XAUUSD", "timeframe": "H4", "strategy": "EMA_Pullback_H4", "side": "SELL",
                "entry": 3773.73, "sl": 3797.54, "tp": 3726.12, "bar_close": self.t0, "reason": "test"}]
        with mock.patch.object(notifier, "enabled", return_value=True), \
             mock.patch.object(notifier, "send", return_value=True) as send:
            self.eng._send_alerts(new, tracked)
        texts = [c.args[0] for c in send.call_args_list]
        self.assertEqual(len(texts), 2)
        self.assertIn("SELL XAUUSD", texts[0]); self.assertIn("3797.54", texts[0]); self.assertIn("Not guaranteed", texts[0])
        self.assertIn("UTC+2", texts[0])
        self.assertIn("WIN", texts[1]); self.assertIn("+2.0R", texts[1])

    # ---- scale-out: half at TP1 (1R), stop to entry, rest to TP2 (2R)
    def test_scale_out_tp1_then_breakeven(self):
        sig = self._signal(tp1=102.0)
        self._cache([(99, 102.5)])                                    # reaches TP1
        up = self.eng.track_open(self.db)
        self.assertEqual((up[0]["result"], up[0]["exit"], up[0]["r"]), ("TP1", 102.0, 0.5))
        self.db.refresh(sig)
        self.assertEqual(sig.status, "PENDING")
        self.assertEqual(self.eng.track_open(self.db), [])            # TP1 is reported only once
        self._cache([(99, 102.5), (99.9, 101)])                       # back to entry
        up = self.eng.track_open(self.db)
        self.assertEqual((up[0]["result"], up[0]["r"], up[0]["exit"]), ("WIN", 0.5, 100.0))
        self.db.refresh(sig)
        self.assertEqual((sig.status, sig.result_r, sig.tp1_price), ("WIN", 0.5, 102.0))

    def test_scale_out_tp2(self):
        self._signal(tp1=102.0)
        self._cache([(99, 102.5), (101, 104.5)])
        up = self.eng.track_open(self.db)
        self.assertEqual([(u["result"], u["r"]) for u in up], [("WIN", 1.5)])

    def test_scale_out_stop_before_tp1_is_full_loss(self):
        self._signal(tp1=102.0)
        self._cache([(97.5, 101.9)])
        self.assertEqual(self.eng.track_open(self.db)[0]["r"], -1.0)

    def test_scale_out_entry_dip_in_tp1_candle_does_not_count(self):
        self._signal(tp1=102.0)
        self._cache([(99.5, 102.5), (100.5, 103)])                    # dips below entry only in the TP1 candle
        self.assertEqual(self.eng.track_open(self.db)[0]["result"], "TP1")

    def test_scale_out_sell_then_breakeven(self):
        self._signal(side="SELL", entry=100, sl=102, tp=96, tp1=98)
        self._cache([(97.9, 101), (99, 101)])                        # TP1, then back up through entry
        up = self.eng.track_open(self.db)
        self.assertEqual([(u["result"], u["r"]) for u in up], [("WIN", 0.5)])

    def test_scale_out_expiry_scores_banked_half_plus_rest(self):
        import exits
        cs = [Candle(self.t0 + H * k, o, hi, lo, c) for k, (o, hi, lo, c) in
              enumerate([(100, 102.5, 99.5, 101.5), (101.5, 102, 100.5, 101.0)])]
        out = exits.score(cs, "BUY", 100.0, 98.0, 104.0, 102.0, 0.5, expiry=2)
        self.assertEqual((out["result"], out["r"]), ("EXPIRED", 0.75))       # 0.5 x 1R + 0.5 x 0.5R

    def test_scale_out_alerts(self):
        import notifier
        from config import settings
        new = [{"symbol": "XAUUSD", "timeframe": "H4", "strategy": "EMA_Pullback_H4", "side": "BUY",
                "entry": 3700.0, "sl": 3600.0, "tp": 3900.0, "bar_close": self.t0, "reason": "",
                "tp1": 3800.0, "fraction": 0.5}]
        tracked = [{"symbol": "XAUUSD", "timeframe": "H4", "strategy": "EMA_Pullback_H4", "side": "BUY",
                    "result": "TP1", "entry": 3700.0, "exit": 3800.0, "r": 0.5, "fraction": 0.5}]
        with mock.patch.object(notifier, "enabled", return_value=True), \
             mock.patch.object(settings, "telegram_notify_results", False), \
             mock.patch.object(notifier, "send", return_value=True) as send:
            self.eng._send_alerts(new, tracked)
        texts = [c.args[0] for c in send.call_args_list]
        self.assertEqual(len(texts), 2)
        self.assertIn("TP1   3800.0", texts[0]); self.assertIn("close half", texts[0]); self.assertIn("TP2   3900.0", texts[0])
        self.assertIn("TP1 hit", texts[1]); self.assertIn("move the stop", texts[1]); self.assertIn("3700.0", texts[1])

    def test_scale_out_scope(self):
        import exits
        self.assertTrue(exits.applies("XAUUSD", "4h", "XAUUSD:4h"))
        self.assertFalse(exits.applies("XAUUSD", "1h", "XAUUSD:4h"))
        self.assertFalse(exits.applies("XAUUSD", "4h", ""))
        self.assertTrue(exits.applies("EURUSD", "15min", "all"))
        self.assertEqual(exits.tp1_price("SELL", 3700.0, 3725.5, 2, 1.0), 3674.5)

    def test_no_alerts_when_disabled(self):
        import notifier
        with mock.patch.object(notifier, "send") as send:
            self.eng._send_alerts([{"x": 1}], [])
        send.assert_not_called()

    def test_send_never_raises(self):
        import notifier
        with mock.patch.object(notifier, "enabled", return_value=True), \
             mock.patch.object(notifier, "_call", side_effect=RuntimeError("boom")):
            self.assertFalse(notifier.send("hi"))


class RetireTests(unittest.TestCase):
    """Open signals for a symbol that is no longer scanned are retired, not left OPEN forever."""
    setUp, tearDown, _signal = TrackingTests.setUp, TrackingTests.tearDown, TrackingTests._signal

    def test_retire_unscanned_symbol(self):
        sig = self._signal()                      # EURUSD 1h, open
        self.eng.symbols = ["XAUUSD", "USDJPY"]   # EURUSD switched off
        self.assertEqual(self.eng.retire_unscanned(self.db), 1)
        self.db.refresh(sig)
        self.assertEqual(sig.status, "RETIRED")
        self.assertIn("no longer scanned", sig.result_detail)
        self.assertEqual(self.eng.live_stats(self.db)["open"], 0)
        self.assertEqual(self.eng.live_stats(self.db)["summary"], [])   # not counted as a result

    def test_scanned_symbol_is_kept(self):
        sig = self._signal()
        self.assertEqual(self.eng.retire_unscanned(self.db), 0)       # EURUSD 1h is still scanned in tests
        self.db.refresh(sig)
        self.assertEqual(sig.status, "PENDING")


class FilterTests(unittest.TestCase):
    def test_drop_weekend(self):
        from market_data.base import drop_weekend
        fri = datetime(2026, 12, 4, 20, tzinfo=timezone.utc)                 # Friday 20:00 UTC
        cs = [Candle(fri + H * k, 1, 1, 1, 1) for k in range(52)]           # to Sunday 23:00
        kept = [c.time for c in drop_weekend(cs)]
        self.assertIn(fri, kept)
        self.assertNotIn(fri + H, kept)                                      # Fri 21:00 dropped
        self.assertFalse(any(t.weekday() == 5 for t in kept))
        self.assertIn(datetime(2026, 12, 6, 21, tzinfo=timezone.utc), kept)  # Sunday open kept

    def test_trend_lookup_uses_closed_bars_only(self):
        up = make_candles([100 + 0.5 * k for k in range(260)])
        at = ema_trend.trend_lookup(up, 3600)
        last_close = up[-1].time + H
        self.assertEqual(at(last_close), "up")
        self.assertIsNone(at(up[0].time))


class ApiTests(unittest.TestCase):
    def test_endpoints_without_key(self):
        from fastapi.testclient import TestClient
        import main
        with TestClient(main.app) as client:
            self.assertEqual(client.get("/health").json(), {"status": "ok"})
            s = client.get("/api/engine/status").json()
            self.assertFalse(s["configured"])
            self.assertIn("NOT guaranteed", s["disclaimer"])
            r = client.post("/api/scan")
            self.assertEqual(r.status_code, 400)
            self.assertIn("TWELVEDATA_API_KEY", r.json()["detail"])
            self.assertIn("SignalForge", client.get("/").text)
            self.assertEqual(client.get("/api/signals").status_code, 200)
            self.assertEqual(client.get("/api/backfill").status_code, 400)
            self.assertEqual(client.post("/api/telegram/test").status_code, 400)
            self.assertIn("summary", client.get("/api/signals/stats").json())
            page = client.get("/").text
            self.assertIn("Past signals", page)
            self.assertIn("Trade now", page)
            css = client.get("/static/tradeforge-theme.css")
            self.assertEqual(css.status_code, 200)
            self.assertIn("--grad-primary", css.text)


if __name__ == "__main__":
    unittest.main()

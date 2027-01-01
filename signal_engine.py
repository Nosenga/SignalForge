"""Signal engine: fetch candles -> run strategy -> store new signals.

Runs automatically shortly after each candle closes (see main.py), and on
demand from POST /api/scan. Free-tier friendly: one API call per symbol per
closed candle per timeframe (3 symbols x (24 H1 + 96 M15) = 360 calls/day of
800), with an in-memory cache so "Scan now" and the backfill view don't burn
credits.
"""
import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from config import settings
from market_data import ProviderError, SYMBOLS, INTERVALS, build_provider, closed_candles, drop_weekend, interval_seconds
from market_data.base import is_crypto
from models import Signal, Strategy
from strategies import ema_trend, extra, smc
from positioning import positioning
import exits
import sizing
import explain
import insight
import ml_score
import news
import notifier

log = logging.getLogger("signal_engine")

DISCLAIMER = (
    "Signals are generated automatically from technical indicators and are NOT guaranteed. "
    "Past performance does not predict future results. Check each trade yourself, use a demo "
    "account first, and only risk money you can afford to lose."
)
BACKFILL_NOTE = (
    "Historical signals: what the strategy WOULD have signalled on past candles. They were never "
    "live trades. Win/loss assumes entry at the candle close and ignores spread, slippage and "
    "news gaps, so real results would be worse."
)

# Don't refetch a symbol more often than this when no new candle is available yet...
MIN_REFETCH = timedelta(minutes=5)
# ...or than this when the market looks closed (weekend), to save API credits.
MIN_REFETCH_CLOSED = timedelta(minutes=60)
# Bars skipped at the start of the history so EMA200 has settled before backfill signals.
BACKFILL_WARMUP = 400


def _parse_intervals() -> List[str]:
    raw = settings.signal_intervals or settings.signal_interval or "1h"
    out = []
    for s in raw.split(","):
        s = s.strip()
        if not s:
            continue
        if s not in INTERVALS:
            raise ValueError(f"Unsupported interval {s}; use one of {', '.join(INTERVALS)}")
        out.append(s)
    # Scan the longest timeframe first, so its candles are cached for the trend filter.
    return sorted(out, key=interval_seconds, reverse=True)


class SignalEngine:
    watch: set = frozenset()          # watch-only (UNPROVEN) NAME:SYMBOL entries
    watch_symbols: list = []

    def __init__(self):
        self.intervals = _parse_intervals()
        self.symbols = [s.strip().upper() for s in settings.signal_symbols.split(",") if s.strip()]
        for s in self.symbols:
            if s not in SYMBOLS:
                raise ValueError(f"Unknown symbol {s}; add it to market_data/base.py SYMBOLS")
        ema_trend.SL_ATR_MULT = settings.sl_atr_mult
        ema_trend.RR = settings.risk_reward
        self.active = {s.strip() for s in settings.active_strategies.split(",") if s.strip()}
        # Watch-only tier (UNPROVEN): NAME:SYMBOL pairs, see config.watch_strategies.
        self.watch = {s.strip() for s in settings.watch_strategies.split(",") if ":" in s}
        self.watch_symbols = []
        if settings.watch_all:
            for sym in SYMBOLS:
                if sym not in self.symbols and sym not in self.watch_symbols:
                    self.watch_symbols.append(sym)
        for entry in sorted(self.watch):
            sym = entry.split(":", 1)[1].strip().upper()
            if sym not in SYMBOLS:
                raise ValueError(f"Unknown watch symbol {sym}; add it to market_data/base.py SYMBOLS")
            if sym not in self.symbols and sym not in self.watch_symbols:
                self.watch_symbols.append(sym)
        self.htf = settings.htf_interval if settings.htf_filter else None
        if self.htf and self.htf not in INTERVALS:
            raise ValueError(f"Unsupported HTF_INTERVAL {self.htf}")
        self.primary = build_provider(settings.data_provider)
        self.fallback = build_provider(settings.fallback_provider)
        self._cache: Dict[Tuple[str, str], dict] = {}   # (symbol, interval) -> {provider, candles, fetched_at}
        self._lock = threading.Lock()
        self.last_results: Dict[str, dict] = {}
        self.last_tracked: List[dict] = []
        self._new_alerts: List[dict] = []
        self._pending: list = []
        self.last_scan_at: Optional[datetime] = None
        self.next_scan_at: Optional[datetime] = None

    # ---------------------------------------------------------------- timing
    @staticmethod
    def _step(interval: str) -> timedelta:
        return timedelta(seconds=interval_seconds(interval))

    def next_bar_close(self, now: Optional[datetime] = None, interval: Optional[str] = None) -> datetime:
        """Next candle close of `interval` (default: the shortest configured timeframe)."""
        now = now or datetime.now(timezone.utc)
        interval = interval or min(self.intervals, key=interval_seconds)
        secs = interval_seconds(interval)
        return datetime.fromtimestamp((now.timestamp() // secs + 1) * secs, tz=timezone.utc)

    def _expected_last_bar_open(self, now: datetime, interval: str) -> datetime:
        return self.next_bar_close(now, interval) - 2 * self._step(interval)

    # ------------------------------------------------------------------ data
    def _providers(self):
        return [p for p in (self.primary, self.fallback) if p is not None]

    def is_configured(self) -> bool:
        return any(p.is_configured() for p in self._providers())

    def _get_candles(self, symbol: str, interval: str, now: datetime):
        cached = self._cache.get((symbol, interval))
        if cached:
            last = cached["candles"][-1].time
            have_latest = last >= self._expected_last_bar_open(now, interval)
            market_closed = now - last > 3 * self._step(interval)
            wait = MIN_REFETCH_CLOSED if market_closed else MIN_REFETCH
            if have_latest or now - cached["fetched_at"] < wait:
                return cached["provider"], cached["candles"], True

        errors = []
        for p in self._providers():
            if p.name != "mt5" and symbol not in self.symbols and settings.watch_all \
                    and not any(e.endswith(f":{symbol}") for e in self.watch):
                errors.append(f"{p.name}: scan-everything symbols use MT5 only (saves free API credits)")
                continue
            if p.name == "twelvedata" and interval_seconds(interval) < 900:
                # M5 would need ~576 calls/day for two symbols: more than the free plan's 800 with everything else.
                errors.append("twelvedata: M5 is not fetched from Twelve Data (free plan too small); use DATA_PROVIDER=mt5")
                continue
            try:
                raw = p.get_candles(symbol, interval, ema_trend.FETCH_BARS)
                candles = closed_candles(raw, interval, now)
                if settings.skip_weekend_bars and not is_crypto(symbol):     # crypto trades all weekend
                    candles = drop_weekend(candles)
                self._cache[(symbol, interval)] = {"provider": p.name, "candles": candles, "fetched_at": now}
                return p.name, candles, False
            except ProviderError as e:
                log.warning("%s %s %s failed: %s", p.name, symbol, interval, e)
                errors.append(f"{p.name}: {e}")
        raise ProviderError(" | ".join(errors) or "No data provider configured")

    def is_watch(self, name: str, symbol: Optional[str]) -> bool:
        """True for a watch-only (UNPROVEN) setup on that symbol: in WATCH_STRATEGIES, or anything with WATCH_ALL."""
        if symbol is None or self._proven(name, symbol):
            return False
        return f"{name}:{symbol}" in self.watch or settings.watch_all

    def _listed_watch(self, name: str, symbol: str) -> bool:
        return f"{name}:{symbol}" in self.watch

    def _watch_intervals(self, symbol: str) -> List[str]:
        """Timeframes a watch-only symbol is scanned on: only those of its watch entries (all with WATCH_ALL)."""
        if settings.watch_all:
            return list(self.intervals)
        out = []
        for interval in self.intervals:
            names = [ema_trend.strategy_name(s, interval) for s in ema_trend.SETUP_NAMES]
            names += [smc.strategy_name(interval)] + extra.names_for(interval)
            if any(f"{n}:{symbol}" in self.watch for n in names):
                out.append(interval)
        return out

    def scan_pairs(self) -> List[Tuple[str, str]]:
        """(symbol, interval) pairs to scan: proven symbols on every timeframe, watch-only symbols on theirs."""
        pairs = [(s, i) for i in self.intervals for s in self.symbols]
        pairs += [(s, i) for s in self.watch_symbols for i in self._watch_intervals(s)]
        return pairs

    def is_active(self, name: str, symbol: Optional[str] = None) -> bool:
        """ACTIVE_STRATEGIES entries are a setup name (every symbol) or NAME:SYMBOL (that symbol only).
        Watch-only symbols take only their own WATCH_STRATEGIES entries."""
        if symbol is not None and symbol in self.watch_symbols:
            return settings.watch_all or f"{name}:{symbol}" in self.watch
        return self._proven(name, symbol) or self.is_watch(name, symbol)

    def _proven(self, name: str, symbol: Optional[str] = None) -> bool:
        return not self.active or name in self.active or (symbol is not None and f"{name}:{symbol}" in self.active)

    def _htf_trend(self, symbol: str, interval: str, now: datetime):
        """Return f(time) -> higher-TF trend, or None if no filter applies to this timeframe.

        Raises ProviderError if the filter applies but higher-TF data is unavailable."""
        if not self.htf or interval_seconds(interval) >= interval_seconds(self.htf):
            return None
        _, htf_candles, _ = self._get_candles(symbol, self.htf, now)
        return ema_trend.trend_lookup(htf_candles, interval_seconds(self.htf))

    def _htf_ok(self, trend_at, ev, bar_close: datetime) -> bool:
        if trend_at is None or ev.setup in extra.NO_HTF_FILTER:
            return True
        return trend_at(bar_close) == ("up" if ev.side == "BUY" else "down")

    # ------------------------------------------------------------------ scan
    def scan(self, db: Session) -> List[dict]:
        with self._lock:
            now = datetime.now(timezone.utc)
            self._new_alerts = []
            self._pending = []
            if news.mode() != "off":
                news.calendar.refresh(now)      # at most once an hour; never raises
            results = [self._scan_symbol(db, symbol, interval, now) for symbol, interval in self.scan_pairs()]
            positioning.refresh(self.symbols, now)   # COT at most every 12h, sentiment hourly; never raises
            self._enrich(db, results, now)
            self.retire_unscanned(db, now)
            self.last_scan_at = now
            self.last_results = {f"{r['symbol']}|{r['interval']}": r for r in results}
            tracked = self.track_open(db, now)
            if tracked:
                self.last_tracked = tracked
            self._send_alerts(self._new_alerts, tracked)
            return results

    # ------------------------------------------------------- verdict + why
    def _enrich(self, db: Session, results: List[dict], now: datetime) -> None:
        """After every symbol/timeframe is scanned: add the insight verdict and the explanation to each new
        signal. Runs after saving, so neither can change, hold or block a signal. Never raises."""
        if not self._pending:
            return
        for alert, sig_id, sig_in, news_ctx, interval in self._pending:
            symbol = alert["symbol"]
            try:
                same = [r for r in results if r["symbol"] == symbol and r.get("status") != "error"]
                trends = {r["timeframe"]: r.get("trend") for r in same}
                fired = [{"strategy": r["strategy"], "side": r["side"]} for r in same
                         if r.get("side") and r.get("strategy") and r.get("status") == "signal"]
                fired += [{"strategy": r["smc"]["strategy"], "side": r["smc"]["side"]} for r in same
                          if r.get("smc") and r["smc"].get("signal_id")]
                v = insight.verdict(sig_in, trends, fired, news_ctx, positioning.for_symbol(symbol, now))
            except Exception:
                log.exception("Verdict failed for %s", symbol)
                v = None
            why = explain.explainer.explain(dict(sig_in, insight=[f["text"] for f in v["factors"]] if v else []),
                                            news_ctx)
            ml = self._ml_score(alert, interval)
            sig = db.get(Signal, sig_id)
            if sig is not None:
                payload = sig._payload()
                payload.update({"why": why["why"], "why_caution": why["caution"], "why_source": why["source"]})
                if v:
                    payload["verdict"] = v
                if ml:
                    payload["ml"] = ml
                sig.raw_payload = json.dumps(payload)
            alert.update(why=why["why"], caution=why["caution"], why_source=why["source"],
                         verdict=insight.one_line(v) if v else "",
                         verdict_factors=[f"{f['name']}: {f['text']}" for f in v["factors"]] if v else [],
                         ml=ml_score.one_line(ml))
        db.commit()

    def _ml_score(self, alert: dict, interval: str) -> Optional[dict]:
        """Advisory ML score of a new signal, from the candles it was found on. Never raises."""
        try:
            cached = self._cache.get((alert["symbol"], interval))
            if not cached:
                return None
            step = self._step(interval)
            candles = cached["candles"]
            idx = next((k for k in range(len(candles) - 1, -1, -1)
                        if candles[k].time + step == alert["bar_close"]), None)
            if idx is None:
                return None
            return ml_score.scorer.score(candles, idx, alert["symbol"], interval, alert["strategy"],
                                         alert["side"], alert["entry"], alert["sl"])
        except Exception:
            log.exception("ML score failed for %s", alert.get("symbol"))
            return None

    # ------------------------------------------------------------ alerts
    def _send_alerts(self, new_signals: List[dict], tracked: List[dict]) -> None:
        if not notifier.enabled():
            return
        for a in new_signals:
            watch = a.pop("watch_only", False)
            listed = a.pop("listed_watch", False)
            if watch and not (settings.watch_telegram if listed else settings.watch_all_telegram):
                continue
            notifier.send(("<i>Watch-only: did not pass the backtest.</i>\n" if watch else "")
                          + notifier.signal_message(**a), kind="signal", unproven=watch)
        for t in tracked:
            if t.get("watch_only") and not (settings.watch_telegram if t.get("listed_watch", True)
                                            else settings.watch_all_telegram):
                continue
            if t.get("exit_rule"):              # "close it now": an instruction, sent even without results
                notifier.send(notifier.result_message(
                    t["symbol"], t["timeframe"], t["strategy"], t["side"],
                    t["result"], t["entry"], t["exit"], t["r"], t.get("detail", "")), kind="activity")
            elif t["result"] == "TP1":            # an instruction to act on, so it is sent even without results
                notifier.send(notifier.tp1_message(t["symbol"], t["timeframe"], t["strategy"], t["side"],
                                                   t["entry"], t["exit"], t.get("fraction", 0.5)), kind="activity")
            elif settings.telegram_notify_results:
                notifier.send(notifier.result_message(
                    t["symbol"], t["timeframe"], t["strategy"], t["side"],
                    t["result"], t["entry"], t["exit"], t["r"], t.get("detail", "")), kind="result")

    # ---------------------------------------------------- result tracking
    def track_open(self, db: Session, now: Optional[datetime] = None) -> List[dict]:
        """Mark PENDING engine signals as WIN / LOSS / EXPIRED using candles already in the cache.

        First of SL or TP to be touched after the signal candle; a candle touching both counts
        as a LOSS. Signals saved with a TP1 use the scale-out rules in exits.py, and reaching TP1
        is reported once (result "TP1", the signal stays PENDING). No extra API calls."""
        now = now or datetime.now(timezone.utc)
        updates = []
        for sig in db.query(Signal).filter(Signal.status == "PENDING").all():
            payload = sig._payload()
            interval = payload.get("interval")
            if payload.get("source") != "signal_engine" or interval not in self.intervals:
                continue
            cached = self._cache.get((sig.symbol, interval))
            if not cached:
                continue
            step = self._step(interval)
            opened = sig.timestamp if sig.timestamp.tzinfo else sig.timestamp.replace(tzinfo=timezone.utc)
            after = [c for c in cached["candles"] if c.time >= opened]
            if not after:
                continue
            if payload.get("exit_rule"):
                upd = self._track_exit_rule(sig, payload, cached["candles"], opened, step, interval)
                if upd:
                    updates.append(upd)
                continue
            tp1, frac = payload.get("tp1"), payload.get("scale_out_fraction", settings.scale_out_fraction)
            out = exits.score(after, sig.side, sig.entry_price, sig.sl_price, sig.tp_price, tp1, frac,
                              settings.signal_expiry_bars)
            base = {"id": sig.id, "symbol": sig.symbol, "interval": interval,
                    "timeframe": ema_trend.TF_NAMES.get(interval, interval),
                    "strategy": sig.strategy_name, "side": sig.side, "entry": sig.entry_price,
                    "watch_only": bool(payload.get("watch_only")),
                    "listed_watch": bool(payload.get("listed_watch", True))}
            if out["tp1_index"] is not None and not payload.get("tp1_hit"):
                payload["tp1_hit"] = (after[out["tp1_index"]].time + step).isoformat()
                sig.raw_payload = json.dumps(payload)
                if out["result"] == "OPEN":          # still running: tell the user to bank part and move the stop
                    updates.append(dict(base, result="TP1", exit=tp1, r=round(frac * (
                        abs(tp1 - sig.entry_price) / (abs(sig.entry_price - sig.sl_price) or 1e-12)), 2),
                        fraction=frac, detail="TP1 reached"))
                    log.info("Signal %s %s %s %s: TP1 reached", sig.id, sig.symbol, interval, sig.side)
            if out["result"] == "OPEN":
                continue
            result, exit_price, r = out["result"], out["exit"], out["r"]
            closed = after[out["index"]].time + step
            payload["result"] = {"status": result, "exit": exit_price, "r": r, "at": closed.isoformat(),
                                 "detail": out["detail"]}
            sig.raw_payload = json.dumps(payload)
            sig.status = result
            sig.closed_at = closed
            updates.append(dict(base, result=result, exit=exit_price, r=r, detail=out["detail"]))
            log.info("Signal %s %s %s %s: %s (%+.2fR)", sig.id, sig.symbol, interval, sig.side, result, r)
        if updates or db.dirty:
            db.commit()
        return updates

    def _track_exit_rule(self, sig, payload, candles, opened, step, interval) -> Optional[dict]:
        """No-stop setups (SMA50_Trend): close at the next open after a daily close at or below the average.
        The result is counted at that exit candle's close (the closest price known when the rule fires),
        in R of the reference stop distance. WIN if above the entry after the move, else LOSS."""
        k = next((j for j, c in enumerate(candles) if c.time >= opened), None)
        if k is None:
            return None
        j = extra.sma_exit(candles, k - 1)
        if j is None:
            return None
        exit_price = candles[j].close
        risk = abs(sig.entry_price - sig.sl_price) or 1e-12
        sign = 1 if sig.side == "BUY" else -1
        r = round(sign * (exit_price - sig.entry_price) / risk, 2)
        result = "WIN" if r > 0 else "LOSS"
        closed = candles[j].time + step
        detail = payload["exit_rule"]
        payload["result"] = {"status": result, "exit": exit_price, "r": r, "at": closed.isoformat(), "detail": detail}
        sig.raw_payload, sig.status, sig.closed_at = json.dumps(payload), result, closed
        log.info("Signal %s %s %s: exit rule fired, %s (%+.2fR)", sig.id, sig.symbol, interval, result, r)
        return {"id": sig.id, "symbol": sig.symbol, "interval": interval,
                "timeframe": ema_trend.TF_NAMES.get(interval, interval), "strategy": sig.strategy_name,
                "side": sig.side, "entry": sig.entry_price, "watch_only": bool(payload.get("watch_only")),
                "listed_watch": bool(payload.get("listed_watch", True)), "result": result, "exit": exit_price,
                "r": r, "detail": "EXIT NOW: " + detail, "exit_rule": True}

    def retire_unscanned(self, db: Session, now: Optional[datetime] = None) -> int:
        """Close open engine signals for a symbol or timeframe that is no longer scanned (e.g. EURUSD after it
        was switched off). Nothing can track them any more, so they would otherwise stay OPEN forever.
        They are marked RETIRED and left out of results. Returns how many were retired."""
        now = now or datetime.now(timezone.utc)
        n = 0
        pairs = set(self.scan_pairs())
        for sig in db.query(Signal).filter(Signal.status == "PENDING").all():
            payload = sig._payload()
            if payload.get("source") != "signal_engine":
                continue
            if (sig.symbol, payload.get("interval")) in pairs:
                continue
            payload["result"] = {"status": "RETIRED", "at": now.isoformat(),
                                 "detail": f"{sig.symbol} {payload.get('interval')} is no longer scanned"}
            sig.raw_payload, sig.status, sig.closed_at = json.dumps(payload), "RETIRED", now
            n += 1
        if n:
            db.commit()
            log.info("Retired %d open signal(s) for symbols/timeframes that are no longer scanned", n)
        return n

    def live_stats(self, db: Session) -> dict:
        """Results of real (not backfilled) signals that were auto-tracked."""
        groups: Dict[str, dict] = {}
        open_count = 0
        for sig in db.query(Signal).all():
            if sig.status == "PENDING":
                open_count += 1
                continue
            if sig.status not in ("WIN", "LOSS", "EXPIRED"):
                continue
            # Watch-only (UNPROVEN) results are kept apart and never mixed into "ALL".
            keys = ((f"{sig.strategy_name} {sig.symbol} (unproven)", "UNPROVEN") if sig._payload().get("watch_only")
                    else (sig.strategy_name, "ALL"))
            for key in keys:
                g = groups.setdefault(key, {"strategy": key, "signals": 0, "wins": 0, "losses": 0, "expired": 0, "net_r": 0.0})
                g["signals"] += 1
                g["wins"] += sig.status == "WIN"
                g["losses"] += sig.status == "LOSS"
                g["expired"] += sig.status == "EXPIRED"
                g["net_r"] += sig.result_r or 0.0
        out = []
        for g in groups.values():
            decided = g["wins"] + g["losses"]
            g["win_rate"] = round(100 * g["wins"] / decided, 1) if decided else None
            g["net_r"] = round(g["net_r"], 1)
            out.append(g)
        out.sort(key=lambda g: ("unproven" in g["strategy"] or g["strategy"] == "UNPROVEN",
                                g["strategy"] in ("ALL", "UNPROVEN"), g["strategy"]))
        return {"open": open_count, "summary": out}

    def verdict_stats(self, db: Session) -> dict:
        """How signals did, grouped by their insight verdict. Only tracked (not HELD) signals count."""
        groups: Dict[str, dict] = {}
        for sig in db.query(Signal).filter(Signal.status.in_(("WIN", "LOSS", "EXPIRED"))).all():
            label = (sig._payload().get("verdict") or {}).get("label")
            if not label:
                continue
            g = groups.setdefault(label, {"verdict": label, "signals": 0, "wins": 0, "losses": 0, "net_r": 0.0})
            g["signals"] += 1
            g["wins"] += sig.status == "WIN"
            g["losses"] += sig.status == "LOSS"
            g["net_r"] += sig.result_r or 0.0
        order = {"Supportive": 0, "Mixed": 1, "Cautious": 2}
        out = []
        for g in sorted(groups.values(), key=lambda g: order.get(g["verdict"], 9)):
            decided = g["wins"] + g["losses"]
            g["win_rate"] = round(100 * g["wins"] / decided, 1) if decided else None
            g["net_r"] = round(g["net_r"], 1)
            g["avg_r"] = round(g["net_r"] / g["signals"], 2) if g["signals"] else None
            out.append(g)
        return {"groups": out, "note": "Advisory only. Trust the verdict only if Supportive clearly beats "
                                       "Cautious over many signals (50+ each); a few weeks is a small sample."}

    def ml_stats(self, db: Session) -> dict:
        """How signals did, grouped by their ML score band, with the predicted vs actual win rate.
        Only tracked (not HELD) signals with a score count."""
        groups: Dict[str, dict] = {}
        for sig in db.query(Signal).filter(Signal.status.in_(("WIN", "LOSS", "EXPIRED"))).all():
            ml = sig._payload().get("ml") or {}
            if ml.get("p") is None:
                continue
            for key in (ml["band"], "ALL"):
                g = groups.setdefault(key, {"band": key, "signals": 0, "wins": 0, "losses": 0, "net_r": 0.0,
                                            "p_sum": 0.0})
                g["signals"] += 1
                g["wins"] += sig.status == "WIN"
                g["losses"] += sig.status == "LOSS"
                g["net_r"] += sig.result_r or 0.0
                g["p_sum"] += ml["p"]
        order = {"High": 0, "Mid": 1, "Low": 2, "ALL": 3}
        out = []
        for g in sorted(groups.values(), key=lambda g: order.get(g["band"], 9)):
            decided = g["wins"] + g["losses"]
            g["win_rate"] = round(100 * g["wins"] / decided, 1) if decided else None
            g["predicted_win_rate"] = round(100 * g.pop("p_sum") / g["signals"], 1)
            g["net_r"] = round(g["net_r"], 1)
            g["avg_r"] = round(g["net_r"] / g["signals"], 2) if g["signals"] else None
            out.append(g)
        return {"groups": out, "model": ml_score.scorer.status(),
                "note": "Advisory only, never blocks a signal. The model was a coin flip on past data. Believe it "
                        "only if High clearly beats Low over many closed signals (50+ each)."}

    def _get_strategy(self, db: Session, name: str) -> Strategy:
        s = db.query(Strategy).filter(Strategy.name == name).first()
        if not s:
            s = Strategy(name=name, is_active=True)
            db.add(s)
            db.commit()
            db.refresh(s)
        return s

    def _scan_symbol(self, db: Session, symbol: str, interval: str, now: datetime) -> dict:
        step = self._step(interval)
        result = {
            "symbol": symbol,
            "interval": interval,
            "timeframe": ema_trend.TF_NAMES.get(interval, interval),
            "scanned_at": now.isoformat(),
        }
        digits = SYMBOLS[symbol]["digits"]
        try:
            provider, candles, from_cache = self._get_candles(symbol, interval, now)
            if len(candles) < ema_trend.MIN_BARS:
                raise ValueError(f"Need at least {ema_trend.MIN_BARS} closed candles, got {len(candles)}")
            ind = ema_trend.compute(candles)
            last = len(candles) - 1
            ev = ema_trend.evaluate_at(candles, digits, last, ind)
            smc_sigs, smc_state = smc.scan(candles, ind, digits, start=max(0, last - 200))
            extra_sigs = [(x, n) for i, x, n in extra.scan(candles, extra.compute(candles, ind), digits, interval,
                                                           start=last) if i == last]
            trend_at = self._htf_trend(symbol, interval, now)
        except (ProviderError, ValueError) as e:
            result.update(status="error", error=str(e))
            return result

        bar_close = ev.bar_time + step
        stale = now - bar_close > 2 * step
        result.update(
            provider=provider,
            from_cache=from_cache,
            bar_close=bar_close.isoformat(),
            trend=ev.trend,
            indicators=ev.indicators,
            reason=ev.reason,
            smc_state=smc_state,
            status="signal" if ev.side else "no_signal",
        )
        if stale:
            result["note"] = "Latest candle is old (market closed?), so no new signal is created."
        if trend_at is not None:
            result["htf_trend"] = trend_at(bar_close)
        htf_name = ema_trend.TF_NAMES.get(self.htf, self.htf)
        skipped = []
        if ev.side and not self._htf_ok(trend_at, ev, bar_close):
            skipped.append(f"EMA {ev.side} skipped: {htf_name} trend is not {'up' if ev.side == 'BUY' else 'down'}")
            ev.side = None
            result["status"] = "no_signal"
        if last in smc_sigs and not self._htf_ok(trend_at, smc_sigs[last], bar_close):
            skipped.append(f"SMC {smc_sigs[last].side} skipped: {htf_name} trend disagrees")
            smc_sigs.pop(last)
        if skipped:
            result["note"] = "; ".join(skipped + ([result["note"]] if result.get("note") else []))

        # SMC signal on the last closed candle (stored as its own strategy)
        smc_ev = smc_sigs.get(last)
        if smc_ev:
            smc_name = smc.strategy_name(interval)
            result["smc"] = {"side": smc_ev.side, "strategy": smc_name, "entry": smc_ev.entry,
                             "sl": smc_ev.sl, "tp": smc_ev.tp, "reason": smc_ev.reason}
            if not stale:
                result["smc"].update(self._store(db, symbol, interval, smc_ev, smc_name, provider, step,
                                                 result.get("htf_trend")))
                result["status"] = "signal"

        # Extra setups (strategies/extra.py), each stored as its own strategy. Most are off: only
        # setups that passed reports/strategy_study.md are in ACTIVE_STRATEGIES.
        for x_ev, x_name in extra_sigs:
            if not self._htf_ok(trend_at, x_ev, bar_close):
                skip = f"{x_name} {x_ev.side} skipped: {htf_name} trend disagrees"
                result["note"] = "; ".join([skip] + ([result["note"]] if result.get("note") else []))
                continue
            x = {"side": x_ev.side, "strategy": x_name, "entry": x_ev.entry, "sl": x_ev.sl, "tp": x_ev.tp,
                 "reason": x_ev.reason}
            if not stale:
                x.update(self._store(db, symbol, interval, x_ev, x_name, provider, step, result.get("htf_trend")))
                if x.get("signal_id"):
                    result["status"] = "signal"
            result.setdefault("extra", []).append(x)

        if not ev.side:
            return result

        name = ema_trend.strategy_name(ev.setup, interval)
        result.update(side=ev.side, setup=ev.setup, strategy=name, entry=ev.entry, sl=ev.sl, tp=ev.tp)
        if stale:
            result["status"] = "no_signal"
            return result
        result.update(self._store(db, symbol, interval, ev, name, provider, step, result.get("htf_trend")))
        return result

    def _store(self, db: Session, symbol: str, interval: str, ev, name: str, provider: str, step: timedelta,
               htf_trend: Optional[str] = None) -> dict:
        """Save a signal for the candle that just closed (deduped). Returns {signal_id, new} or a note.

        New signals get a news check (news.py) and a plain-English explanation (explain.py). In
        NEWS_GUARD=hold mode a signal inside a news window is saved as HELD: it is shown and
        alerted as "don't enter", but never tracked. The explanation can't change the signal."""
        bar_close = ev.bar_time + step
        if not self.is_active(name, symbol):
            return {"note": f"{name} is not in ACTIVE_STRATEGIES for {symbol}, so the signal was not saved."}
        strategy = self._get_strategy(db, name)
        if not strategy.is_active:
            return {"note": f"{name} is disabled, so the signal was not saved."}

        scale = {}
        if exits.applies(symbol, interval):
            scale = {"tp1": exits.tp1_price(ev.side, ev.entry, ev.sl, SYMBOLS[symbol]["digits"]),
                     "scale_out_fraction": settings.scale_out_fraction}

        existing = db.query(Signal).filter(
            Signal.strategy_id == strategy.id,
            Signal.symbol == symbol,
            Signal.timestamp == bar_close,
        ).first()
        if existing:
            return {"signal_id": existing.id, "new": False}

        timeframe = ema_trend.TF_NAMES.get(interval, interval)
        watch = self.is_watch(name, symbol)
        digits = SYMBOLS[symbol]["digits"]
        exit_rule = extra.EXIT_RULE.get(ev.setup)
        if exit_rule:                       # no target in the rule: no ladder
            tps = []
        elif ev.setup == "ny_sweep":        # its own 1.5R target
            tps = [{"name": "TP", "r": extra.NY_RR, "price": ev.tp}]
        else:
            tps = sizing.tp_ladder(ev.side, ev.entry, ev.sl, digits, sizing.parse_levels(settings.tp_r_levels))
        size = self._size(symbol, abs(ev.entry - ev.sl))
        news_ctx = news.calendar.check(symbol, bar_close)
        held = news_ctx["hold"]
        sig_in = {
            "symbol": symbol, "timeframe": timeframe, "strategy": name, "side": ev.side, "setup": ev.setup,
            "entry": ev.entry, "sl": ev.sl, "tp": ev.tp, "tp1": scale.get("tp1"), "reason": ev.reason,
            "indicators": ev.indicators, "htf_trend": htf_trend,
        }
        why = explain.rule_based(sig_in, news_ctx)       # replaced by _enrich once the scan is complete

        sig = Signal(
            strategy_id=strategy.id,
            symbol=symbol,
            side=ev.side,
            entry_price=ev.entry,
            sl_price=ev.sl,
            tp_price=ev.tp,
            entry_type="market",
            lot_size=size["lot"] if size else settings.default_lot_size,
            status="HELD" if held else "PENDING",
            timestamp=bar_close,
            raw_payload=json.dumps(dict({
                "source": "signal_engine",
                "provider": provider,
                "interval": interval,
                "setup": ev.setup,
                "indicators": ev.indicators,
                "reason": ev.reason,
                "news": {k: news_ctx[k] for k in ("status", "note", "blocking", "upcoming")},
                "why": why["why"], "why_caution": why["caution"], "why_source": why["source"],
                **({"watch_only": True, "listed_watch": self._listed_watch(name, symbol)} if watch else {}),
                "tps": tps, **({"sizing": size} if size else {}),
                **({"exit_rule": exit_rule} if exit_rule else {}),
            }, **scale)),
        )
        db.add(sig)
        db.commit()
        db.refresh(sig)
        log.info("New %s %s signal %s %s @ %s (SL %s, TP %s)%s", name, ev.side, symbol, interval, ev.entry, ev.sl,
                 ev.tp, " HELD for news" if held else "")
        alert = {
            "symbol": symbol, "timeframe": timeframe, "strategy": name,
            "side": ev.side, "entry": ev.entry, "sl": ev.sl, "tp": ev.tp, "bar_close": bar_close, "reason": ev.reason,
            "tp1": scale.get("tp1"), "fraction": settings.scale_out_fraction,
            "why": why["why"], "caution": why["caution"], "why_source": why["source"],
            "news_note": news_ctx["note"], "held": held, "watch_only": watch, "tps": tps, "size": size,
            "exit_rule": exit_rule or "",
            "listed_watch": watch and self._listed_watch(name, symbol),
        }
        self._new_alerts.append(alert)
        self._pending.append((alert, sig.id, sig_in, news_ctx, interval))
        out = {"signal_id": sig.id, "new": True}
        if news_ctx["note"]:
            out["news"] = news_ctx["note"]
        if held:
            out["held"] = True
        return out

    def _size(self, symbol: str, dist: float) -> Optional[dict]:
        """Suggested lot for RISK_PERCENT of the balance (sizing.py). Needs MT5 for tick value. Never raises."""
        try:
            prov = next((p for p in self._providers() if hasattr(p, "sizing_info")), None)
            if prov is None:
                return None
            info = prov.sizing_info(symbol)
            balance = settings.account_balance or info["balance"]
            out = sizing.lot_size(balance, settings.risk_percent, dist, info["tick_value"], info["tick_size"],
                                  info["vol_min"], info["vol_step"], info["vol_max"])
            if out:
                out.update(currency=info["currency"], balance=round(balance, 2))
            return out
        except Exception as e:                     # sizing is a nice-to-have; a signal never fails because of it
            log.warning("Lot sizing failed for %s: %s", symbol, e)
            return None

    # -------------------------------------------------------------- backfill
    def backfill(self, days: Optional[int] = None) -> dict:
        """Run the strategy over past candles (no DB writes) and score each signal by what happened next."""
        days = max(1, min(days or settings.backfill_days, 90))
        with self._lock:
            now = datetime.now(timezone.utc)
            since = now - timedelta(days=days)
            signals, errors, coverage = [], [], {}
            for interval in self.intervals:
                step = self._step(interval)
                for symbol in self.symbols:
                    try:
                        provider, candles, _ = self._get_candles(symbol, interval, now)
                    except ProviderError as e:
                        errors.append({"symbol": symbol, "interval": interval, "error": str(e)})
                        continue
                    digits = SYMBOLS[symbol]["digits"]
                    warmup = min(BACKFILL_WARMUP, max(ema_trend.MIN_BARS, len(candles) // 3))
                    if len(candles) <= warmup:
                        errors.append({"symbol": symbol, "interval": interval, "error": "Not enough history"})
                        continue
                    ind = ema_trend.compute(candles)
                    smc_sigs, _ = smc.scan(candles, ind, digits, start=warmup)
                    extra_at: Dict[int, list] = {}
                    for i, x_ev, x_name in extra.scan(candles, extra.compute(candles, ind), digits, interval,
                                                      start=warmup):
                        extra_at.setdefault(i, []).append((x_ev, x_name))
                    try:
                        trend_at = self._htf_trend(symbol, interval, now)
                    except ProviderError as e:
                        errors.append({"symbol": symbol, "interval": interval, "error": f"trend filter: {e}"})
                        continue
                    first = None
                    for i in range(warmup, len(candles)):
                        if candles[i].time + step < since:
                            continue
                        first = first or candles[i].time
                        found = []
                        ev = ema_trend.evaluate_at(candles, digits, i, ind)
                        if ev.side:
                            found.append((ev, ema_trend.strategy_name(ev.setup, interval)))
                        if i in smc_sigs:
                            found.append((smc_sigs[i], smc.strategy_name(interval)))
                        found += extra_at.get(i, [])
                        for ev, name in found:
                            if not self._htf_ok(trend_at, ev, candles[i].time + step):
                                continue
                            tp1 = (exits.tp1_price(ev.side, ev.entry, ev.sl, digits)
                                   if exits.applies(symbol, interval) else None)
                            if ev.setup in extra.EXIT_RULE:
                                j = extra.sma_exit(candles, i)
                                rr = None if j is None else round(
                                    (candles[j].close - ev.entry) / (abs(ev.entry - ev.sl) or 1e-12)
                                    * (1 if ev.side == "BUY" else -1), 2)
                                out = {"result": "OPEN" if j is None else ("WIN" if rr > 0 else "LOSS"), "r": rr or 0.0,
                                       "closed_time": None if j is None else candles[j].time}
                            elif tp1 is None:
                                out = ema_trend.outcome(candles, i, ev)
                                if out["result"] == "WIN":      # setups with their own target (NY_Sweep 1.5R)
                                    out["r"] = round(abs(ev.tp - ev.entry) / (abs(ev.entry - ev.sl) or 1e-12), 2)
                            else:
                                sc = exits.score(candles[i + 1:], ev.side, ev.entry, ev.sl, ev.tp, tp1,
                                                 settings.scale_out_fraction)
                                out = {"result": sc["result"], "r": sc["r"],
                                       "closed_time": candles[i + 1 + sc["index"]].time if sc["index"] is not None
                                       else None}
                            signals.append({
                                "symbol": symbol,
                                "interval": interval,
                                "timeframe": ema_trend.TF_NAMES.get(interval, interval),
                                "strategy": name,
                                "active": self.is_active(name, symbol),
                                "setup": ev.setup,
                                "side": ev.side,
                                "entry": ev.entry,
                                "sl": ev.sl,
                                "tp": ev.tp,
                                "tp1": tp1,
                                "time": (ev.bar_time + step).isoformat(),
                                "result": out["result"],
                                "r": out["r"],
                                "closed_time": (out["closed_time"] + step).isoformat() if out["closed_time"] else None,
                                "reason": ev.reason,
                                "provider": provider,
                            })
                    if first:
                        coverage[f"{symbol}|{interval}"] = first.isoformat()

        signals.sort(key=lambda s: s["time"], reverse=True)
        return {
            "days": days,
            "note": BACKFILL_NOTE,
            "disclaimer": DISCLAIMER,
            "summary": _summarize(signals),
            "settings": {"sl_atr_mult": ema_trend.SL_ATR_MULT, "risk_reward": ema_trend.RR,
                         "htf_filter": self.htf, "skip_weekend_bars": settings.skip_weekend_bars},
            "coverage_from": coverage,
            "signals": signals,
            "errors": errors,
        }

    # ---------------------------------------------------------------- status
    def quotes(self, symbols) -> dict:
        """Latest bid/ask for known symbols from the first provider that has live quotes (MT5). Never raises."""
        symbols = [x for x in dict.fromkeys(symbols) if x in SYMBOLS][:40]
        for p in self._providers():
            if not hasattr(p, "quotes"):
                continue
            try:
                return {"source": p.name, "quotes": p.quotes(symbols)}
            except Exception as e:  # MT5 closed, etc.
                return {"source": p.name, "quotes": {}, "error": str(e)}
        return {"source": None, "quotes": {}}

    def status(self) -> dict:
        return {
            "configured": self.is_configured(),
            "primary_provider": self.primary.name if self.primary else None,
            "fallback_provider": self.fallback.name if self.fallback else None,
            "usage": {p.name: p.usage() for p in self._providers()},
            "symbols": self.symbols,
            "watch_symbols": self.watch_symbols,
            "watch_strategies": sorted(self.watch),
            "intervals": self.intervals,
            "strategies": sorted(
                [ema_trend.strategy_name(s, i) for s in ema_trend.SETUP_NAMES for i in self.intervals]
                + [smc.strategy_name(i) for i in self.intervals]
                + [n for i in self.intervals for n in extra.names_for(i)]
            ),
            "active_strategies": sorted(self.active) or "all",
            "htf_filter": self.htf,
            "sl_atr_mult": ema_trend.SL_ATR_MULT,
            "risk_reward": ema_trend.RR,
            "auto_scan": settings.auto_scan,
            "telegram": notifier.enabled(),
            "news": news.calendar.status(self.symbols),
            "llm": explain.explainer.status(),
            "ml": ml_score.scorer.status(),
            "positioning": positioning.status(),
            "last_tracked": self.last_tracked,
            "last_scan_at": self.last_scan_at.isoformat() if self.last_scan_at else None,
            "next_scan_at": self.next_scan_at.isoformat() if self.next_scan_at else None,
            "last_results": list(self.last_results.values()),
            "disclaimer": DISCLAIMER,
        }


def _summarize(signals: List[dict]) -> List[dict]:
    groups: Dict[str, dict] = {}
    for s in signals:
        for key in (s["strategy"], "ALL") + (("ACTIVE",) if s.get("active", True) else ()):
            g = groups.setdefault(key, {"strategy": key, "signals": 0, "wins": 0, "losses": 0, "open": 0, "net_r": 0.0})
            g["signals"] += 1
            g["wins"] += s["result"] == "WIN"
            g["losses"] += s["result"] == "LOSS"
            g["open"] += s["result"] == "OPEN"
            g["net_r"] += s["r"]
    out = []
    for g in groups.values():
        closed = g["wins"] + g["losses"]
        g["win_rate"] = round(100 * g["wins"] / closed, 1) if closed else None
        g["net_r"] = round(g["net_r"], 1)
        out.append(g)
    for g in out:
        g["active"] = g["strategy"] in ("ACTIVE", "ALL") or any(
            s["strategy"] == g["strategy"] and s.get("active", True) for s in signals)
    out.sort(key=lambda g: (g["strategy"] in ("ACTIVE", "ALL"), g["strategy"] == "ALL", g["strategy"]))
    return out


engine = SignalEngine()

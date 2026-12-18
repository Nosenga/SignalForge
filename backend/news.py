"""News guard (free): flags or holds back signals around high-impact economic news.

Data: ForexFactory's free weekly calendar JSON (no key, no account). It is fetched at most
once an hour and kept on disk, so restarts don't refetch. If the feed is down or refuses
the request, signals still go out, with a note telling you to check the calendar yourself.

Which currencies matter: the two halves of the symbol, minus metals. XAUUSD -> USD,
USDJPY -> USD + JPY, EURUSD -> EUR + USD.

Settings (backend/.env): NEWS_GUARD (hold | flag | off), NEWS_IMPACTS, NEWS_BEFORE_MINUTES,
NEWS_AFTER_MINUTES, NEWS_LOOKAHEAD_HOURS. See SIGNALS.md.
"""
import json
import logging
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

from config import settings

log = logging.getLogger("news")

FEEDS = [
    "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
    "https://nfs.faireconomy.media/ff_calendar_nextweek.json",   # often missing; that's fine
]
CACHE_FILE = Path(__file__).parent / "news_cache.json"
REFRESH = timedelta(hours=1)          # the feed asks clients not to poll it often
RETRY_AFTER_FAIL = timedelta(minutes=15)
METALS = {"XAU", "XAG", "XPT", "XPD"}


def mode() -> str:
    m = (settings.news_guard or "off").strip().lower()
    return m if m in ("hold", "flag") else "off"


INDEX_CURRENCIES = {"GER40": ["EUR"], "FRA40": ["EUR"], "HK50": ["HKD", "CNY"], "JP225": ["JPY"],
                    "USA100": ["USD"], "USA30": ["USD"], "USA500": ["USD"], "USOIL": ["USD"], "UKOIL": ["USD"]}   # stock indices -> the news that moves them


def currencies(symbol: str) -> List[str]:
    s = symbol.upper()
    if s in INDEX_CURRENCIES:
        return list(INDEX_CURRENCIES[s])
    out = [c for c in (s[:3], s[3:6]) if len(c) == 3 and c not in METALS]
    return out


def _impacts() -> set:
    return {i.strip().lower() for i in settings.news_impacts.split(",") if i.strip()}


def _parse(items) -> List[dict]:
    events = []
    for it in items if isinstance(items, list) else []:
        try:
            t = datetime.fromisoformat(str(it["date"]))
        except (KeyError, ValueError, TypeError):
            continue
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        events.append({
            "title": str(it.get("title", "")).strip(),
            "currency": str(it.get("country", "")).upper(),
            "impact": str(it.get("impact", "")),
            "time": t.astimezone(timezone.utc),
            "forecast": it.get("forecast") or "",
            "previous": it.get("previous") or "",
        })
    return events


class Calendar:
    def __init__(self, cache_file: Path = CACHE_FILE):
        self.cache_file = cache_file
        self.events: List[dict] = []
        self.fetched_at: Optional[datetime] = None
        self.last_try: Optional[datetime] = None
        self.error: Optional[str] = None
        self._lock = threading.Lock()
        self._load_disk()

    # ---------------------------------------------------------------- storage
    def _load_disk(self):
        try:
            raw = json.loads(self.cache_file.read_text(encoding="utf-8"))
            self.events = _parse(raw.get("events"))
            self.fetched_at = datetime.fromisoformat(raw["fetched_at"])
        except (OSError, ValueError, KeyError, TypeError):
            self.events, self.fetched_at = [], None

    def _save_disk(self, items):
        try:
            self.cache_file.write_text(json.dumps({"fetched_at": self.fetched_at.isoformat(), "events": items}),
                                       encoding="utf-8")
        except OSError as e:
            log.warning("Could not save news cache: %s", e)

    # ---------------------------------------------------------------- network
    @staticmethod
    def _download(url: str, timeout: float = 10):
        req = urllib.request.Request(url, headers={"User-Agent": "SignalForge/1.0 (personal signal tool)"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
        try:
            return json.loads(body)
        except ValueError:
            # The feed answers with an HTML "Request Denied" page when polled too often.
            raise RuntimeError("calendar feed did not return JSON (rate-limited?)")

    def refresh(self, now: Optional[datetime] = None, force: bool = False) -> bool:
        """Refetch if the copy is older than an hour. Never raises. Returns True if data is usable."""
        now = now or datetime.now(timezone.utc)
        with self._lock:
            fresh = self.fetched_at and now - self.fetched_at < REFRESH
            recently_failed = self.last_try and self.error and now - self.last_try < RETRY_AFTER_FAIL
            if not force and (fresh or recently_failed):
                return self.usable(now)
            self.last_try = now
            items, errors = [], []
            for i, url in enumerate(FEEDS):
                try:
                    data = self._download(url)
                    if isinstance(data, list):
                        items += data
                except (urllib.error.URLError, OSError, RuntimeError, ValueError) as e:
                    if i == 0:                  # the next-week feed is optional
                        errors.append(str(getattr(e, "reason", e)))
            if errors or not items:
                self.error = "; ".join(errors) or "calendar feed returned no events"
                log.warning("News calendar fetch failed: %s", self.error)
                return self.usable(now)
            self.events = _parse(items)
            self.fetched_at, self.error = now, None
            self._save_disk(items)
            log.info("News calendar updated: %d events", len(self.events))
            return True

    def usable(self, now: Optional[datetime] = None) -> bool:
        """An old copy still works for a few days: event times don't change much."""
        now = now or datetime.now(timezone.utc)
        return bool(self.events) and self.fetched_at is not None and now - self.fetched_at < timedelta(days=3)

    # ---------------------------------------------------------------- queries
    def relevant(self, symbol: str, start: datetime, end: datetime) -> List[dict]:
        cur, imp = set(currencies(symbol)), _impacts()
        return sorted((e for e in self.events
                       if e["currency"] in cur and e["impact"].lower() in imp and start <= e["time"] <= end),
                      key=lambda e: e["time"])

    def check(self, symbol: str, at: datetime, now: Optional[datetime] = None) -> dict:
        """News context for a signal whose candle closed at `at`.

        Returns {"status": "clear" | "blocked" | "unknown" | "off", "hold": bool,
                 "blocking": [events inside the window], "upcoming": [events in the lookahead],
                 "note": short plain-English line}."""
        m = mode()
        if m == "off":
            return {"status": "off", "hold": False, "blocking": [], "upcoming": [], "note": ""}
        self.refresh(now)
        if not self.usable(now):
            return {"status": "unknown", "hold": False, "blocking": [], "upcoming": [],
                    "note": "News calendar unavailable, so check ForexFactory for big news before entering."}
        before = timedelta(minutes=settings.news_before_minutes)
        after = timedelta(minutes=settings.news_after_minutes)
        blocking = self.relevant(symbol, at - after, at + before)
        upcoming = [e for e in self.relevant(symbol, at, at + timedelta(hours=settings.news_lookahead_hours))
                    if e not in blocking]
        hold = bool(blocking) and m == "hold"
        if blocking:
            e = blocking[0]
            note = f"{describe(e, at)}: {'signal held back' if hold else 'enter with extra care'}."
        elif upcoming:
            note = f"Heads-up: {describe(upcoming[0], at)}."
        else:
            note = f"No {'/'.join(sorted(_impacts())).lower()}-impact news for {'/'.join(currencies(symbol))} " \
                   f"in the next {settings.news_lookahead_hours:g}h."
        return {"status": "blocked" if blocking else "clear", "hold": hold,
                "blocking": [public(e) for e in blocking], "upcoming": [public(e) for e in upcoming],
                "note": note}

    def status(self, symbols: List[str], now: Optional[datetime] = None) -> dict:
        now = now or datetime.now(timezone.utc)
        out = {"mode": mode(), "fetched_at": self.fetched_at.isoformat() if self.fetched_at else None,
               "error": self.error, "usable": self.usable(now), "upcoming": []}
        if out["usable"]:
            seen = []
            for s in symbols:
                for e in self.relevant(s, now - timedelta(minutes=settings.news_after_minutes),
                                       now + timedelta(hours=24)):
                    if e not in seen:
                        seen.append(e)
            out["upcoming"] = [public(e) for e in sorted(seen, key=lambda e: e["time"])]
        return out


def public(e: dict) -> dict:
    return {"title": e["title"], "currency": e["currency"], "impact": e["impact"],
            "time": e["time"].isoformat(), "forecast": e["forecast"], "previous": e["previous"]}


def describe(e: dict, at: datetime) -> str:
    t = e["time"] if isinstance(e["time"], datetime) else datetime.fromisoformat(e["time"])
    mins = round((t - at).total_seconds() / 60)
    if mins >= 120:
        when = f"in {mins / 60:.0f}h"
    elif mins > 0:
        when = f"in {mins} min"
    elif mins == 0:
        when = "right now"
    else:
        when = f"{-mins} min ago"
    return f"{e['currency']} {e['title']} {when}"


calendar = Calendar()

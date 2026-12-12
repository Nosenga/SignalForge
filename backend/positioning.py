"""Free positioning data for the insight verdict.

1. CFTC Commitments of Traders (COT), legacy futures-only report: what large speculators
   ("non-commercials", mostly funds) hold in gold, yen and euro futures. Public, no key.
   Published every Friday for the previous Tuesday. Fetched at most every 12 hours.
2. Myfxbook community outlook: the share of Myfxbook retail traders long or short each pair.
   Free, but the API needs a (free) Myfxbook account: put MYFXBOOK_EMAIL and MYFXBOOK_PASSWORD
   in backend/.env. Blank = sentiment is skipped. Retail crowds are usually read contrarian.

Everything here is optional context. If a source is down, the verdict just leaves that line out.
"""
import json
import logging
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from config import settings

log = logging.getLogger("positioning")

COT_URL = "https://publicreporting.cftc.gov/resource/6dca-aqww.json"
# symbol -> (CFTC market code, sign): sign = +1 if speculators long the future means bullish for the symbol.
COT_MARKETS = {
    "XAUUSD": ("088691", 1, "gold"),
    "USDJPY": ("097741", -1, "yen"),       # yen futures long = yen up = USDJPY down
    "EURUSD": ("099741", 1, "euro"),
}
COT_REFRESH = timedelta(hours=12)
MYFXBOOK_API = "https://www.myfxbook.com/api"
SENTIMENT_REFRESH = timedelta(hours=1)
RETRY_AFTER_FAIL = timedelta(minutes=30)
CACHE_FILE = Path(__file__).parent / "positioning_cache.json"
UA = {"User-Agent": "SignalForge/1.0 (personal signal tool)"}


def _get_json(url: str, timeout: float = 15):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def cot_summary(rows: list, sign: int) -> Optional[dict]:
    """Rows newest first. Net = speculator longs - shorts, expressed for the SYMBOL (sign applied)."""
    pts = []
    for r in rows:
        try:
            pts.append((r["report_date_as_yyyy_mm_dd"][:10],
                        int(float(r["noncomm_positions_long_all"])) - int(float(r["noncomm_positions_short_all"]))))
        except (KeyError, ValueError, TypeError):
            continue
    if len(pts) < 2:
        return None
    nets = [n for _, n in pts]
    net, prev = nets[0], nets[1]
    lo, hi = min(nets), max(nets)
    pct = round(100 * (net - lo) / (hi - lo)) if hi != lo else 50     # where this week sits in the last year
    return {"date": pts[0][0], "net": net, "change": net - prev, "weeks": len(nets), "range_pct": pct,
            # for the symbol: >0 means speculators positioned for the symbol to rise
            "symbol_bias": sign * (1 if net > 0 else -1 if net < 0 else 0),
            "symbol_change": sign * (1 if net > prev else -1 if net < prev else 0),
            "symbol_range_pct": pct if sign > 0 else 100 - pct}


class Positioning:
    def __init__(self, cache_file: Path = CACHE_FILE):
        self.cache_file = cache_file
        self.cot = {}            # symbol -> summary
        self.cot_at: Optional[datetime] = None
        self.sentiment = {}      # symbol -> {"long": %, "short": %}
        self.sentiment_at: Optional[datetime] = None
        self.errors = {}
        self._tries = {}
        self._session: Optional[str] = None
        self._lock = threading.Lock()
        self._load()

    # ---------------------------------------------------------------- disk
    def _load(self):
        try:
            raw = json.loads(self.cache_file.read_text(encoding="utf-8"))
            self.cot = raw.get("cot") or {}
            self.cot_at = datetime.fromisoformat(raw["cot_at"]) if raw.get("cot_at") else None
        except (OSError, ValueError, TypeError):
            pass

    def _save(self):
        try:
            payload = {"cot": self.cot, "cot_at": self.cot_at.isoformat() if self.cot_at else None}
            self.cache_file.write_text(json.dumps(payload), encoding="utf-8")
        except OSError as e:
            log.warning("Could not save positioning cache: %s", e)

    def _may_try(self, what: str, now: datetime) -> bool:
        last = self._tries.get(what)
        return not (what in self.errors and last and now - last < RETRY_AFTER_FAIL)

    # ---------------------------------------------------------------- COT
    def refresh_cot(self, symbols, now: Optional[datetime] = None) -> None:
        now = now or datetime.now(timezone.utc)
        if not settings.cot_data:
            return
        if self.cot_at and now - self.cot_at < COT_REFRESH and all(s in self.cot for s in symbols if s in COT_MARKETS):
            return
        if not self._may_try("cot", now):
            return
        self._tries["cot"] = now
        got = {}
        try:
            for s in symbols:
                if s not in COT_MARKETS:
                    continue
                code, sign, _ = COT_MARKETS[s]
                q = urllib.parse.urlencode({
                    "$where": f"cftc_contract_market_code='{code}'",
                    "$order": "report_date_as_yyyy_mm_dd DESC",
                    "$limit": "52",
                    "$select": "report_date_as_yyyy_mm_dd,noncomm_positions_long_all,noncomm_positions_short_all",
                })
                summary = cot_summary(_get_json(f"{COT_URL}?{q}"), sign)
                if summary:
                    got[s] = summary
        except (urllib.error.URLError, OSError, ValueError) as e:
            self.errors["cot"] = f"CFTC: {getattr(e, 'reason', e)}"
            log.warning("COT fetch failed: %s", self.errors["cot"])
            return
        if got:
            self.cot.update(got)
            self.cot_at = now
            self.errors.pop("cot", None)
            self._save()

    # ---------------------------------------------------------------- Myfxbook
    @staticmethod
    def sentiment_configured() -> bool:
        return bool(settings.myfxbook_email.strip() and settings.myfxbook_password.strip())

    def _login(self) -> str:
        q = urllib.parse.urlencode({"email": settings.myfxbook_email.strip(),
                                    "password": settings.myfxbook_password.strip()})
        res = _get_json(f"{MYFXBOOK_API}/login.json?{q}")
        if res.get("error") or not res.get("session"):
            raise RuntimeError("Myfxbook login failed (check MYFXBOOK_EMAIL / MYFXBOOK_PASSWORD)")
        return res["session"]

    def refresh_sentiment(self, now: Optional[datetime] = None) -> None:
        now = now or datetime.now(timezone.utc)
        if not self.sentiment_configured():
            return
        if self.sentiment_at and now - self.sentiment_at < SENTIMENT_REFRESH:
            return
        if not self._may_try("sentiment", now):
            return
        self._tries["sentiment"] = now
        try:
            for attempt in range(2):
                if not self._session:
                    self._session = self._login()
                res = _get_json(f"{MYFXBOOK_API}/get-community-outlook.json?"
                                + urllib.parse.urlencode({"session": self._session}))
                if res.get("error"):
                    self._session = None          # expired session: log in once more
                    if attempt == 0:
                        continue
                    raise RuntimeError(f"Myfxbook: {res.get('message', 'error')}")
                break
            out = {}
            for row in res.get("symbols") or []:
                try:
                    out[str(row["name"]).upper()] = {"long": float(row["longPercentage"]),
                                                     "short": float(row["shortPercentage"])}
                except (KeyError, ValueError, TypeError):
                    continue
            if not out:
                raise RuntimeError("Myfxbook returned no symbols")
            self.sentiment, self.sentiment_at = out, now
            self.errors.pop("sentiment", None)
        except (urllib.error.URLError, OSError, ValueError, RuntimeError) as e:
            # Never log the URL: the login request carries the password.
            self.errors["sentiment"] = str(e) if isinstance(e, RuntimeError) else f"Myfxbook: {type(e).__name__}"
            log.warning("Sentiment fetch failed: %s", self.errors["sentiment"])

    # ---------------------------------------------------------------- public
    def refresh(self, symbols, now: Optional[datetime] = None) -> None:
        """Never raises."""
        with self._lock:
            try:
                self.refresh_cot(symbols, now)
                self.refresh_sentiment(now)
            except Exception:                      # belt and braces: context must never break a scan
                log.exception("Positioning refresh failed")

    def for_symbol(self, symbol: str, now: Optional[datetime] = None) -> dict:
        now = now or datetime.now(timezone.utc)
        cot = self.cot.get(symbol) if settings.cot_data else None
        if cot and self.cot_at and now - self.cot_at > timedelta(days=14):
            cot = None                              # too old to mean anything
        sent = self.sentiment.get(symbol)
        if sent and self.sentiment_at and now - self.sentiment_at > timedelta(hours=6):
            sent = None
        return {"cot": cot, "cot_market": COT_MARKETS.get(symbol, (None, None, None))[2], "sentiment": sent}

    def status(self) -> dict:
        return {"cot_updated": self.cot_at.isoformat() if self.cot_at else None,
                "sentiment_configured": self.sentiment_configured(),
                "sentiment_updated": self.sentiment_at.isoformat() if self.sentiment_at else None,
                "errors": dict(self.errors)}


positioning = Positioning()

"""How ForgeHub talks to each Forge. Every Forge stays on this PC (127.0.0.1).

- SignalForge: in-process (ForgeHub runs inside it), through hub_api.
- TradeForge: small /hub routes that need the shared FORGE_HUB_KEY.
- ScalpForge: its existing local dashboard API (no key, it only listens on 127.0.0.1).
- CryptoForge: reports its own trades to the bot; here only "is it up?" (pausing it
  would touch its pause logic, which its rules keep behind a written item).

No adapter can switch off a kill switch, change a risk limit or leave DEMO mode.
Pause only stops NEW trades/signals; open positions keep their SL/TP.
"""

import json
import socket
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone


class ForgeDown(Exception):
    """The Forge is not running (connection refused / timed out)."""


class ForgeError(Exception):
    """The Forge answered, but with an error."""


def http(method: str, url: str, headers: dict = None, body: dict = None, timeout: float = 20):
    data = json.dumps(body).encode() if body is not None else (b"" if method == "POST" else None)
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        text = e.read().decode("utf-8", errors="replace")[:300]
        try:
            text = json.loads(text).get("detail") or json.loads(text).get("error") or text
        except (ValueError, AttributeError):
            pass
        raise ForgeError(f"HTTP {e.code}: {text}") from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, (TimeoutError, socket.timeout)):
            raise ForgeError(f"running but not answering (no reply in {timeout:g}s)") from None
        raise ForgeDown(str(e.reason)) from None
    except (TimeoutError, socket.timeout):
        raise ForgeError(f"running but not answering (no reply in {timeout:g}s)") from None
    except ConnectionError as e:
        raise ForgeDown(str(e)) from None
    try:
        return json.loads(raw)
    except ValueError:
        raise ForgeError("answer was not JSON") from None


def _today_utc(iso: str) -> bool:
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return False
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(timezone.utc).date() == datetime.now(timezone.utc).date()


class Forge:
    key = ""
    name = ""
    icon = ""
    can_pause = True

    def __init__(self, url: str, hub_key: str = ""):
        self.url = url
        self.hub_key = hub_key

    @property
    def label(self):
        return f"{self.icon} {self.name}"

    def alive(self) -> bool:
        try:
            self.status()
            return True
        except ForgeDown:
            return False
        except ForgeError:
            return True                 # it answered, so it is up

    # each returns plain text lines (the hub escapes them)
    def status(self) -> dict: raise NotImplementedError
    def pause(self) -> str: raise NotImplementedError
    def resume(self) -> str: raise NotImplementedError
    def today(self) -> dict: raise NotImplementedError


class KeyedForge(Forge):
    """SignalForge / TradeForge: JSON routes under `prefix`, guarded by X-Forge-Hub-Key."""
    prefix = ""

    def _h(self):
        return {"X-Forge-Hub-Key": self.hub_key}

    def _get(self, path):
        return http("GET", f"{self.url}{self.prefix}/{path}", self._h())

    def _post(self, path):
        return http("POST", f"{self.url}{self.prefix}/{path}", self._h())

    def status(self):
        return self._get("status")

    def pause(self):
        return self._post("pause").get("message", "Paused")

    def resume(self):
        return self._post("resume").get("message", "Resumed")

    def today(self):
        return self._get("today")


class SignalForge(Forge):
    """In-process: calls hub_api directly, so no port or key is involved."""
    key, name, icon = "signalforge", "SignalForge", "📡"

    def _db(self):
        from database import SessionLocal
        return SessionLocal()

    def status(self):
        import hub_api
        db = self._db()
        try:
            return hub_api.hub_status(db)
        finally:
            db.close()

    def pause(self):
        import hub_api
        return hub_api.hub_pause()["message"]

    def resume(self):
        import hub_api
        return hub_api.hub_resume()["message"]

    def today(self):
        import hub_api
        db = self._db()
        try:
            return hub_api.hub_today(db)
        finally:
            db.close()


class TradeForge(KeyedForge):
    key, name, icon, prefix = "tradeforge", "TradeForge", "🛠", "/api/v1/hub"


class ScalpForge(Forge):
    key, name, icon = "scalpforge", "ScalpForge", "⚡"
    POST_HEADERS = {"X-ScalpForge": "1"}

    def _raw(self):
        return http("GET", f"{self.url}/api/status")

    def status(self):
        s = self._raw()
        lines = []
        acc = s.get("account") or {}
        if acc:
            lines.append(f"Account {acc.get('trade_mode', '')} · balance {acc.get('balance', 0):.2f} "
                         f"{acc.get('currency', '')} · equity {acc.get('equity', 0):.2f}")
        else:
            lines.append(f"MT5: {s.get('mt5')}")
        jobs = [j.get("key") for j in s.get("jobs") or []]
        lines.append(f"Strategies: {', '.join(jobs) if jobs else 'none enabled (watch only)'}")
        lines.append(f"Trading {'ON (demo)' if s.get('trading_enabled') else 'OFF (watch only)'} · "
                     f"{len(s.get('positions') or [])} open position(s)")
        if s.get("kill_switch"):
            lines.append(f"🛑 Kill switch ON: {s.get('kill_reason') or ''}".strip())
        if s.get("last_error"):
            lines.append(f"Last error: {s['last_error']}")
        return {"paused": not s.get("bot_running"), "lines": lines}

    def pause(self):
        http("POST", f"{self.url}/api/bot/stop", {**self.POST_HEADERS, "X-Paused-By": "telegram"})
        return "Bot loop stopped. Open positions keep their SL/TP at the broker."

    def resume(self):
        http("POST", f"{self.url}/api/bot/start", self.POST_HEADERS)
        s = self._raw()
        if s.get("kill_switch"):
            return "Bot loop started, but the kill switch is ON, so no new orders. Reset it on the dashboard."
        return "Bot loop started."

    def today(self):
        s = self._raw()
        deals = [d for d in s.get("deals") or []]
        exits = [e for e in s.get("events") or [] if e.get("kind") == "exit" and _today_utc(e.get("time", ""))]
        rs = [float(e["r"]) for e in exits if e.get("r") is not None]
        pnl = sum(float(d.get("profit") or 0) for d in deals)
        wins = sum(1 for d in deals if float(d.get("profit") or 0) > 0)
        losses = sum(1 for d in deals if float(d.get("profit") or 0) < 0)
        cur = (s.get("account") or {}).get("currency", "")
        return {"closed": len(deals), "wins": wins, "losses": losses,
                "net_r": round(sum(rs), 2) if rs else (0.0 if not deals else None),
                "pnl": round(pnl, 2), "currency": cur, "open": len(s.get("positions") or [])}


class CryptoForge(Forge):
    key, name, icon = "cryptoforge", "CryptoForge", "🪙"
    can_pause = False
    NOT_WIRED = ("Pause isn't available from Telegram: CryptoForge's rules keep its pause logic behind a "
                 "written item. Use its dashboard.")

    def status(self):
        u = urllib.parse.urlparse(self.url)
        try:
            with socket.create_connection((u.hostname, u.port or 80), timeout=3):
                pass
        except OSError as e:
            raise ForgeDown(str(e)) from None
        return {"paused": None, "lines": ["Up. Its trades and paper moves are reported here as they happen."]}

    def pause(self):
        return self.NOT_WIRED

    resume = pause

    def today(self):
        return {"lines": ["Daily numbers: see its trade alerts above, or its dashboard."]}


ALIASES = {
    "signal": "signalforge", "signals": "signalforge", "sf": "signalforge", "lazy": "signalforge",
    "scalp": "scalpforge", "scalper": "scalpforge",
    "trade": "tradeforge", "tf": "tradeforge",
    "crypto": "cryptoforge", "cf": "cryptoforge",
}


def build(settings) -> dict:
    classes = (SignalForge, ScalpForge, TradeForge, CryptoForge)
    return {c.key: c(settings.urls[c.key], settings.hub_key) for c in classes}


def resolve(word: str):
    """'scalp' / 'ScalpForge' / 'all' -> forge key (or 'all'), else None."""
    w = (word or "").strip().lower()
    if w in ("all", "*", "everything"):
        return "all"
    if w in ALIASES:
        return ALIASES[w]
    if w in ALIASES.values():
        return w
    if w + "forge" in ALIASES.values():
        return w + "forge"
    return None

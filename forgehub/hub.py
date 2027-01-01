"""ForgeHub's listener: polls Telegram for your commands and watches which Forges are up.

Only TELEGRAM_CHAT_ID can command it, and only from a private chat. Anything
else is ignored (logged without the message text). Commands that arrived while
the hub was off are dropped, so an old /pause never fires hours later.
"""

import logging
import socket
import threading
import time
from datetime import datetime, timedelta, timezone
from html import escape

from . import forges as fg
from . import layout
from .config import Settings
from .telegram import Telegram, TelegramError

log = logging.getLogger("forgehub")
TAG = layout.header("forgehub", "hub")
WARN = layout.header("forgehub", "warning")
SUMMARY = layout.header("forgehub", "result")
MAX_AGE_SECONDS = 120
LOCK_PORT = 8799      # held by whichever Forge runs the listener; Telegram allows only one per bot

HELP = (f"{TAG}\n<b>How to read the messages</b>\n"
        "Every message starts with the Forge it came from and what kind it is:\n"
        "📈 SIGNAL: a setup to consider entering\n"
        "⚙️ ACTIVITY: a trade opened or closed, an order, a bot started or stopped\n"
        "📊 RESULT: wins and losses, daily and weekly summaries, goals reached\n"
        "⚠️ WARNING: kill switch, refused order, limit hit, a Forge offline\n"
        "🧪 LAB: research, paper trades, new lessons\n"
        "⚠️ UNPROVEN on a signal means it has not passed a held-out test.\n\n"
        "📡 SignalForge · 🛠 TradeForge · ⚡ ScalpForge · 🪙 CryptoForge\n\n"
        "<b>Commands</b>\n"
        "/status: what every Forge is doing\n"
        "/status trade: one Forge in detail (signal, trade, scalp, crypto)\n"
        "/today: today's results and R per Forge\n"
        "/pause trade | signal | scalp | all: stop NEW trades or signals\n"
        "/resume trade | signal | scalp | all\n\n"
        "Pause never closes positions, never touches a kill switch or a risk limit, "
        "and everything stays DEMO only.")

COMMANDS = [
    {"command": "status", "description": "What every Forge is doing"},
    {"command": "today", "description": "Today's results and R"},
    {"command": "pause", "description": "Pause a Forge: /pause scalp | signal | trade | all"},
    {"command": "resume", "description": "Resume a Forge: /resume scalp | signal | trade | all"},
    {"command": "help", "description": "What the message labels mean, and the commands"},
]


def _sign(x, unit=""):
    return f"{x:+.2f}{unit}" if isinstance(x, (int, float)) else "n/a"


class Hub:
    def __init__(self, settings: Settings, tg: Telegram = None, forges: dict = None, clock=None):
        self.s = settings
        self.tg = tg or Telegram(settings.token, settings.chat_id)
        self.forges = forges if forges is not None else fg.build(settings)
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.up = {}                     # forge key -> last known up/down
        self.offset = 0
        self.last_summary_day = None
        self._stop = threading.Event()

    # ------------------------------------------------------------ helpers
    def say(self, html: str):
        try:
            self.tg.send(html)
        except TelegramError as e:
            log.warning("Telegram send failed: %s", e)

    def _local(self, t: datetime) -> datetime:
        return t.astimezone(timezone(timedelta(hours=self.s.utc_offset)))

    def _targets(self, arg: str):
        key = fg.resolve(arg)
        if key == "all":
            return list(self.forges.values())
        return [self.forges[key]] if key in self.forges else None

    # ------------------------------------------------------------ commands
    def authorized(self, msg: dict) -> bool:
        chat = msg.get("chat") or {}
        return str(chat.get("id")) == self.s.chat_id and chat.get("type") == "private"

    def handle_update(self, upd: dict):
        msg = upd.get("message") or {}
        if not msg:
            return
        if not self.authorized(msg):
            log.warning("Ignored a message from chat %s (not TELEGRAM_CHAT_ID)", (msg.get("chat") or {}).get("id"))
            return
        if self.clock().timestamp() - float(msg.get("date") or 0) > MAX_AGE_SECONDS:
            log.info("Dropped an old command (sent while the hub was off)")
            return
        text = (msg.get("text") or "").strip()
        if not text.startswith("/"):
            return self.say(f"{TAG}\nSend /help for the commands.")
        reply = self.command(text)
        if reply:
            self.say(reply)

    def command(self, text: str) -> str:
        parts = text.split()
        cmd = parts[0].lower().split("@")[0]
        arg = parts[1] if len(parts) > 1 else ""
        if cmd in ("/start", "/help"):
            return HELP
        if cmd == "/status":
            return self.cmd_status(arg)
        if cmd == "/today":
            return self.cmd_today()
        if cmd in ("/pause", "/resume"):
            return self.cmd_pause(cmd == "/pause", arg)
        return f"{TAG}\nUnknown command. Send /help."

    def cmd_status(self, arg: str = "") -> str:
        targets = self._targets(arg) if arg else list(self.forges.values())
        if targets is None:
            return f"{TAG}\nI don't know a Forge called {escape(arg)}. Try scalp, signal, trade or crypto."
        out = [f"{TAG}\n<b>Status</b>"]
        for f in targets:
            try:
                st = f.status()
                state = {True: "⏸ paused", False: "▶️ running", None: "🟢 up"}[st.get("paused")]
                out.append(f"\n<b>{escape(f.label)}</b>: {state}")
                lines = st.get("lines") or []
                if not arg:
                    lines = lines[:3]
                out += [f"  {escape(str(x))}" for x in lines]
                self.up[f.key] = True
            except fg.ForgeDown:
                out.append(f"\n<b>{escape(f.label)}</b>: ⚫ not running")
                self.up[f.key] = False
            except fg.ForgeError as e:
                out.append(f"\n<b>{escape(f.label)}</b>: ⚠️ {escape(str(e))}")
        return "\n".join(out)

    def cmd_pause(self, pause: bool, arg: str) -> str:
        verb = "pause" if pause else "resume"
        if not arg:
            return f"{TAG}\nWhich one? /{verb} scalp, /{verb} signal, /{verb} trade or /{verb} all"
        targets = self._targets(arg)
        if targets is None:
            return f"{TAG}\nI don't know a Forge called {escape(arg)}. Try scalp, signal, trade or all."
        out = [f"{TAG}\n{'⏸ Pause' if pause else '▶️ Resume'}"]
        for f in targets:
            if fg.resolve(arg) == "all" and not f.can_pause:
                continue
            try:
                msg = f.pause() if pause else f.resume()
                out.append(f"<b>{escape(f.label)}</b>: {escape(msg)}")
            except fg.ForgeDown:
                out.append(f"<b>{escape(f.label)}</b>: not running, nothing to {verb}")
            except fg.ForgeError as e:
                out.append(f"<b>{escape(f.label)}</b>: ⚠️ {escape(str(e))}")
        return "\n".join(out)

    def cmd_today(self) -> str:
        now = self.clock()
        midnight_local = self._local(now.replace(hour=0, minute=0, second=0, microsecond=0)).strftime("%H:%M")
        out = [f"{SUMMARY}\n<b>Today</b> (since 00:00 UTC, {midnight_local} your time)"]
        total_r, any_r = 0.0, False
        for f in self.forges.values():
            try:
                d = f.today()
            except fg.ForgeDown:
                out.append(f"\n<b>{escape(f.label)}</b>: not running")
                continue
            except fg.ForgeError as e:
                out.append(f"\n<b>{escape(f.label)}</b>: ⚠️ {escape(str(e))}")
                continue
            out.append(f"\n<b>{escape(f.label)}</b>")
            if "closed" in d:
                bits = [f"{d['closed']} closed ({d.get('wins', 0)}W {d.get('losses', 0)}L"
                        + (f" {d['expired']}E" if d.get("expired") else "") + ")"]
                if d.get("net_r") is not None:
                    bits.append(f"<b>{_sign(d['net_r'], 'R')}</b>")
                    total_r += d["net_r"]
                    any_r = True
                if d.get("pnl") is not None:
                    bits.append(f"{_sign(d['pnl'])} {escape(d.get('currency') or '')}".strip())
                if d.get("new") is not None:
                    bits.append(f"{d['new']} new")
                if d.get("open") is not None:
                    bits.append(f"{d['open']} open")
                out.append("  " + " · ".join(bits))
            out += [f"  {escape(str(x))}" for x in d.get("lines") or []]
        if any_r:
            out.append(f"\n<b>Total: {_sign(total_r, 'R')}</b> (SignalForge R assumes you took every signal)")
        return "\n".join(out)

    # ------------------------------------------------------------ watching
    def watch_once(self):
        for f in self.forges.values():
            alive = f.alive()
            before = self.up.get(f.key)
            self.up[f.key] = alive
            if before is None or before == alive:
                continue
            self.say(f"{TAG}\n<b>{escape(f.label)}</b> is back online ✅" if alive
                     else f"{WARN}\n<b>{escape(f.label)}</b> went offline ⚫")

    def summary_due(self) -> bool:
        if not self.s.daily_summary_at:
            return False
        try:
            hh, mm = (int(x) for x in self.s.daily_summary_at.split(":"))
        except ValueError:
            return False
        local = self._local(self.clock())
        if self.last_summary_day == local.date():
            return False
        return (local.hour, local.minute) >= (hh, mm)

    def _watch_loop(self):
        while not self._stop.is_set():
            try:
                self.watch_once()
                if self.summary_due():
                    self.last_summary_day = self._local(self.clock()).date()
                    self.say(self.cmd_today())
            except Exception:  # noqa: BLE001
                log.exception("Watch loop error")
            self._stop.wait(self.s.watch_seconds)

    # ------------------------------------------------------------ polling
    def _poll_loop(self):
        backoff = 2
        while not self._stop.is_set():
            try:
                for upd in self.tg.updates(self.offset):
                    self.offset = max(self.offset, upd["update_id"] + 1)
                    try:
                        self.handle_update(upd)
                    except Exception:  # noqa: BLE001
                        log.exception("Command failed")
                        self.say(f"{WARN}\nThat command failed. Check the Forge window that runs ForgeHub.")
                backoff = 2
            except TelegramError as e:
                if e.code == 409:
                    log.error("Telegram says another program is reading this bot's messages "
                              "(only one may poll). Is the old ForgeHub window (start_hub.bat) still open?")
                elif e.code == 401:
                    log.error("Telegram rejected the bot token. Check TELEGRAM_BOT_TOKEN in this Forge's .env")
                else:
                    log.warning("Telegram: %s", e)
                self._stop.wait(backoff)
                backoff = min(backoff * 2, 60)

    @staticmethod
    def take_lock():
        """One listener per PC: whoever binds LOCK_PORT listens. The OS frees it when that Forge closes."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind(("127.0.0.1", LOCK_PORT))
            sock.listen(1)
            return sock
        except OSError:
            sock.close()
            return None

    def run_when_free(self, name: str, wait: float = 30):
        """Wait until no other Forge runs the listener, then run it (so it moves over when that one closes)."""
        said = False
        while not self._stop.is_set():
            self._lock = self.take_lock()
            if self._lock:
                log.info("ForgeHub listener runs in %s", name)
                return self.run()
            if not said:
                log.info("ForgeHub listener already runs in another Forge; %s takes over if that one closes", name)
                said = True
            self._stop.wait(wait)

    def run(self):
        try:
            self.tg.call("setMyCommands", {"commands": COMMANDS})
        except TelegramError as e:
            log.warning("Could not set the command menu: %s", e)
        # first look at who's up, without "went offline" alerts for things that were never on
        for f in self.forges.values():
            self.up[f.key] = f.alive()
        up = [f.name for f in self.forges.values() if self.up[f.key]]
        # logged, not sent: SignalForge restarts on every code change with --reload
        log.info("ForgeHub listening for Telegram commands. Running now: %s", ", ".join(up) or "none")
        threading.Thread(target=self._watch_loop, name="forgehub-watch", daemon=True).start()
        self._poll_loop()

    def stop(self):
        self._stop.set()
        lock = getattr(self, "_lock", None)
        if lock:
            lock.close()

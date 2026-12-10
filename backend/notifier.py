"""Telegram alerts (free): a bot you create with @BotFather sends you a message
for every new live signal and, optionally, for each result (WIN / LOSS / EXPIRED).

Setup (see SIGNALS.md): put TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in backend/.env.
If either is blank, alerts are simply switched off.
"""
import json
import logging
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from html import escape
from typing import Optional

from config import settings

log = logging.getLogger("notifier")
API = "https://api.telegram.org"


def enabled() -> bool:
    return bool(settings.telegram_bot_token and settings.telegram_chat_id)


def _call(method: str, payload: Optional[dict] = None, timeout: float = 10) -> dict:
    data = json.dumps(payload or {}).encode("utf-8")
    req = urllib.request.Request(
        f"{API}/bot{settings.telegram_bot_token}/{method}",
        data=data,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:300]
        try:
            desc = json.loads(body).get("description", body)
        except Exception:
            desc = body
        raise RuntimeError(f"Telegram HTTP {e.code}: {desc}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Telegram network error: {e.reason}")


def send(text: str) -> bool:
    """Send an HTML-formatted message. Never raises: alerts must not break scanning."""
    if not enabled():
        return False
    try:
        _call("sendMessage", {
            "chat_id": settings.telegram_chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        })
        return True
    except Exception as e:
        log.warning("Telegram send failed: %s", e)
        return False


def find_chat_ids() -> list:
    """Chats that have messaged the bot recently (helps you find TELEGRAM_CHAT_ID)."""
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set in backend/.env")
    res = _call("getUpdates")
    chats = {}
    for u in res.get("result", []):
        msg = u.get("message") or u.get("channel_post") or {}
        chat = msg.get("chat")
        if chat:
            name = chat.get("title") or " ".join(filter(None, [chat.get("first_name"), chat.get("last_name")])) or chat.get("username")
            chats[chat["id"]] = {"chat_id": chat["id"], "name": name, "type": chat.get("type")}
    return list(chats.values())


# ------------------------------------------------------------------ messages
def _local(t: datetime) -> str:
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    off = settings.display_utc_offset_hours
    local = t.astimezone(timezone(timedelta(hours=off)))
    sign = "+" if off >= 0 else "-"
    return local.strftime("%d %b %H:%M") + f" (UTC{sign}{abs(off):g})"


def signal_message(symbol, timeframe, strategy, side, entry, sl, tp, bar_close: datetime, reason: str = "") -> str:
    icon = "🟢" if side == "BUY" else "🔴"
    rr = abs(tp - entry) / abs(entry - sl) if entry != sl else 0
    lines = [
        f"{icon} <b>{escape(side)} {escape(symbol)}</b> · {escape(timeframe)}",
        f"<code>Entry {entry}</code>",
        f"<code>SL    {sl}</code>",
        f"<code>TP    {tp}</code>",
        f"RR 1:{rr:.1f} · {escape(strategy)}",
        f"Candle closed {_local(bar_close)}",
    ]
    if reason:
        lines.append(f"<i>{escape(reason)}</i>")
    lines.append("⚠️ Not guaranteed. Check the chart and spread before entering.")
    return "\n".join(lines)


def result_message(symbol, timeframe, strategy, side, result, entry, exit_price, r_multiple) -> str:
    icon = {"WIN": "✅", "LOSS": "❌", "EXPIRED": "⌛"}.get(result, "•")
    what = {"WIN": "hit TP", "LOSS": "hit SL", "EXPIRED": "expired without hitting TP or SL"}.get(result, result)
    r = f"{r_multiple:+.1f}R" if result != "EXPIRED" else "0R"
    return (f"{icon} <b>{escape(result)}</b> · {escape(side)} {escape(symbol)} {escape(timeframe)} {what}\n"
            f"<code>Entry {entry} → {exit_price}</code> · {r}\n{escape(strategy)}")

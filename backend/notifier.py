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
from forgehub import layout

log = logging.getLogger("notifier")
API = "https://api.telegram.org"
TAG = "📡 <b>SignalForge</b>"   # every message starts with the ForgeHub header (forgehub/layout.py)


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


def send(text: str, kind: str = "activity", unproven: bool = False) -> bool:
    """Send an HTML message under the ForgeHub header (kind: signal, activity, result, warning, lab).
    Never raises: alerts must not break scanning."""
    if not enabled():
        return False
    try:
        _call("sendMessage", {
            "chat_id": settings.telegram_chat_id,
            "text": layout.wrap("signalforge", kind, text, unproven),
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


def _pct(fraction) -> str:
    return "half" if abs(fraction - 0.5) < 1e-9 else f"{fraction * 100:g}%"


def signal_message(symbol, timeframe, strategy, side, entry, sl, tp, bar_close: datetime, reason: str = "",
                   tp1=None, fraction: float = 0.5, why: str = "", caution: str = "", why_source: str = "",
                   news_note: str = "", held: bool = False, verdict: str = "", verdict_factors=None,
                   ml: str = "", tps=None, size=None, exit_rule: str = "") -> str:
    icon = "⏸" if held else ("🟢" if side == "BUY" else "🔴")
    risk = abs(entry - sl)
    rr = abs(tp - entry) / risk if risk else 0
    lines = []
    if held:
        lines.append("<b>HELD BACK FOR NEWS: do not enter.</b> Shown for information only, not tracked.")
    lines += [
        f"{icon} <b>{escape(side)} {escape(symbol)}</b> · {escape(timeframe)}",
        f"<code>Entry {entry}</code>",
    ]
    if exit_rule:
        lines += [
            "<b>No stop, no target.</b> Exit: " + escape(exit_rule) + ".",
            f"<code>Ref   {sl}</code>  reference only (sets the lot size and counts R), not a stop in the rule",
            f"{escape(strategy)}",
        ]
    else:
        lines.append(f"<code>SL    {sl}</code>")
    if exit_rule:
        pass
    elif tps:
        for t in tps:
            tag = " (tracked target)" if abs(t["price"] - tp) < 1e-9 else ""
            lines.append(f"<code>{t['name']:<5} {t['price']}</code>  {t['r']:g}R{tag}")
        if tp1 is not None:
            lines.append(f"Plan: close {_pct(fraction)} at TP1, move SL to entry, let the rest run")
        lines.append(f"{escape(strategy)}")
    elif tp1 is not None:
        r1 = abs(tp1 - entry) / risk if risk else 0
        lines += [
            f"<code>TP1   {tp1}</code>  close {_pct(fraction)} ({r1:.1f}R), then move SL to entry",
            f"<code>TP2   {tp}</code>  the rest ({rr:.1f}R)",
            f"{escape(strategy)}",
        ]
    else:
        lines += [f"<code>TP    {tp}</code>", f"RR 1:{rr:.1f} · {escape(strategy)}"]
    if size:
        warn = " ⚠ even the minimum lot risks more than your %" if size.get("over_risk") else ""
        lines.append(f"📦 <b>Lot {size['lot']}</b> · risks {size['risk_money']} {escape(size.get('currency', ''))} "
                     f"({size['risk_pct']}% of {size.get('balance')}){warn}")
    lines += [f"Candle closed {_local(bar_close)}"]
    if why:
        label = "Why" if why_source in ("", "rules") else "Why (AI note, explains only)"
        lines.append(f"💡 <b>{label}:</b> {escape(why)}")
    elif reason:
        lines.append(f"<i>{escape(reason)}</i>")
    if news_note:
        lines.append(f"📰 {escape(news_note)}")
    if verdict:
        lines.append(f"🧭 <b>Insight (advisory):</b> {escape(verdict)}")
        lines += [f"   • {escape(f)}" for f in (verdict_factors or [])
                  if not f.startswith("News:")]            # news already has its own line
    if ml:
        lines.append(f"🤖 <b>ML score:</b> {escape(ml)}")
    if caution and caution != news_note:
        lines.append(f"⚠️ {escape(caution)}")
    lines.append("⚠️ Not guaranteed. Check the chart and spread before entering.")
    return "\n".join(lines)


def tp1_message(symbol, timeframe, strategy, side, entry, tp1, fraction: float = 0.5) -> str:
    return (f"🎯 <b>TP1 hit</b> · {escape(side)} {escape(symbol)} {escape(timeframe)}\n"
            f"Close {_pct(fraction)} at <code>{tp1}</code> and move the stop on the rest to entry "
            f"<code>{entry}</code>.\n{escape(strategy)}")


def result_message(symbol, timeframe, strategy, side, result, entry, exit_price, r_multiple, detail: str = "") -> str:
    icon = {"WIN": "✅", "LOSS": "❌", "EXPIRED": "⌛"}.get(result, "•")
    what = detail or {"WIN": "hit TP", "LOSS": "hit SL", "EXPIRED": "expired without hitting TP or SL"}.get(result, result)
    r = f"{r_multiple:+.1f}R"
    return (f"{icon} <b>{escape(result)}</b> · {escape(side)} {escape(symbol)} {escape(timeframe)} {escape(what)}\n"
            f"<code>Entry {entry} → {exit_price}</code> · {r}\n{escape(strategy)}")

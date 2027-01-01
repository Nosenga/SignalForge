"""Bitcoin buy alert on Telegram (added 2027-01-01, Godfrey's ask). Alerts only, never orders. UNPROVEN.

Rule (project files research/btc-2027): on Binance BTCUSDT 4-hour candles (UTC), BUY when a candle closes above
the highest high of the previous 55 candles while the last finished daily close is above its 50-day average.
No signals on candles that close on Saturday or Sunday (UTC). Stop 2 x ATR(14), target 3R, close after 10 days,
one trade at a time.

Candles come from Binance's free public data address (no key, no account), not from MT5: HFM's 4-hour candles
close at other times, so they can give different signals. The trade is replayed from candles on every check, so
nothing depends on this PC having been on; btc_alert_state.json only remembers what was already sent.
Switch off with BTC_ALERT=false in .env.
"""
import asyncio
import json
import logging
import os
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import notifier

log = logging.getLogger("btc_alert")
URL = "https://data-api.binance.vision/api/v3/klines?symbol=BTCUSDT&interval=4h&limit=1000"
STATE_FILE = Path(__file__).parent / "btc_alert_state.json"
BAR = 4 * 3600 * 1000
DAY = 24 * 3600 * 1000
LOOKBACK, ATR_LEN, STOP_ATR, TARGET_R, HOLD_BARS, TREND_DAYS = 55, 14, 2.0, 3.0, 60, 50
LATE_MS = 30 * 60 * 1000          # an hour's delay already cost a third of the edge in the backtest


def fetch() -> list:
    """[(open time ms, open, high, low, close)], oldest first; the last one is still forming."""
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return [(int(k[0]), *(float(x) for x in k[1:5])) for k in json.loads(r.read().decode("utf-8"))]


def _indicators(c: list):
    """ATR per candle (Wilder) and, per candle close, +1 / -1 / 0 for the daily trend."""
    atr, trend, days, state = [], [], [], 0
    for i, (t, o, h, l, cl) in enumerate(c):
        tr = h - l if i == 0 else max(h - l, abs(h - c[i - 1][4]), abs(l - c[i - 1][4]))
        atr.append(tr if i == 0 else atr[-1] + (tr - atr[-1]) / ATR_LEN)
        if (t + BAR) % DAY == 0:                     # this close is also the daily close
            days.append(cl)
            if len(days) >= TREND_DAYS:
                state = 1 if cl > sum(days[-TREND_DAYS:]) / TREND_DAYS else -1
        trend.append(state)
    return atr, trend


def replay(c: list) -> list:
    """Every trade the rule takes. The last candle may still be forming: it gives an entry price and can hit
    the stop or target, but never gives a signal."""
    atr, trend = _indicators(c)
    out, i = [], LOOKBACK
    while i < len(c) - 1:
        close_ms = c[i][0] + BAR
        weekend = datetime.fromtimestamp(close_ms / 1000, timezone.utc).weekday() >= 5
        if weekend or trend[i] != 1 or c[i][4] <= max(x[2] for x in c[i - LOOKBACK:i]):
            i += 1
            continue
        entry, risk = c[i + 1][1], STOP_ATR * atr[i]
        tr = {"at": close_ms, "entry": entry, "stop": entry - risk, "target": entry + TARGET_R * risk, "exit": None}
        out.append(tr)
        j = i + 1
        while j < len(c):
            t, o, h, l, _ = c[j]
            if j == i + 1 + HOLD_BARS:
                tr["exit"] = {"kind": "time", "price": o, "at": t}
                j -= 1                               # the candle that closes right now may signal again
                break
            if l <= tr["stop"]:
                tr["exit"] = {"kind": "stop", "price": min(tr["stop"], o), "at": t}
                break
            if h >= tr["target"]:
                tr["exit"] = {"kind": "target", "price": tr["target"], "at": t}
                break
            j += 1
        if tr["exit"] is None:
            break
        tr["r"] = (tr["exit"]["price"] - entry) / risk
        i = j
    return out


# ------------------------------------------------------------------ messages
def _p(x: float) -> str:
    return f"{x:,.0f}"


def _when(ms: int) -> str:
    return notifier._local(datetime.fromtimestamp(ms / 1000, timezone.utc))


def entry_message(t: dict) -> str:
    risk = t["entry"] - t["stop"]
    return "\n".join([
        "🟢 <b>BUY BITCOIN</b> · H4 trend breakout",
        f"<code>Entry {_p(t['entry'])}</code>",
        f"<code>SL    {_p(t['stop'])}</code>  {_p(risk)} below your entry",
        f"<code>TP    {_p(t['target'])}</code>  {_p(3 * risk)} above your entry (3R)",
        f"📦 0.01 lot risks about ${risk / 100:.0f} (if 1 lot = 1 Bitcoin)",
        f"Candle closed {_when(t['at'])}",
        "Prices are Binance's. On HFM, measure the SL and TP from your own fill.",
        "Close it after 10 days if neither is hit. Most of these lose (about 6 in 10), so the 3R target matters.",
        "⚠️ Not proven. Demo only."])


def missed_message(t: dict) -> str:
    return (f"⌛ <b>Missed Bitcoin buy signal</b>\nIt came at {_when(t['at'])} (entry {_p(t['entry'])}) while SignalForge "
            "was off, paused or offline. Don't chase it: entering late did worse in the tests. Wait for the next one.")


def exit_message(t: dict) -> str:
    what = {"stop": "❌ <b>Bitcoin buy hit its stop</b>", "target": "✅ <b>Bitcoin buy hit its 3R target</b>",
            "time": "⏱ <b>Close the Bitcoin buy now</b>\n10 days are up."}[t["exit"]["kind"]]
    return (f"{what}\n<code>Entry {_p(t['entry'])} → {_p(t['exit']['price'])}</code> · {t['r']:+.1f}R before costs\n"
            "Binance prices, so your HFM trade can differ a little.")


def on_message(c: list, trades: list) -> str:
    _, trend = _indicators(c)
    if trades and trades[-1]["exit"] is None:
        now = "The rule is already in a buy from before this was switched on. Don't chase it, wait for the next one."
    elif trend[-2] == 1:
        level = max(x[2] for x in c[-1 - LOOKBACK:-1])
        now = f"The daily trend is up. A 4-hour close above {_p(level)} would be a buy (the level moves)."
    else:
        now = "The daily trend is down, so there is nothing to buy yet."
    return "🔔 <b>Bitcoin buy alert is on</b>\n" + now + "\nExpect one or two signals a month in an uptrend."


# ------------------------------------------------------------------ checking and sending
def _load():
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def _save(state: dict) -> None:
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state), encoding="utf-8")
    os.replace(tmp, STATE_FILE)


def check(now_ms=None, candles=None) -> bool:
    """One check. False = try again in a minute (candle not in yet, or Telegram didn't take the message)."""
    now = now_ms or int(time.time() * 1000)
    c = candles if candles is not None else fetch()
    if len(c) < 400 or c[-1][0] < now - now % BAR:
        return False
    trades, state = replay(c), _load()
    if state is None:                                # first run: nothing old is sent
        if not notifier.send(on_message(c, trades), "activity", unproven=True):
            return False
        _save({"since": now, "entries": {}, "exits": []})
        return True
    for t in trades:
        key = str(t["at"])
        if t["at"] <= state["since"]:
            continue
        if key not in state["entries"]:
            late = now - t["at"] > LATE_MS or t["exit"] is not None
            if not notifier.send(missed_message(t) if late else entry_message(t),
                                 "activity" if late else "signal", unproven=True):
                return False
            state["entries"][key] = "missed" if late else "sent"
            _save(state)
        if t["exit"] and state["entries"][key] == "sent" and key not in state["exits"]:
            if not notifier.send(exit_message(t), "result", unproven=True):
                return False
            state["exits"].append(key)
            _save(state)
    return True


async def loop(is_paused=lambda: False):
    """Check at startup, then 10 seconds after every 4-hour close. A failed check is retried every minute."""
    while True:
        ok = True
        if not is_paused():
            try:
                ok = await asyncio.to_thread(check)
            except Exception as e:
                log.warning("Bitcoin alert check failed, trying again in a minute: %s", e)
                ok = False
        now = time.time()
        # Short sleeps, so a laptop that wakes up catches the next close on time.
        target = now + 60 if not ok else now - now % (BAR / 1000) + BAR / 1000 + 10
        while time.time() < target:
            await asyncio.sleep(min(30, max(0.1, target - time.time())))

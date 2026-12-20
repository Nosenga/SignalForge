"""Prop-firm challenge mode: lot size for the challenge account and a tracker for its rules. Display only.

* Lot size: CHALLENGE_RISK_PERCENT of CHALLENGE_BALANCE at the signal's stop distance, using the symbol's
  tick size / contract size / volume steps from the open MT5 terminal (read-only), converted to the
  challenge currency. Your prop firm's platform may use other contract sizes: compare once by hand.
* Tracker: balance = start + the closed trades you log. Target, daily loss and max loss follow the
  CHALLENGE_* settings. The firm's own dashboard is the final word, also for open (floating) losses.
"""
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

import sizing
from config import settings

_INFO_CACHE: Dict[str, tuple] = {}
INFO_TTL = 300


def enabled() -> bool:
    return bool(settings.challenge_mode)


def limits() -> dict:
    b = settings.challenge_balance
    return {"name": settings.challenge_name, "balance": b, "currency": settings.challenge_currency,
            "risk_percent": settings.challenge_risk_percent, "risk_money": round(b * settings.challenge_risk_percent / 100, 2),
            "target_percent": settings.challenge_target_percent, "target_money": round(b * settings.challenge_target_percent / 100, 2),
            "daily_loss_percent": settings.challenge_daily_loss_percent, "max_loss_percent": settings.challenge_max_loss_percent,
            "max_loss_money": round(b * settings.challenge_max_loss_percent / 100, 2), "daily_basis": settings.challenge_daily_basis,
            "leverage": settings.challenge_leverage, "day_reset_utc_hour": settings.challenge_day_reset_utc_hour,
            "start": settings.challenge_start or None}


def day_start(now: datetime) -> datetime:
    """Start of the firm's trading day that contains `now` (UTC)."""
    h = settings.challenge_day_reset_utc_hour % 24
    start = now.replace(hour=h, minute=0, second=0, microsecond=0)
    return start if start <= now else start - timedelta(days=1)


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def tracker(trades: List[dict], now: Optional[datetime] = None) -> dict:
    """trades: [{closed_at, pnl}] in any order. Returns balance, progress, today's room and the verdict."""
    now = _aware(now or datetime.now(timezone.utc))
    L = limits()
    start_bal, risk = L["balance"], L["risk_money"]
    if settings.challenge_start:
        try:
            since = datetime.fromisoformat(settings.challenge_start).replace(tzinfo=timezone.utc)
            trades = [t for t in trades if _aware(t["closed_at"]) >= since]
        except ValueError:
            pass
    trades = sorted(trades, key=lambda t: _aware(t["closed_at"]))
    floor_total = start_bal - L["max_loss_money"]
    bal, breached, worst_day = start_bal, None, None
    days: Dict[datetime, dict] = {}
    for t in trades:
        d = day_start(_aware(t["closed_at"]))
        if d not in days:
            days[d] = {"start": bal, "pnl": 0.0, "trades": 0}
        bal += t["pnl"]
        days[d]["pnl"] += t["pnl"]
        days[d]["trades"] += 1
        basis = days[d]["start"] if L["daily_basis"] == "day_start" else start_bal
        if breached is None and bal < days[d]["start"] - basis * L["daily_loss_percent"] / 100 - 1e-9:
            breached = f"Daily loss limit broken on {d.date()} (by your log)"
        if breached is None and bal <= floor_total + 1e-9:
            breached = "Max loss limit reached (by your log)"
        if worst_day is None or days[d]["pnl"] < worst_day:
            worst_day = days[d]["pnl"]
    today = day_start(now)
    t_day = days.get(today, {"start": bal, "pnl": 0.0, "trades": 0})
    basis = t_day["start"] if L["daily_basis"] == "day_start" else start_bal
    daily_limit = basis * L["daily_loss_percent"] / 100
    room_today = round(daily_limit + t_day["pnl"], 2)
    room_total = round(bal - floor_total, 2)
    room = min(room_today, room_total)
    profit = bal - start_bal
    passed = profit >= L["target_money"] - 1e-9
    status = "FAILED" if breached else "PASSED" if passed else "ACTIVE"
    wins = sum(1 for t in trades if t["pnl"] > 0)
    return {
        **L, "status": status, "breached": breached, "trades": len(trades), "wins": wins,
        "current_balance": round(bal, 2), "profit": round(profit, 2),
        "progress": round(max(0.0, min(1.0, profit / L["target_money"])) if L["target_money"] else 0, 4),
        "to_target": round(max(0.0, L["target_money"] - profit), 2),
        "today": {"start": today.isoformat(), "resets_at": (today + timedelta(days=1)).isoformat(), "pnl": round(t_day["pnl"], 2),
                  "trades": t_day["trades"], "limit": round(daily_limit, 2), "room": room_today,
                  "used": round(max(0.0, -t_day["pnl"]) / daily_limit, 4) if daily_limit else 0},
        "total": {"floor": round(floor_total, 2), "room": room_total,
                  "used": round(max(0.0, start_bal - bal) / L["max_loss_money"], 4) if L["max_loss_money"] else 0},
        "trades_left_today": max(0, int(room // risk)) if risk > 0 and room > 0 else 0,
        "worst_day": round(worst_day, 2) if worst_day is not None else None,
        "can_trade": status == "ACTIVE" and room >= risk,
    }


# ------------------------------------------------------------------ lot size for the challenge account
def _tick_value(info: dict, symbol: str, convert) -> Optional[float]:
    """Money per tick per 1.0 lot in the challenge currency."""
    C = settings.challenge_currency.upper()
    acct, prof = (info.get("currency") or "").upper(), (info.get("currency_profit") or "").upper()
    base = (info.get("currency_base") or symbol[:3]).upper()
    ts, cs, price = info.get("tick_size") or 0, info.get("contract_size") or 0, info.get("price") or 0
    if acct == C:
        return info["tick_value"]
    if prof == C and ts and cs:
        return ts * cs
    if base == C and ts and cs and price:
        return ts * cs / price
    rate = convert(acct, C) if convert else None          # e.g. ZAR -> USD from the terminal's USDZAR
    return info["tick_value"] * rate if rate else None


def _margin(info: dict, symbol: str, lot: float) -> Optional[float]:
    C = settings.challenge_currency.upper()
    prof = (info.get("currency_profit") or "").upper()
    base = (info.get("currency_base") or symbol[:3]).upper()
    cs, price, lev = info.get("contract_size") or 0, info.get("price") or 0, settings.challenge_leverage or 0
    if not (cs and lev):
        return None
    if base == C:
        return round(lot * cs / lev, 2)
    if prof == C and price:
        return round(lot * cs * price / lev, 2)
    return None


def lot_for(signal, provider, convert=None) -> Optional[dict]:
    """Challenge lot for one open signal (entry/stop from the signal). Never raises."""
    try:
        if provider is None:
            return None
        sym = signal.symbol
        hit = _INFO_CACHE.get(sym)
        if hit and time.time() - hit[0] < INFO_TTL:
            info = hit[1]
        else:
            info = provider.sizing_info(sym)
            _INFO_CACHE[sym] = (time.time(), info)
        tv = _tick_value(info, sym, convert)
        if not tv:
            return {"lot": None, "why": f"can't convert {info.get('currency')} to {settings.challenge_currency}"}
        out = sizing.lot_size(settings.challenge_balance, settings.challenge_risk_percent, abs(signal.entry_price - signal.sl_price),
                              tv, info["tick_size"], info["vol_min"], info["vol_step"], info["vol_max"])
        if not out:
            return None
        out["margin"] = _margin(info, sym, out["lot"])
        out["currency"] = settings.challenge_currency
        return out
    except Exception as e:
        return {"lot": None, "why": str(e)[:120]}

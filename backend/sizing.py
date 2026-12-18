"""Take-profit ladder and lot size for a signal. Display only: it never changes how a signal is tracked.

TP1 / TP2 / TP3 = entry +/- 1R / 2R / 3R (TP_R_LEVELS), R = the stop distance. The engine still tracks
WIN / LOSS against the signal's own TP (2R), so live results stay comparable with the backtests.

Lot size = (balance x RISK_PERCENT) / money lost per lot if the stop is hit, rounded DOWN to the broker's
volume step. Balance and tick value come from the open MT5 terminal (read-only), or ACCOUNT_BALANCE.
If even the broker's minimum lot risks more than RISK_PERCENT, the minimum is shown with a warning.
"""
import math
from typing import List, Optional


def tp_ladder(side: str, entry: float, sl: float, digits: int, levels: List[float]) -> List[dict]:
    sign = 1 if side == "BUY" else -1
    dist = abs(entry - sl)
    return [{"name": f"TP{k + 1}", "r": r, "price": round(entry + sign * r * dist, digits)}
            for k, r in enumerate(levels)]


def lot_size(balance: float, risk_pct: float, dist: float, tick_value: float, tick_size: float,
             vol_min: float, vol_step: float, vol_max: float) -> Optional[dict]:
    if not (balance > 0 and risk_pct > 0 and dist > 0 and tick_value > 0 and tick_size > 0 and vol_step > 0):
        return None
    risk_money = balance * risk_pct / 100.0
    loss_per_lot = dist / tick_size * tick_value
    raw = risk_money / loss_per_lot
    lot = math.floor(raw / vol_step + 1e-9) * vol_step
    lot = round(min(lot, vol_max), 8)
    too_big = lot < vol_min
    if too_big:
        lot = vol_min
    return {"lot": round(lot, 2), "risk_money": round(lot * loss_per_lot, 2), "target_risk": round(risk_money, 2),
            "risk_pct": round(100.0 * lot * loss_per_lot / balance, 2), "over_risk": too_big}


def parse_levels(text: str) -> List[float]:
    out = []
    for p in (text or "").split(","):
        try:
            v = float(p)
        except ValueError:
            continue
        if v > 0:
            out.append(v)
    return out or [1.0, 2.0, 3.0]

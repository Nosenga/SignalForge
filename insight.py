"""Insight verdict: a second opinion on each signal from everything SignalForge can see.

Factors (each scores +1 supportive, 0 neutral, -1 against):
  - Timeframes: do the H4 / H1 / M15 trends agree with the signal's direction?
  - Other setups: did another strategy fire on the same symbol this scan, and which way?
  - News: high-impact news inside the window counts against; upcoming news is noted.
  - Funds (CFTC COT): are large speculators positioned the same way, and adding? Very stretched
    positioning in the signal's direction counts against (crowded trade).
  - Retail crowd (Myfxbook, optional): read contrarian. Most retail traders on the same side = against.

Verdict: Supportive (score >= 2), Cautious (score <= -1), otherwise Mixed.

It is ADVISORY ONLY. The verdict is computed after the strategy has picked the trade and saved it;
nothing here can change, hold or block a signal. It is stored with each signal so it can be scored
against real results (GET /api/signals/verdict-stats) before anyone trusts it.
Rule-based on purpose: no LLM decides the label.
"""
from typing import Dict, List, Optional

TF_ORDER = ["H4", "H1", "M30", "M15", "M5"]
CROWD_PCT = 60          # retail share on one side that counts as "the crowd"
CROWDED_RANGE = 90      # funds' net position in the top 10% of its 1-year range = stretched


def _f(name: str, score: int, text: str) -> dict:
    return {"name": name, "score": score, "text": text}


def timeframe_factor(side: str, trends: Dict[str, str]) -> Optional[dict]:
    want = "up" if side == "BUY" else "down"
    against = "down" if want == "up" else "up"
    known = {tf: t for tf, t in trends.items() if t in ("up", "down", "flat")}
    if not known:
        return None
    agree = [tf for tf, t in known.items() if t == want]
    oppose = [tf for tf, t in known.items() if t == against]
    listing = ", ".join(f"{tf} {known[tf]}" for tf in sorted(known, key=lambda x: TF_ORDER.index(x)
                                                              if x in TF_ORDER else 9))
    if oppose and len(oppose) >= len(agree):
        return _f("Timeframes", -1, f"Trends mostly against the {side}: {listing}.")
    if not oppose and len(agree) >= 2:
        return _f("Timeframes", 1, f"Trends line up with the {side}: {listing}.")
    return _f("Timeframes", 0, f"Trends are mixed: {listing}.")


def setups_factor(side: str, strategy: str, others: List[dict]) -> Optional[dict]:
    """others = [{"strategy", "side"}] fired on the same symbol in this scan (this signal excluded)."""
    others = [o for o in others if o["strategy"] != strategy]
    if not others:
        return None
    same = [o["strategy"] for o in others if o["side"] == side]
    opp = [o["strategy"] for o in others if o["side"] != side]
    if opp and not same:
        return _f("Other setups", -1, f"{', '.join(opp)} signalled the opposite way.")
    if same and not opp:
        return _f("Other setups", 1, f"{', '.join(same)} also signalled {side}.")
    return _f("Other setups", 0, f"Setups disagree: {', '.join(same)} {side}, {', '.join(opp)} the other way.")


def news_factor(news_ctx: Optional[dict]) -> Optional[dict]:
    if not news_ctx or news_ctx.get("status") == "off":
        return None
    st = news_ctx.get("status")
    if st == "blocked":
        return _f("News", -1, news_ctx.get("note", "High-impact news nearby."))
    if st == "unknown":
        return _f("News", 0, "Calendar unavailable; check news yourself.")
    if news_ctx.get("upcoming"):
        return _f("News", 0, news_ctx.get("note", ""))
    return _f("News", 0, "No high-impact news soon.")


def cot_factor(side: str, cot: Optional[dict], market: Optional[str]) -> Optional[dict]:
    if not cot:
        return None
    d = 1 if side == "BUY" else -1
    bias, change, pct = cot["symbol_bias"] * d, cot["symbol_change"] * d, cot["symbol_range_pct"]
    if d < 0:
        pct = 100 - pct                         # how stretched in the SELL direction
    pos = f"funds net {'long' if cot['net'] > 0 else 'short'} {market or 'the future'} " \
          f"({abs(cot['net']):,} contracts, {'+' if cot['change'] >= 0 else ''}{cot['change']:,} on the week, " \
          f"COT {cot['date']})"
    if bias > 0 and pct >= CROWDED_RANGE:
        return _f("Funds (COT)", -1, f"Crowded: {pos}, near a 1-year extreme in the {side} direction.")
    if bias > 0 and change > 0:
        return _f("Funds (COT)", 1, f"With the {side}: {pos}.")
    if bias < 0 and change < 0:
        return _f("Funds (COT)", -1, f"Against the {side}: {pos}.")
    return _f("Funds (COT)", 0, f"Mixed: {pos}.")


def sentiment_factor(side: str, sent: Optional[dict]) -> Optional[dict]:
    if not sent:
        return None
    crowd_side = "BUY" if sent["long"] >= CROWD_PCT else "SELL" if sent["short"] >= CROWD_PCT else None
    txt = f"Myfxbook traders {sent['long']:.0f}% long / {sent['short']:.0f}% short"
    if crowd_side is None:
        return _f("Retail crowd", 0, f"{txt}, no strong lean.")
    if crowd_side == side:
        return _f("Retail crowd", -1, f"{txt}: most retail traders are on the same side (contrarian warning).")
    return _f("Retail crowd", 1, f"{txt}: retail leans the other way (contrarian support).")


def verdict(sig: dict, trends: Dict[str, str], others: List[dict], news_ctx: Optional[dict],
            pos: Optional[dict]) -> dict:
    pos = pos or {}
    factors = [f for f in (
        timeframe_factor(sig["side"], trends),
        setups_factor(sig["side"], sig.get("strategy", ""), others),
        news_factor(news_ctx),
        cot_factor(sig["side"], pos.get("cot"), pos.get("cot_market")),
        sentiment_factor(sig["side"], pos.get("sentiment")),
    ) if f]
    score = sum(f["score"] for f in factors)
    label = "Supportive" if score >= 2 else "Cautious" if score <= -1 else "Mixed"
    return {"label": label, "score": score, "factors": factors}


def one_line(v: dict) -> str:
    plus = [f["name"] for f in v["factors"] if f["score"] > 0]
    minus = [f["name"] for f in v["factors"] if f["score"] < 0]
    bits = []
    if plus:
        bits.append("for: " + ", ".join(plus))
    if minus:
        bits.append("against: " + ", ".join(minus))
    return f"{v['label']} ({v['score']:+d})" + (f" · {'; '.join(bits)}" if bits else "")

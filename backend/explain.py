"""Plain-English "why" for each signal, written by a free hosted LLM, with a rule-based fallback.

The LLM only explains. It never decides: the strategy has already picked the trade and its
levels before this runs, and nothing here can change, block or approve a signal. Its text is
shown as a note in Telegram and on the dashboard.

Free providers (no card): Gemini (Google AI Studio), Groq, OpenRouter ":free" models.
Set LLM_PROVIDER and LLM_API_KEY in backend/.env (never paste the key anywhere else).
If the key is missing, the provider is down, slow or rate-limited, or the daily cap is used
up, the rule-based explanation is used instead, so signals always go out.
"""
import json
import logging
import re
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Optional

from config import settings

log = logging.getLogger("explain")

DEFAULT_MODELS = {
    "gemini": "gemini-flash-lite-latest",
    "groq": "llama-3.3-70b-versatile",
    "openrouter": "meta-llama/llama-3.3-70b-instruct:free",
}
OPENAI_STYLE_URLS = {
    "groq": "https://api.groq.com/openai/v1/chat/completions",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
}
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
COOLDOWN_AFTER_429 = timedelta(minutes=15)
MAX_WHY = 320
MAX_CAUTION = 220

SYSTEM_PROMPT = (
    "You explain forex and gold trading signals to a retail trader who enters them by hand in MetaTrader. "
    "The signal was produced by fixed technical rules; your job is only to explain it in plain English. "
    "Rules: Do NOT say whether to take or skip the trade. Do NOT change, suggest or criticise the entry, "
    "stop or target. Do NOT predict the outcome or give probabilities. Do NOT invent facts: use only the data given. "
    "Reply in exactly two lines:\n"
    "WHY: one or two short sentences (max 45 words) on what the chart rules saw.\n"
    "CAUTION: one short sentence (max 30 words) on risks to keep in mind, such as news listed in the data, "
    "context_checks that go against the signal, a wide stop, or trading against a recent move. "
    "Write CAUTION: none if nothing stands out."
)

# Phrases that would turn an explanation into a trade call. If the model writes one, its text is dropped.
_DIRECTIVE = re.compile(
    r"\b(do not|don't|dont|should not|shouldn't|avoid|skip|stay out|would not|wouldn't)\s+"
    r"(take|enter|trade|open|buy|sell)\b|\b(skip|avoid) (this|the) (trade|signal|setup)\b|"
    r"\bguarantee|\bsure (win|bet)\b|\b(high|low) probability\b|\d+\s?% (chance|probability)",
    re.IGNORECASE)

SETUP_TEXT = {
    "cross": "a fresh EMA20/EMA50 crossover in the direction of the EMA200 trend",
    "pullback": "a pullback to the 20 EMA inside an established trend, closing back in the trend direction",
    "smc": "a liquidity sweep of a recent swing, a break of structure, then a retest of the fair value gap",
}


def _setup(sig: dict) -> str:
    if sig.get("setup") in SETUP_TEXT:
        return sig["setup"]
    name = (sig.get("strategy") or "").lower()
    return "smc" if "smc" in name else "pullback" if "pullback" in name else "cross"


def rule_based(sig: dict, news_ctx: Optional[dict] = None) -> dict:
    """Always works: built from the strategy's own numbers."""
    side, tf = sig["side"], sig.get("timeframe", "")
    up = side == "BUY"
    ind = sig.get("indicators") or {}
    bits = [f"{tf} {'BUY' if up else 'SELL'} from {SETUP_TEXT[_setup(sig)]}."]
    if ind.get("rsi14") is not None:
        bits.append(f"RSI {ind['rsi14']}.")
    if sig.get("htf_trend"):
        bits.append(f"H4 trend is {sig['htf_trend']}.")
    risk = abs(sig["entry"] - sig["sl"])
    if ind.get("atr14"):
        bits.append(f"Stop is {risk / ind['atr14']:.1f}x ATR away.")
    if sig.get("tp1") is not None:
        bits.append("Plan: bank half at TP1 (1R), move the stop to entry, let the rest run to TP2.")
    caution = (news_ctx or {}).get("note", "") if (news_ctx or {}).get("status") in ("blocked", "unknown") \
        or (news_ctx or {}).get("upcoming") else ""
    return {"why": " ".join(bits)[:MAX_WHY], "caution": caution[:MAX_CAUTION], "source": "rules"}


def _prompt(sig: dict, news_ctx: Optional[dict]) -> str:
    data = {k: sig.get(k) for k in ("symbol", "timeframe", "strategy", "side", "entry", "sl", "tp", "tp1",
                                     "reason", "indicators", "htf_trend") if sig.get(k) is not None}
    if sig.get("insight"):
        data["context_checks"] = sig["insight"]     # trend agreement, positioning etc. (already decided by rules)
    data["setup_description"] = SETUP_TEXT[_setup(sig)]
    if news_ctx and news_ctx.get("status") != "off":
        data["news"] = {"status": news_ctx.get("status"), "note": news_ctx.get("note"),
                        "events": [f"{e['currency']} {e['title']} at {e['time']}"
                                   for e in (news_ctx.get("blocking", []) + news_ctx.get("upcoming", []))[:5]]}
    return "Explain this signal.\n" + json.dumps(data, default=str)


def _post(url: str, body: dict, headers: dict, timeout: float) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers=dict({"Content-Type": "application/json"}, **headers))
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _parse_reply(text: str) -> Optional[dict]:
    why = caution = ""
    for line in (text or "").splitlines():
        line = line.strip().strip("*").strip()
        low = line.lower()
        if low.startswith("why:"):
            why = line[4:].strip()
        elif low.startswith("caution:"):
            caution = line[8:].strip()
    if not why:
        return None
    if caution.lower().rstrip(".") in ("none", "n/a", "-"):
        caution = ""
    if _DIRECTIVE.search(why) or _DIRECTIVE.search(caution):
        log.warning("LLM text gave a trade call; using the rule-based explanation instead")
        return None
    return {"why": why[:MAX_WHY], "caution": caution[:MAX_CAUTION]}


class Explainer:
    def __init__(self):
        self._lock = threading.Lock()
        self.day = None
        self.calls_today = 0
        self.cooldown_until: Optional[datetime] = None
        self.last_error: Optional[str] = None
        self.last_ok_at: Optional[datetime] = None

    @staticmethod
    def provider() -> str:
        """LLM_PROVIDER, or a guess from the key when it is left blank. Only "off" (or no key) switches it off."""
        p = (settings.llm_provider or "").strip().lower()
        if p in DEFAULT_MODELS or p == "off":
            return p
        key = settings.llm_api_key.strip()
        if not key:
            return "off"
        if key.startswith("gsk_"):
            return "groq"
        if key.startswith("sk-or-"):
            return "openrouter"
        return "gemini"

    def model(self) -> str:
        m = settings.llm_model.strip()
        if m.lower() in DEFAULT_MODELS or m.lower() in ("off", "default", "auto"):
            m = ""                                   # a provider name is not a model name
        return m or DEFAULT_MODELS.get(self.provider(), "")

    def config_problem(self) -> str:
        """Plain-English reason the AI notes are off, or "" when they are on."""
        p = (settings.llm_provider or "").strip().lower()
        if p == "off":
            return "LLM_PROVIDER=off in .env: set it to gemini (or groq / openrouter)."
        if not settings.llm_api_key.strip():
            return "LLM_API_KEY is empty in .env."
        if p and p not in DEFAULT_MODELS:
            return f"LLM_PROVIDER={p} is not one of gemini, groq, openrouter, off."
        return ""

    def test(self) -> dict:
        """One real call with a sample signal, ignoring the daily cap's cooldown. For the dashboard's test button."""
        if not self.enabled():
            return {"ok": False, "source": "rules", "problem": self.config_problem()}
        sample = {"symbol": "XAUUSD", "timeframe": "H4", "strategy": "EMA_Pullback_H4", "side": "BUY",
                  "setup": "pullback", "entry": 3700.0, "sl": 3610.0, "tp": 3880.0, "tp1": 3790.0,
                  "reason": "Pullback to EMA20 in a rising trend, bullish close, RSI 55", "indicators": {"rsi14": 55.0,
                  "atr14": 36.0}, "htf_trend": None}
        self.cooldown_until = None
        out = self.explain(sample)
        return {"ok": out["source"] != "rules", "source": out["source"], "model": self.model(),
                "why": out["why"], "problem": "" if out["source"] != "rules" else (self.last_error or "unknown")}

    def enabled(self) -> bool:
        return self.provider() != "off" and bool(settings.llm_api_key.strip())

    def _budget_ok(self, now: datetime) -> bool:
        if self.day != now.date():
            self.day, self.calls_today = now.date(), 0
        if self.cooldown_until and now < self.cooldown_until:
            return False
        return self.calls_today < settings.llm_max_calls_per_day

    def _ask(self, prompt: str) -> str:
        p, key, timeout = self.provider(), settings.llm_api_key.strip(), settings.llm_timeout_seconds
        if p == "gemini":
            res = _post(GEMINI_URL.format(model=self.model()), {
                "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.3, "maxOutputTokens": 1024},
            }, {"x-goog-api-key": key}, timeout)
            parts = ((res.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
            return "\n".join(part.get("text", "") for part in parts if not part.get("thought"))
        headers = {"Authorization": f"Bearer {key}"}
        if p == "openrouter":
            headers.update({"HTTP-Referer": "http://localhost", "X-Title": "SignalForge"})
        res = _post(OPENAI_STYLE_URLS[p], {
            "model": self.model(),
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}],
            "temperature": 0.3, "max_tokens": 400,
        }, headers, timeout)
        return ((res.get("choices") or [{}])[0].get("message") or {}).get("content") or ""

    def explain(self, sig: dict, news_ctx: Optional[dict] = None, now: Optional[datetime] = None) -> dict:
        """Return {"why", "caution", "source"}; source is the provider name, or "rules". Never raises."""
        fallback = rule_based(sig, news_ctx)
        if not self.enabled():
            return fallback
        now = now or datetime.now(timezone.utc)
        with self._lock:
            if not self._budget_ok(now):
                return fallback
            self.calls_today += 1
        try:
            parsed = _parse_reply(self._ask(_prompt(sig, news_ctx)))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                self.cooldown_until = now + COOLDOWN_AFTER_429
            self.last_error = f"HTTP {e.code} from {self.provider()}"
            log.warning("LLM explanation failed: %s", self.last_error)   # never log the key or the request
            return fallback
        except Exception as e:                       # network, timeout, bad JSON: fall back quietly
            self.last_error = f"{type(e).__name__} from {self.provider()}"
            log.warning("LLM explanation failed: %s", self.last_error)
            return fallback
        if not parsed:
            self.last_error = "reply was empty or not usable"
            return fallback
        self.last_error, self.last_ok_at = None, now
        # Our own news note always wins over the model's caution: it comes from the calendar, not a guess.
        if news_ctx and news_ctx.get("status") in ("blocked", "unknown"):
            parsed["caution"] = news_ctx["note"]
        return dict(parsed, source=self.provider())

    def status(self) -> dict:
        return {"provider": self.provider(), "model": self.model() if self.provider() != "off" else None,
                "enabled": self.enabled(), "problem": "" if self.enabled() else self.config_problem(),
                "calls_today": self.calls_today,
                "max_calls_per_day": settings.llm_max_calls_per_day,
                "cooling_down": bool(self.cooldown_until and datetime.now(timezone.utc) < self.cooldown_until),
                "last_error": self.last_error,
                "last_ok_at": self.last_ok_at.isoformat() if self.last_ok_at else None}


explainer = Explainer()

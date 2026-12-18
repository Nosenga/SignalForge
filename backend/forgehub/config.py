"""ForgeHub settings, taken from SignalForge's backend/.env (see from_signalforge).

Secrets (the bot token, the hub key) live only in .env and are never logged or
sent back in a Telegram reply.
"""

import os
from dataclasses import dataclass, field

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_FILE = os.path.join(ROOT, ".env")


def read_env(path: str = ENV_FILE) -> dict:
    out = {}
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            out[k.strip()] = v
    return out


@dataclass
class Settings:
    token: str = ""
    chat_id: str = ""
    hub_key: str = ""
    utc_offset: float = 2.0
    daily_summary_at: str = ""          # "21:00" local time, blank = off
    watch_seconds: int = 60             # how often to check which Forges are up
    urls: dict = field(default_factory=dict)

    @classmethod
    def load(cls, env: dict = None) -> "Settings":
        env = {**read_env(), **os.environ} if env is None else env
        g = lambda k, d="": (env.get(k) or d).strip()     # noqa: E731
        return cls(
            token=g("TELEGRAM_BOT_TOKEN"),
            chat_id=g("TELEGRAM_CHAT_ID"),
            hub_key=g("FORGE_HUB_KEY"),
            utc_offset=float(g("DISPLAY_UTC_OFFSET_HOURS", "2")),
            daily_summary_at=g("DAILY_SUMMARY_AT"),
            watch_seconds=max(15, int(g("WATCH_SECONDS", "60"))),
            urls={
                "signalforge": g("SIGNALFORGE_URL", "http://127.0.0.1:8000").rstrip("/"),
                "scalpforge": g("SCALPFORGE_URL", "http://127.0.0.1:8765").rstrip("/"),
                "tradeforge": g("TRADEFORGE_URL", "http://127.0.0.1:8001").rstrip("/"),
                "cryptoforge": g("CRYPTOFORGE_URL", "http://127.0.0.1:5021").rstrip("/"),
            },
        )

    @classmethod
    def from_signalforge(cls, s) -> "Settings":
        return cls(token=s.telegram_bot_token.strip(), chat_id=s.telegram_chat_id.strip(),
                   hub_key=s.forge_hub_key.strip(), utc_offset=s.display_utc_offset_hours,
                   daily_summary_at=s.daily_summary_at.strip(),
                   urls={"signalforge": "", "scalpforge": s.scalpforge_url.rstrip("/"),
                         "tradeforge": s.tradeforge_url.rstrip("/"),
                         "cryptoforge": s.cryptoforge_url.rstrip("/")})

    def problems(self) -> list:
        p = []
        if not self.token:
            p.append("TELEGRAM_BOT_TOKEN is blank")
        if not self.chat_id:
            p.append("TELEGRAM_CHAT_ID is blank")
        if not self.hub_key:
            p.append("FORGE_HUB_KEY is blank (SignalForge and TradeForge will refuse the hub)")
        return p

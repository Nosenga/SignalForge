from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship
from datetime import datetime, timezone
from database import Base
import json

class Strategy(Base):
    __tablename__ = "strategies"
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True, nullable=False, index=True)
    is_active = Column(Boolean, default=True, nullable=False)
    signals = relationship("Signal", back_populates="strategy")

class Signal(Base):
    __tablename__ = "signals"
    id = Column(Integer, primary_key=True)
    strategy_id = Column(Integer, ForeignKey("strategies.id"), nullable=False)
    symbol = Column(String, nullable=False, index=True)
    side = Column(String, nullable=False)  # BUY / SELL
    entry_price = Column(Float, nullable=False)
    sl_price = Column(Float, nullable=False)
    tp_price = Column(Float, nullable=False)
    entry_type = Column(String, default="market", nullable=False)
    lot_size = Column(Float, default=0.01, nullable=False)
    status = Column(String, default="PENDING", nullable=False, index=True)
    timestamp = Column(DateTime, nullable=False)        # bar-close time from Pine
    received_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    closed_at = Column(DateTime, nullable=True)
    raw_payload = Column(Text, nullable=True)
    strategy = relationship("Strategy", back_populates="signals")

    def _payload(self) -> dict:
        try:
            return json.loads(self.raw_payload or "{}")
        except ValueError:
            return {}

    @property
    def result_r(self):
        """R multiple for an auto-tracked result (WIN / LOSS / EXPIRED), else None."""
        return (self._payload().get("result") or {}).get("r")

    @property
    def exit_price(self):
        return (self._payload().get("result") or {}).get("exit")

    @property
    def tp1_price(self):
        """Scale-out first target (close part, stop to entry), if the signal has one."""
        return self._payload().get("tp1")

    @property
    def tp_levels(self):
        """TP1/TP2/TP3 ladder (display only), [{name, r, price}]."""
        return self._payload().get("tps")

    @property
    def exit_rule(self):
        """No-stop setups (SMA50_Trend): how the trade is closed, in words. The stored SL is a reference only."""
        return self._payload().get("exit_rule")

    @property
    def sizing(self):
        """Suggested lot: {lot, risk_money, risk_pct, currency, balance, over_risk}."""
        return self._payload().get("sizing")

    @property
    def watch_only(self):
        """Watch-only tier: the setup did NOT pass the held-out backtest on this symbol (UNPROVEN)."""
        return bool(self._payload().get("watch_only"))

    @property
    def interval(self):
        return self._payload().get("interval")

    @property
    def why(self):
        """Plain-English explanation (LLM or rule-based). Explains only; never changed the signal."""
        return self._payload().get("why")

    @property
    def why_caution(self):
        return self._payload().get("why_caution")

    @property
    def why_source(self):
        return self._payload().get("why_source")

    @property
    def result_detail(self):
        return (self._payload().get("result") or {}).get("detail")

    @property
    def tp1_hit(self):
        return bool(self._payload().get("tp1_hit"))

    @property
    def verdict(self):
        """Advisory insight verdict (Supportive / Mixed / Cautious). Never changed the signal."""
        return (self._payload().get("verdict") or {}).get("label")

    @property
    def verdict_score(self):
        return (self._payload().get("verdict") or {}).get("score")

    @property
    def verdict_factors(self):
        return [f"{f['name']}: {f['text']}" for f in (self._payload().get("verdict") or {}).get("factors", [])]

    @property
    def ml_p(self):
        """Advisory ML win chance (0-1) from ml_score.py. Never changed the signal."""
        return (self._payload().get("ml") or {}).get("p")

    @property
    def ml_band(self):
        return (self._payload().get("ml") or {}).get("band")

    @property
    def ml_base(self):
        return (self._payload().get("ml") or {}).get("base")

    @property
    def news_note(self):
        return (self._payload().get("news") or {}).get("note")

    @property
    def strategy_name(self) -> str:
        return self.strategy.name if self.strategy else ""


class ChallengeTrade(Base):
    """A closed trade on the prop-firm challenge account, logged by hand (challenge mode)."""
    __tablename__ = "challenge_trades"
    id = Column(Integer, primary_key=True)
    closed_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
    pnl = Column(Float, nullable=False)          # profit (+) or loss (-) in the challenge currency, after costs
    symbol = Column(String, nullable=True)
    signal_id = Column(Integer, nullable=True)
    note = Column(String, nullable=True)

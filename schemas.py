from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional

class WebhookPayload(BaseModel):
    secret: str
    strategy: str
    symbol: str
    side: str = Field(pattern="^(BUY|SELL)$")
    entry: float
    sl: float
    tp: float
    time: int  # Pine's time in ms
    lot: Optional[float] = 0.01
    entry_type: Optional[str] = "market"

class SignalOut(BaseModel):
    id: int
    strategy_name: str
    symbol: str
    side: str
    entry_price: float
    sl_price: float
    tp_price: float
    entry_type: str
    lot_size: float
    status: str
    timestamp: datetime
    received_at: datetime
    closed_at: Optional[datetime]
    result_r: Optional[float] = None
    tp1_price: Optional[float] = None
    exit_price: Optional[float] = None
    interval: Optional[str] = None
    why: Optional[str] = None
    why_caution: Optional[str] = None
    why_source: Optional[str] = None
    news_note: Optional[str] = None
    verdict: Optional[str] = None
    result_detail: Optional[str] = None
    tp1_hit: bool = False
    watch_only: bool = False
    tp_levels: Optional[list] = None
    exit_rule: Optional[str] = None
    sizing: Optional[dict] = None
    verdict_score: Optional[int] = None
    verdict_factors: Optional[list] = None
    ml_p: Optional[float] = None
    ml_band: Optional[str] = None
    ml_base: Optional[float] = None

    class Config:
        from_attributes = True

class StrategyOut(BaseModel):
    id: int
    name: str
    is_active: bool

    class Config:
        from_attributes = True
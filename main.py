from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
from sqlalchemy.orm import Session
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional
import asyncio
import json
import logging

from database import Base, engine, get_db, SessionLocal
from models import Strategy, Signal
from schemas import WebhookPayload, SignalOut, StrategyOut
from config import settings
from signal_engine import engine as signal_engine, DISCLAIMER
import btc_alert
import hub_api

Base.metadata.create_all(bind=engine)

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("lazytrader")

STATIC_DIR = Path(__file__).parent / "static"


def _run_scan():
    db = SessionLocal()
    try:
        return signal_engine.scan(db)
    finally:
        db.close()


async def _auto_scan_loop():
    """Scan once at startup, then shortly after every candle closes (unless paused from the Forge Hub)."""
    if signal_engine.is_configured() and not hub_api.is_paused():
        await asyncio.to_thread(_run_scan)
    while True:
        run_at = signal_engine.next_bar_close() + timedelta(seconds=settings.scan_delay_seconds)
        signal_engine.next_scan_at = run_at
        await asyncio.sleep(max(1.0, (run_at - datetime.now(timezone.utc)).total_seconds()))
        if hub_api.is_paused():
            log.info("Auto-scan skipped: paused from the Forge Hub (/resume signal to restart)")
            continue
        if not signal_engine.is_configured():
            log.warning("Auto-scan skipped: no market data API key set in .env")
            continue
        try:
            results = await asyncio.to_thread(_run_scan)
            log.info("Auto-scan done: %s", ", ".join(f"{r['symbol']} {r['interval']}={r['status']}" for r in results))
        except Exception:
            log.exception("Auto-scan failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db = SessionLocal()
    try:
        signal_engine.retire_unscanned(db)      # no API calls needed, so do it even without a key
    finally:
        db.close()
    task = asyncio.create_task(_auto_scan_loop()) if settings.auto_scan else None
    btc = (asyncio.create_task(btc_alert.loop(hub_api.is_paused))
           if settings.btc_alert and settings.telegram_bot_token and settings.telegram_chat_id else None)
    hub = _start_forgehub()
    yield
    if task:
        task.cancel()
    if btc:
        btc.cancel()
    if hub:
        hub.stop()


def _start_forgehub():
    """ForgeHub's command listener (Telegram /status, /pause, /resume, /today) runs inside SignalForge."""
    if not (settings.forge_hub_commands and settings.telegram_bot_token and settings.telegram_chat_id):
        return None
    import threading
    from forgehub.config import Settings as HubSettings
    from forgehub.hub import Hub
    from forgehub import forges as fg
    hs = HubSettings.from_signalforge(settings)
    hub = Hub(hs, forges=fg.build(hs, local=hub_api.LocalForge()))
    threading.Thread(target=hub.run_when_free, args=("SignalForge",), name="forgehub", daemon=True).start()
    return hub


app = FastAPI(title="SignalForge (TradeForge)", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(hub_api.router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def _dt_from_ms(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc)

@app.post("/webhook/{strategy_name}")
async def receive_webhook(strategy_name: str, request: Request, db: Session = Depends(get_db)):
    # 1. Unknown strategy → 404 before anything else
    strategy = db.query(Strategy).filter(Strategy.name == strategy_name).first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Unknown strategy")

    # 2. Parse + validate
    try:
        body = await request.json()
        payload = WebhookPayload(**body)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Invalid payload: {e}")

    # 3. Secret check (single global)
    if payload.secret != settings.webhook_secret:
        raise HTTPException(status_code=401, detail="Unauthorized")

    # 4. Strategy name in URL must match body
    if payload.strategy != strategy_name:
        raise HTTPException(status_code=400, detail="Strategy name mismatch")

    # 5. Strategy disabled → accept but don't store (so TradingView doesn't retry)
    if not strategy.is_active:
        return {"status": "ignored", "reason": "strategy disabled"}

    # 6. Dedupe on (symbol, strategy, timestamp)
    ts = _dt_from_ms(payload.time)
    existing = db.query(Signal).filter(
        Signal.strategy_id == strategy.id,
        Signal.symbol == payload.symbol,
        Signal.timestamp == ts,
    ).first()
    if existing:
        return {"status": "duplicate", "signal_id": existing.id}

    # 7. Insert
    sig = Signal(
        strategy_id=strategy.id,
        symbol=payload.symbol,
        side=payload.side,
        entry_price=payload.entry,
        sl_price=payload.sl,
        tp_price=payload.tp,
        entry_type=payload.entry_type or "market",
        lot_size=payload.lot or 0.01,
        status="PENDING",
        timestamp=ts,
        raw_payload=json.dumps(body),
    )
    db.add(sig)
    db.commit()
    db.refresh(sig)
    return {"status": "success", "signal_id": sig.id}

@app.get("/api/signals", response_model=List[SignalOut])
def get_signals(
    status: Optional[str] = None,
    strategy: Optional[str] = None,
    db: Session = Depends(get_db),
):
    q = db.query(Signal).join(Strategy)
    if status:
        q = q.filter(Signal.status == status)
    if strategy:
        q = q.filter(Strategy.name == strategy)
    return q.order_by(Signal.received_at.desc()).limit(200).all()

@app.get("/api/strategies", response_model=List[StrategyOut])
def get_strategies(db: Session = Depends(get_db)):
    return db.query(Strategy).all()

@app.put("/api/strategies/{strategy_id}/toggle", response_model=StrategyOut)
def toggle_strategy(strategy_id: int, db: Session = Depends(get_db)):
    s = db.query(Strategy).filter(Strategy.id == strategy_id).first()
    if not s:
        raise HTTPException(404, "Strategy not found")
    s.is_active = not s.is_active
    db.commit()
    db.refresh(s)
    return s

@app.post("/api/signals/{signal_id}/close", response_model=SignalOut)
def close_signal(signal_id: int, db: Session = Depends(get_db)):
    s = db.query(Signal).filter(Signal.id == signal_id).first()
    if not s:
        raise HTTPException(404, "Signal not found")
    if s.status != "PENDING":      # already closed or auto-tracked (WIN / LOSS / EXPIRED)
        return s
    s.status = "CLOSED"
    s.closed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(s)
    return s

# ---------------------------------------------------------------- signal engine
@app.post("/api/scan")
async def scan_now():
    """Fetch the latest candles and run the strategy for every symbol now."""
    if not signal_engine.is_configured():
        raise HTTPException(400, "No market data API key set. Add TWELVEDATA_API_KEY to .env and restart.")
    results = await asyncio.to_thread(_run_scan)
    return {"disclaimer": DISCLAIMER, "results": results}

@app.get("/api/signals/stats")
def signal_stats(db: Session = Depends(get_db)):
    """Live results of auto-tracked signals (WIN / LOSS / EXPIRED) per strategy."""
    return signal_engine.live_stats(db)

@app.get("/api/signals/verdict-stats")
def verdict_stats(db: Session = Depends(get_db)):
    """Closed signals grouped by their advisory insight verdict, to see whether it is worth anything."""
    return signal_engine.verdict_stats(db)

@app.get("/api/signals/ml-stats")
def ml_stats(db: Session = Depends(get_db)):
    """Closed signals grouped by their advisory ML score band: predicted vs actual win rate."""
    return signal_engine.ml_stats(db)

@app.post("/api/explain/test")
async def explain_test():
    """Ask the AI to explain a sample signal now, to check the key and model work (uses 1 call)."""
    import explain
    return await asyncio.to_thread(explain.explainer.test)

@app.post("/api/telegram/test")
async def telegram_test():
    """Send a test message to your Telegram chat."""
    import notifier
    if not notifier.enabled():
        raise HTTPException(400, "Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env and restart.")
    ok = await asyncio.to_thread(notifier.send, "✅ SignalForge is connected. New live signals will arrive here.")
    if not ok:
        raise HTTPException(502, "Telegram rejected the message. Check the token and chat id (see the server log).")
    return {"status": "sent"}

@app.get("/api/telegram/chats")
async def telegram_chats():
    """After you send any message to your bot, this lists the chat ids it can see."""
    import notifier
    try:
        return {"chats": await asyncio.to_thread(notifier.find_chat_ids)}
    except RuntimeError as e:
        raise HTTPException(400, str(e))

@app.get("/api/backfill")
async def backfill(days: Optional[int] = None):
    """Historical (would-have) signals over the past `days`, with win/loss. Nothing is saved."""
    if not signal_engine.is_configured():
        raise HTTPException(400, "No market data API key set. Add TWELVEDATA_API_KEY to .env and restart.")
    return await asyncio.to_thread(signal_engine.backfill, days)

@app.get("/api/research/fetch-history")
async def fetch_history(intervals: str = "15min,1h,4h", bars: int = 5000):
    """Download the longest history the plan allows (1 credit per symbol/timeframe) to
    research_data/*.csv, for offline strategy research. Uses ~9 credits."""
    if not signal_engine.is_configured():
        raise HTTPException(400, "No market data API key set.")
    return await asyncio.to_thread(_fetch_history, intervals, bars)

def _fetch_history(intervals: str, bars: int):
    from market_data import ProviderError, closed_candles
    out_dir = Path(__file__).parent / "research_data"
    out_dir.mkdir(exist_ok=True)
    saved, errors = [], []
    for interval in [i.strip() for i in intervals.split(",") if i.strip()]:
        for symbol in signal_engine.symbols:
            for p in signal_engine._providers():
                try:
                    candles = closed_candles(p.get_candles(symbol, interval, min(bars, 5000)), interval)
                except ProviderError as e:
                    errors.append(f"{symbol} {interval} {p.name}: {e}")
                    continue
                path = out_dir / f"{symbol}_{interval}.csv"
                with open(path, "w", encoding="utf-8") as f:
                    f.write("time,open,high,low,close\n")
                    for c in candles:
                        f.write(f"{c.time.isoformat()},{c.open},{c.high},{c.low},{c.close}\n")
                saved.append({"file": path.name, "bars": len(candles), "provider": p.name,
                              "from": candles[0].time.isoformat(), "to": candles[-1].time.isoformat()})
                break
    return {"saved": saved, "errors": errors}

@app.get("/api/news")
async def upcoming_news():
    """High-impact events in the next 24h for the live symbols' currencies (ForexFactory, cached 1h)."""
    import news
    if news.mode() != "off":
        await asyncio.to_thread(news.calendar.refresh)
    return news.calendar.status(signal_engine.symbols)

# ------------------------------------------------------------------ prop-firm challenge mode (display only)
import challenge
from models import ChallengeTrade
from pydantic import BaseModel as _BM


class ChallengeTradeIn(_BM):
    pnl: float
    symbol: Optional[str] = None
    signal_id: Optional[int] = None
    note: Optional[str] = None
    closed_at: Optional[datetime] = None


def _challenge_convert(prov):
    def convert(frm: str, to: str):
        if not frm or not to or frm == to or not hasattr(prov, "quotes"):
            return None
        try:
            q = prov.quotes([to + frm, frm + to])
        except Exception:
            return None
        if (to + frm) in q:                       # e.g. USDZAR: 1 USD = x ZAR, so ZAR -> USD = 1/x
            return 1.0 / ((q[to + frm]["bid"] + q[to + frm]["ask"]) / 2)
        if (frm + to) in q:
            return (q[frm + to]["bid"] + q[frm + to]["ask"]) / 2
        return None
    return convert


@app.get("/api/challenge")
def challenge_status(db: Session = Depends(get_db)):
    if not challenge.enabled():
        return {"enabled": False, **challenge.limits()}
    rows = db.query(ChallengeTrade).order_by(ChallengeTrade.closed_at.desc()).all()
    out = challenge.tracker([{"closed_at": r.closed_at, "pnl": r.pnl} for r in rows])
    out["enabled"] = True
    out["journal"] = [{"id": r.id, "closed_at": challenge._aware(r.closed_at).isoformat(), "pnl": r.pnl, "symbol": r.symbol,
                       "signal_id": r.signal_id, "note": r.note} for r in rows[:100]]
    prov = next((p for p in signal_engine._providers() if hasattr(p, "sizing_info")), None)
    conv = _challenge_convert(prov) if prov else None
    lots = {}
    for sig in db.query(Signal).filter(Signal.status == "PENDING").order_by(Signal.received_at.desc()).limit(80):
        lots[sig.id] = challenge.lot_for(sig, prov, conv)
    out["lots"] = lots
    return out


@app.post("/api/challenge/trades")
def challenge_add_trade(t: ChallengeTradeIn, db: Session = Depends(get_db)):
    if not challenge.enabled():
        raise HTTPException(400, "Challenge mode is off: set CHALLENGE_MODE=true in .env")
    if abs(t.pnl) > settings.challenge_balance:
        raise HTTPException(400, "That P/L is bigger than the whole account: check the number")
    row = ChallengeTrade(pnl=round(t.pnl, 2), symbol=(t.symbol or "").upper()[:20] or None, signal_id=t.signal_id,
                         note=(t.note or "")[:200] or None, closed_at=t.closed_at or datetime.now(timezone.utc))
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id}


@app.delete("/api/challenge/trades/{trade_id}")
def challenge_delete_trade(trade_id: int, db: Session = Depends(get_db)):
    row = db.get(ChallengeTrade, trade_id)
    if row is None:
        raise HTTPException(404, "No such trade")
    db.delete(row); db.commit()
    return {"deleted": trade_id}


@app.get("/api/quotes")
async def live_quotes(symbols: str = ""):
    """Live bid/ask for the dashboard (MT5 only, read-only). symbols = comma separated, max 40."""
    wanted = [x.strip().upper() for x in symbols.split(",") if x.strip()]
    return await asyncio.to_thread(signal_engine.quotes, wanted)

@app.get("/api/engine/status")
def engine_status():
    """Provider, API usage, last scan per symbol (trend, indicators) and next scheduled scan."""
    return signal_engine.status()

@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(STATIC_DIR / "index.html")

@app.get("/health")
def health():
    return {"status": "ok"}
"""Status/pause/today for SignalForge, used by ForgeHub (forgehub/, the Telegram bot listener running in this app).

Every route needs the X-Forge-Hub-Key header to match FORGE_HUB_KEY in .env.
With FORGE_HUB_KEY blank, the routes are switched off (403).

Pause stops the automatic scans, so no new signals are made. Signals already
open are checked again on the first scan after you resume. Manual "Scan now"
on the dashboard still works while paused.
"""
import hmac
import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from models import Signal

STATE_FILE = Path(__file__).parent / "hub_state.json"
router = APIRouter(prefix="/api/hub", include_in_schema=False)


def is_paused() -> bool:
    try:
        return bool(json.loads(STATE_FILE.read_text(encoding="utf-8")).get("paused"))
    except (OSError, ValueError):
        return False


def set_paused(paused: bool) -> None:
    STATE_FILE.write_text(json.dumps({"paused": paused, "at": datetime.now(timezone.utc).isoformat()}),
                          encoding="utf-8")


def require_key(x_forge_hub_key: str = Header(default="")):
    want = settings.forge_hub_key
    if not want or not hmac.compare_digest(x_forge_hub_key.encode(), want.encode()):
        raise HTTPException(403, "Forge Hub key missing or wrong (FORGE_HUB_KEY in backend/.env)")


def _utc(t):
    if t is None:
        return None
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)


@router.get("/status", dependencies=[Depends(require_key)])
def hub_status(db: Session = Depends(get_db)):
    from signal_engine import engine
    open_n = db.query(Signal).filter(Signal.status == "PENDING").count()
    lines = [f"{', '.join(engine.symbols)} on {', '.join(engine.intervals)}",
             f"{open_n} open signal(s)"]
    if engine.last_scan_at:
        lines.append(f"Last scan {engine.last_scan_at.strftime('%H:%M')} UTC")
    if not engine.is_configured():
        lines.append("No market data key set, so it cannot scan")
    if not settings.auto_scan:
        lines.append("AUTO_SCAN is off in .env")
    return {"paused": is_paused(), "lines": lines}


@router.post("/pause", dependencies=[Depends(require_key)])
def hub_pause():
    set_paused(True)
    return {"message": "Auto-scans paused, so no new signals. Open signals are checked again when you resume."}


@router.post("/resume", dependencies=[Depends(require_key)])
def hub_resume():
    set_paused(False)
    return {"message": "Auto-scans back on from the next candle close."}


@router.get("/today", dependencies=[Depends(require_key)])
def hub_today(db: Session = Depends(get_db)):
    midnight = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    closed = [s for s in db.query(Signal).filter(Signal.status.in_(("WIN", "LOSS", "EXPIRED"))).all()
              if _utc(s.closed_at) and _utc(s.closed_at) >= midnight]
    new = [s for s in db.query(Signal).all()
           if _utc(s.received_at) and _utc(s.received_at) >= midnight and s.status not in ("HELD", "RETIRED")]
    return {
        "closed": len(closed),
        "wins": sum(s.status == "WIN" for s in closed),
        "losses": sum(s.status == "LOSS" for s in closed),
        "expired": sum(s.status == "EXPIRED" for s in closed),
        "net_r": round(sum(s.result_r or 0.0 for s in closed), 2),
        "new": len(new),
        "open": db.query(Signal).filter(Signal.status == "PENDING").count(),
    }


class LocalForge:
    """ForgeHub's in-process adapter for SignalForge (used when the listener runs inside SignalForge)."""
    key, name, icon, can_pause = "signalforge", "SignalForge", "📡", True
    label = "📡 SignalForge"

    @staticmethod
    def _with_db(fn):
        from database import SessionLocal
        db = SessionLocal()
        try:
            return fn(db)
        finally:
            db.close()

    def alive(self):
        return True

    def status(self):
        return self._with_db(hub_status)

    def pause(self):
        return hub_pause()["message"]

    def resume(self):
        return hub_resume()["message"]

    def today(self):
        return self._with_db(hub_today)

"""ForgeHub: the Telegram bot every Forge reports to.

The same files live in SignalForge (backend/forgehub) and TradeForge (Backend/engine/src/forgehub).
The command listener (/status, /pause, /resume, /today) runs in whichever of the two is open;
if both are, one listens and the other takes over when it closes (forgehub/hub.py, LOCK_PORT).
"""

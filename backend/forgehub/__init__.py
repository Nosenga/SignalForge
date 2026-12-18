"""ForgeHub: the Telegram bot every Forge reports to. It runs inside SignalForge.

Alerts: each Forge sends its own messages to the bot, tagged with its name.
Commands (/status, /pause, /resume, /today): answered by the listener below,
started from main.py when SignalForge starts (FORGE_HUB_COMMANDS=true).
"""

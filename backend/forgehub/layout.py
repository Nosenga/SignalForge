"""The ForgeHub message layout, the same in every Forge (copied, not imported, so each Forge runs on its own).

    📡 SignalForge │ 📈 SIGNAL · ⚠️ UNPROVEN
    <bold title line>
    <body>
"""

FORGES = {"signalforge": "📡 <b>SignalForge</b>", "tradeforge": "🛠 <b>TradeForge</b>",
          "scalpforge": "⚡ <b>ScalpForge</b>", "cryptoforge": "🪙 <b>CryptoForge</b>",
          "forgehub": "🧭 <b>ForgeHub</b>"}
KINDS = {"signal": "📈 <b>SIGNAL</b>", "activity": "⚙️ <b>ACTIVITY</b>", "result": "📊 <b>RESULT</b>",
         "warning": "⚠️ <b>WARNING</b>", "lab": "🧪 <b>LAB</b>", "hub": "🧭 <b>HUB</b>"}
UNPROVEN = " · ⚠️ <b>UNPROVEN</b>"


def header(forge: str, kind: str = "activity", unproven: bool = False) -> str:
    return f"{FORGES[forge]} │ {KINDS.get(kind, KINDS['activity'])}{UNPROVEN if unproven else ''}"


def wrap(forge: str, kind: str, html: str, unproven: bool = False) -> str:
    return f"{header(forge, kind, unproven)}\n{html}"

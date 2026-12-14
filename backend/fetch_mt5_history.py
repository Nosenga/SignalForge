"""Download long M15/H1/H4 history (with spread) from a running MT5 terminal, for ml_filter.py.

Read-only: it only calls copy_rates_from_pos and symbol_info. It never sends orders and
never calls mt5.shutdown(), so another program using the same terminal (ScalpForge) is
not disturbed. Uses NO Twelve Data credits.

The SignalForge venv may not have the MetaTrader5 package; run it with any Python that
does, e.g. ScalpForge's:

    ..\\..\\ScalpForge\\.venv\\Scripts\\python.exe fetch_mt5_history.py

Output: research_data/mt5/{SYMBOL}_{interval}.csv  (UTC open time, bid OHLC, spread in price)

Only some timeframes or symbols:  fetch_mt5_history.py 5min XAUUSD USDJPY
(M5 is limited by the terminal's "Max bars in chart", 100,000 by default: about 16 months.)
"""
import os
import sys
from datetime import datetime, timedelta

import pandas as pd

SYMBOLS = ["XAUUSD", "EURUSD", "USDJPY"]
TFS = {"5min": "TIMEFRAME_M5", "15min": "TIMEFRAME_M15", "1h": "TIMEFRAME_H1", "4h": "TIMEFRAME_H4"}
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "research_data", "mt5")


def us_dst(t: datetime) -> bool:
    """US daylight saving: second Sunday of March 02:00 to first Sunday of November 02:00."""
    def nth_sunday(month, n):
        d = datetime(t.year, month, 1)
        d += timedelta(days=(6 - d.weekday()) % 7)
        return d + timedelta(weeks=n - 1)
    return nth_sunday(3, 2) <= t < nth_sunday(11, 1)


def server_to_utc(ts: pd.Series) -> pd.Series:
    """HFM-style servers run on New York time + 7h (UTC+2 winter, UTC+3 summer)."""
    ny = ts - pd.Timedelta(hours=7)
    off = ny.map(lambda t: 4 if us_dst(t.to_pydatetime()) else 5)   # NY = UTC-4 / UTC-5
    return ny + pd.to_timedelta(off, unit="h")


def main():
    import MetaTrader5 as mt5
    if mt5.terminal_info() is None and not mt5.initialize():
        sys.exit(f"Could not reach MT5: {mt5.last_error()}. Is the terminal open and logged in?")
    os.makedirs(OUT, exist_ok=True)
    args = sys.argv[1:]
    tfs = {k: v for k, v in TFS.items() if k in args} or {k: v for k, v in TFS.items() if k != "5min"}
    for sym in [a.upper() for a in args if a not in TFS] or SYMBOLS:
        info = mt5.symbol_info(sym)
        if info is None:
            print(f"{sym}: not offered by this broker, skipped")
            continue
        mt5.symbol_select(sym, True)
        for name, tf in tfs.items():
            r = None
            for n in (200000, 100000, 99000, 50000, 20000):
                r = mt5.copy_rates_from_pos(sym, getattr(mt5, tf), 0, n)
                if r is not None and len(r):
                    break
            if r is None or not len(r):
                print(f"{sym} {name}: no data ({mt5.last_error()})")
                continue
            df = pd.DataFrame(r)
            df["time"] = server_to_utc(pd.to_datetime(df["time"], unit="s"))
            df["spread"] = df["spread"] * info.point
            df = df[["time", "open", "high", "low", "close", "spread"]].iloc[:-1]   # drop the forming bar
            df.to_csv(os.path.join(OUT, f"{sym}_{name}.csv"), index=False)
            print(f"{sym} {name}: {len(df)} bars {df['time'].iloc[0]} -> {df['time'].iloc[-1]}, "
                  f"median spread {df['spread'].median():.5g}")


if __name__ == "__main__":
    main()

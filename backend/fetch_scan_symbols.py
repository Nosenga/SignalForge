"""Download H4/H1/M15 history (with spread) + symbol specs for the symbol scan, from a running MT5 terminal.

Read-only: copy_rates_from_pos, symbol_info, symbols_get only. Never sends orders, never calls
mt5.shutdown() (ScalpForge may share the terminal). No Twelve Data credits.

Run with a Python that has the MetaTrader5 package, e.g. ScalpForge's:
    ..\\..\\ScalpForge\\.venv\\Scripts\\python.exe fetch_scan_symbols.py            (default list below)
    ..\\..\\ScalpForge\\.venv\\Scripts\\python.exe fetch_scan_symbols.py EURAUD UK100

Broker names with prefixes/suffixes (#ETHUSD, UK100.cash ...) are matched to the plain name.
Output: research_data/mt5_scan/{NAME}_{4h,1h,15min}.csv and specs.json (merged), plus
research_data/mt5_scan/all_symbols.txt (every symbol the broker offers, for picking more).
"""
import json
import os
import re
import sys

import pandas as pd

from fetch_mt5_history import server_to_utc

DEFAULT = ["EURAUD", "GBPAUD", "AUDNZD", "EURCAD", "GBPCAD", "AUDCAD", "EURCHF", "GBPCHF", "CHFJPY",
           "NZDJPY", "EURNZD", "GBPNZD", "NZDCAD", "AUDCHF", "CADCHF", "NZDCHF",
           "XPTUSD", "XPDUSD", "UKOIL", "NATGAS", "UK100", "JP225", "HK50", "FRA40", "AUS200", "ESP35",
           "ETHUSD", "LTCUSD", "XRPUSD", "SOLUSD"]
TFS = {"15min": "TIMEFRAME_M15", "1h": "TIMEFRAME_H1", "4h": "TIMEFRAME_H4"}
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "research_data", "mt5_scan")


def clean(name):
    return re.sub(r"[^A-Z0-9]", "", name.upper().split(".")[0])


def main():
    import MetaTrader5 as mt5
    if mt5.terminal_info() is None and not mt5.initialize():
        sys.exit(f"Could not reach MT5: {mt5.last_error()}. Is the terminal open and logged in?")
    os.makedirs(OUT, exist_ok=True)
    every = mt5.symbols_get() or []
    with open(os.path.join(OUT, "all_symbols.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(sorted(f"{s.name}\t{s.path}" for s in every)) + "\n")
    by_clean = {}
    for s in every:
        by_clean.setdefault(clean(s.name), s.name)
    specs_path = os.path.join(OUT, "specs.json")
    specs = json.load(open(specs_path)) if os.path.exists(specs_path) else {}
    for want in [a.upper() for a in sys.argv[1:]] or DEFAULT:
        broker = by_clean.get(clean(want))
        if broker is None:
            print(f"{want}: not offered by this broker, skipped")
            continue
        mt5.symbol_select(broker, True)
        info = mt5.symbol_info(broker)
        got = 0
        for name, tf in TFS.items():
            r = None
            for n in (200000, 100000, 99000, 50000, 20000):
                r = mt5.copy_rates_from_pos(broker, getattr(mt5, tf), 0, n)
                if r is not None and len(r):
                    break
            if r is None or not len(r):
                print(f"{want} ({broker}) {name}: no data ({mt5.last_error()})")
                continue
            df = pd.DataFrame(r)
            df["time"] = server_to_utc(pd.to_datetime(df["time"], unit="s"))
            df["spread"] = df["spread"] * info.point
            df = df[["time", "open", "high", "low", "close", "spread"]].iloc[:-1]
            df.to_csv(os.path.join(OUT, f"{want}_{name}.csv"), index=False)
            got += 1
            print(f"{want} ({broker}) {name}: {len(df)} bars {df['time'].iloc[0]} -> {df['time'].iloc[-1]}, "
                  f"median spread {df['spread'].median():.5g}")
        if got:
            specs[want] = dict(broker=broker, digits=info.digits, point=info.point, swap_mode=info.swap_mode,
                               swap_long=info.swap_long, swap_short=info.swap_short, rollover3=info.swap_rollover3days,
                               contract=info.trade_contract_size, spread_now=info.spread * info.point)
    with open(specs_path, "w", encoding="utf-8") as f:
        json.dump(specs, f, indent=1)
    print("done")


if __name__ == "__main__":
    main()

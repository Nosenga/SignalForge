"""Start SignalForge and open its dashboard.

    .\\start_signalforge.bat      (or double-click it)

Ctrl+C stops it. If SignalForge is already running, this only opens the
dashboard, so running it twice never starts a second scanner.
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent / "backend"
PORT = 8000  # TradeForge uses 8001 and 5173
URL = f"http://127.0.0.1:{PORT}"
APP_TITLE = "SignalForge (TradeForge)"  # the FastAPI title in main.py

START_TIMEOUT = 120  # seconds
STOP_TIMEOUT = 20


def say(text):
    print(f"[SignalForge] {text}", flush=True)


def port_open():
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=1):
            return True
    except OSError:
        return False


def ready():
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with direct.open(f"{URL}/openapi.json", timeout=5) as reply:
            return json.load(reply)["info"]["title"] == APP_TITLE
    except (OSError, ValueError, KeyError, TypeError):
        return False


def stop(server):
    """Ctrl+C reaches the server too, so let it close cleanly before forcing it."""
    try:
        server.wait(timeout=STOP_TIMEOUT)
    except subprocess.TimeoutExpired:
        if os.name == "nt":  # /T also stops the worker that --reload starts
            subprocess.run(["taskkill", "/PID", str(server.pid), "/T", "/F"], capture_output=True)
        else:
            server.terminate()


def main():
    if port_open():
        if not ready():
            sys.exit(f"[SignalForge] Port {PORT} is taken by something that isn't answering as "
                     "SignalForge. Close it and try again.")
        say(f"Already running, so I'm just opening {URL}")
        webbrowser.open(URL)
        return 0

    say(f"Starting on {URL} ...")
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "main:app", "--reload", "--port", str(PORT)],
        cwd=BACKEND_DIR)
    try:
        deadline = time.monotonic() + START_TIMEOUT
        up = False
        while not up and server.poll() is None and time.monotonic() < deadline:
            time.sleep(1)
            up = ready()
        if up:
            webbrowser.open(URL)
            say(f"Ready: {URL}   Press Ctrl+C to stop.")
        elif server.poll() is None:
            say("It did not come up. The reason is in the messages above. Press Ctrl+C to stop.")
        code = server.wait()
        say(f"SignalForge has stopped (exit code {code}).")
        return code
    except KeyboardInterrupt:
        say("Stopping ...")
        stop(server)
        say("Stopped.")
        return 0


if __name__ == "__main__":
    sys.exit(main())

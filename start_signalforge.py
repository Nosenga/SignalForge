"""Start SignalForge and open its dashboard.

    .\\start_signalforge.bat      (or double-click it)

Ctrl+C stops it. If SignalForge is already running, this only opens the
dashboard, so running it twice never starts a second scanner.

If it stops by itself, it is started again. When its Python files change, it is
restarted once they have been quiet for a few seconds. Everything is also
written to logs/signalforge.log, except routine successful requests.
"""
import importlib.util
import json
import logging
import logging.handlers
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NOT_CODE = ("venv", "tests", "reports", "research_data", "ml_state", "logs", "static")  # never restart for these
API_PORT = 8000  # TradeForge uses 8001 and 5173
API_URL = SITE_URL = f"http://127.0.0.1:{API_PORT}"
API_TITLE = "SignalForge (TradeForge)"  # the FastAPI title in main.py
NAME = "SignalForge"

START_TIMEOUT = 120    # seconds; the first start can be slow
STOP_TIMEOUT = 15
QUIET_SECONDS = 8      # how long changed files must rest before a restart
MAX_RETRY_WAIT = 60
WINDOWS = os.name == "nt"
ROUTINE = re.compile(r'"(GET|HEAD|OPTIONS) .*" (200|204|304)')

log = logging.getLogger("launcher")


def set_up_log():
    folder = ROOT / "logs"
    folder.mkdir(exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        folder / f"{NAME.lower()}.log", maxBytes=2_000_000, backupCount=2,
        encoding="utf-8", delay=True)
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False
    logging.raiseExceptions = False  # a locked log file must never stop the app
    sys.stdout.reconfigure(errors="replace")


def say(text):
    print(f"[{NAME}] {time.strftime('%H:%M:%S')} {text}", flush=True)
    log.info("[launcher] %s", text)


def port_open(port):
    for host in ("127.0.0.1", "::1"):
        try:
            with socket.create_connection((host, port), timeout=1):
                return True
        except OSError:
            pass
    return False


def fetch(url):
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with direct.open(url, timeout=5) as reply:
            return reply.read().decode("utf-8", "replace")
    except (OSError, ValueError):
        return ""


def backend_ready():
    try:
        return json.loads(fetch(f"{API_URL}/openapi.json"))["info"]["title"] == API_TITLE
    except (ValueError, KeyError, TypeError):
        return False


class Part:
    """One program this window looks after."""

    def __init__(self, name, port, ready, command, folder, env=None):
        self.name, self.port, self.ready = name, port, ready
        self.command, self.folder = command, folder
        self.env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8", **(env or {})}
        self.process = None
        self.started = self.retry_at = 0.0
        self.retry_wait = 5

    def start(self):
        # Its own process group, so a Ctrl+C meant for one part can't close the others.
        # That is also why uvicorn's --reload is not used: on Windows it sends Ctrl+C
        # to every program in the window each time a file changes.
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if WINDOWS else 0
        self.process = subprocess.Popen(
            self.command, cwd=self.folder, env=self.env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
            creationflags=flags, start_new_session=not WINDOWS)
        self.started = time.monotonic()
        threading.Thread(target=self._copy_output, args=(self.process,), daemon=True).start()

    def _copy_output(self, process):
        for line in process.stdout:
            line = line.rstrip()
            try:
                print(line, flush=True)
            except (OSError, ValueError):
                pass
            if line and not ROUTINE.search(line):
                log.info("[%s] %s", self.name, line)

    def stop(self):
        process = self.process
        if process is None or process.poll() is not None:
            return
        try:
            if WINDOWS:
                os.kill(process.pid, signal.CTRL_BREAK_EVENT)  # reaches only this part's group
            else:
                process.terminate()
            process.wait(timeout=STOP_TIMEOUT)
        except (subprocess.TimeoutExpired, OSError):
            if WINDOWS:
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
            else:
                process.kill()
            process.wait(timeout=STOP_TIMEOUT)

    def keep_alive(self):
        """Start it again if it stopped. Waits longer each time it stops soon after starting."""
        now = time.monotonic()
        if self.process.poll() is None:
            return
        if not self.retry_at:
            if now - self.started > 300:
                self.retry_wait = 5
            say(f"The {self.name} stopped (exit code {self.process.returncode}). "
                f"Starting it again in {self.retry_wait} seconds.")
            self.retry_at = now + self.retry_wait
            self.retry_wait = min(self.retry_wait * 2, MAX_RETRY_WAIT)
        elif now >= self.retry_at:
            if port_open(self.port):
                say(f"Port {self.port} is in use, so the {self.name} can't start yet.")
                self.retry_at = now + MAX_RETRY_WAIT
                return
            self.retry_at = 0.0
            self.start()


def source_files():
    """SignalForge's Python files and when each last changed, without tests and packages."""
    found = {}
    for folder, folders, files in os.walk(ROOT):
        folders[:] = [f for f in folders if not f.startswith((".", "__")) and f not in NOT_CODE]
        for name in files:
            if name.endswith(".py") and not name.startswith("test_") and name not in ("conftest.py", "start_signalforge.py"):
                path = os.path.join(folder, name)
                try:
                    found[path] = os.stat(path).st_mtime_ns
                except OSError:
                    pass
    return found


def broken_file(paths):
    """The first file that isn't valid Python yet, such as one that is half saved."""
    for path in paths:
        try:
            compile(Path(path).read_bytes(), path, "exec")
        except FileNotFoundError:
            pass
        except (SyntaxError, ValueError, OSError) as error:
            return f"{Path(path).name}: {error}"
    return ""


class CodeWatch:
    def __init__(self):
        self.running = self.last = source_files()  # what the backend runs, what we last saw
        self.changed_at = 0.0
        self.warned = False

    def should_restart(self):
        files = source_files()
        now = time.monotonic()
        if files != self.last:
            self.last, self.changed_at, self.warned = files, now, False
        if files == self.running or now - self.changed_at < QUIET_SECONDS:
            return False
        changed = [p for p in files if files[p] != self.running.get(p)]
        problem = broken_file(changed)
        if problem:
            if not self.warned:
                say(f"Not restarting: a changed file has an error. {problem}")
                self.warned = True
            return False
        names = sorted(Path(p).name for p in set(changed) | (self.running.keys() - files.keys()))
        self.running = files
        say(f"The code changed ({', '.join(names[:5])}). Restarting the backend.")
        return True


def already_running(part):
    """True if this part is up, False if its port is free. Exits if another program has it."""
    if not port_open(part.port):
        return False
    if part.ready():
        say(f"The {part.name} is already running on port {part.port}, so I'm using that one.")
        return True
    sys.exit(f"[{NAME}] Port {part.port} is taken by something that isn't answering as the "
             f"{NAME} {part.name}. Close it and try again.")


def main():
    set_up_log()
    backend = Part("backend", API_PORT, backend_ready,
                   [sys.executable, "-m", "uvicorn", "main:app", "--port", str(API_PORT),
                    "--timeout-graceful-shutdown", "5"], ROOT)
    parts = [backend]
    mine = [part for part in parts if not already_running(part)]
    if backend in mine and importlib.util.find_spec("uvicorn") is None:
        sys.exit(f"[{NAME}] This Python has no uvicorn. Run: "
                 f'"{sys.executable}" -m pip install -r requirements.txt')

    try:
        for part in mine:
            say(f"Starting the {part.name} on port {part.port} ...")
            part.start()
        watch = CodeWatch()
        deadline = time.monotonic() + START_TIMEOUT
        opened = late = False
        if not mine:
            webbrowser.open(SITE_URL)
            say(f"Everything is already running in another window. Opened {SITE_URL}")
            return 0
        while True:
            for part in mine:
                part.keep_alive()
            if not opened and all(part.ready() for part in parts):
                opened = True
                webbrowser.open(SITE_URL)
                say(f"Ready: {SITE_URL}   Press Ctrl+C to stop.")
            if not opened and not late and time.monotonic() > deadline:
                late = True
                say("Still not ready. The reason is in the messages above. I'll keep trying.")
            if backend in mine and watch.should_restart():
                backend.stop()
                backend.retry_at, backend.retry_wait = 0.0, 5
                backend.start()
            time.sleep(1)
    except KeyboardInterrupt:
        signal.signal(signal.SIGINT, signal.SIG_IGN)  # finish stopping, even on a second Ctrl+C
        say("Ctrl+C pressed. Stopping ...")
        return 0
    finally:
        for part in mine:
            part.stop()
        if mine:
            say("Stopped.")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        log.exception("[launcher] The launcher itself failed")
        raise

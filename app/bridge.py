#!/usr/bin/env python3
"""
Bridge between the SDV Mod Updater UI and sdv_mod_updater.py.

The engine file next to this one is the unmodified upstream script. This bridge
does three things and nothing else:

  1. serves the UI folder on 127.0.0.1 and opens it in the default browser,
  2. runs the engine as a subprocess, feeding its questions back to the UI and
     its answers back to the engine (stdin/stdout line protocol),
  3. exposes a small JSON API the UI polls: settings, log, state, actions.

Everything the engine writes to disk (config, state, log, backups) is unchanged,
so this app and the .bat version can share the same folder.

Run:  python bridge.py [--port 8765] [--no-open]
"""
from __future__ import annotations

import getpass
import io
import json
import mimetypes
import os
import queue
import re
import runpy
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))   # running as the installed SDVModUpdater.exe
HERE = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
BUNDLE = Path(getattr(sys, "_MEIPASS", HERE))   # read-only files packed into the .exe


def _find_engine() -> Path:
    """The engine is packed into the exe when frozen; from source it is one level up (repo root)."""
    for candidate in (BUNDLE / "sdv_mod_updater.py", HERE.parent / "sdv_mod_updater.py",
                      HERE / "sdv_mod_updater.py"):
        if candidate.is_file():
            return candidate
    return BUNDLE / "sdv_mod_updater.py"


ENGINE = _find_engine()
UI_DIR = BUNDLE / "ui"
_WHERE = f"bundle={BUNDLE} engine={ENGINE} ui={UI_DIR}"   # written to launch.log at start, for exactly this kind of hunt
APP_NAME = "SDV Mod Updater"


def _version() -> str:
    """The version is written once, in launcher.py: never keep a second copy here."""
    try:
        import launcher  # noqa: PLC0415 - only present in the app; the bridge can run alone
        return launcher.APP_VERSION
    except Exception:  # noqa: BLE001
        m = re.search(r'^APP_VERSION = "([^"]+)"', Path(__file__).with_name("launcher.py").read_text(
            encoding="utf-8"), re.M)
        return m.group(1) if m else "0.0.0"


APP_VERSION = _version()

# Settings, log and backups live in one place per machine:
#   SDV_DATA_DIR set -> that folder (the tests point the app at a throwaway one)
#   installed .exe   -> %LOCALAPPDATA%\SDV Mod Updater
#   script/bat       -> next to bridge.py
DATA_DIR = (Path(os.environ["SDV_DATA_DIR"]) if os.environ.get("SDV_DATA_DIR")
            else (Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "SDV Mod Updater") if FROZEN
            else HERE)
DATA_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_PATH = DATA_DIR / "updater_config.json"
STATE_PATH = DATA_DIR / "updater_state.json"
LOG_PATH = DATA_DIR / "updater_log.txt"
SETTINGS_PATH = DATA_DIR / "app_settings.json"

# Every launch gets its own random token, and the app's page is only served to a URL that carries
# it. Without it, any web page you have open (or any other program) could POST to the local API and
# start, stop or change an update. See Handler._allowed.
TOKEN = secrets.token_urlsafe(24)
TOKEN_HEADER = "X-SDV-Token"
TOKEN_QUERY = "t"

# A question the engine is waiting on (printed by the engine, answered by us).
QUESTION_PATTERNS = [
    (re.compile(r"Paste its full path: ?$"), "mods_dir",
     "Couldn't find your Stardew Valley Mods folder. Paste the full path to it."),
    (re.compile(r"Number: ?$"), "file_choice",
     "This mod has several main files. Which one do you use?"),
    (re.compile(r"Your choice \(u/s, remembered for next time\): ?$"), "vortex",
     "Some mods with updates were installed through Vortex. Update them here too, or skip them?"),
    (re.compile(r"Close the game, then press Enter\.\.\. ?$"), "game_running",
     "Stardew Valley / SMAPI is running. Close the game, then press Continue."),
    (re.compile(r"Press Enter to close\.\.\. ?$"), "done", "Finished. Press Continue to close."),
]
# Copied into the engine's own interpreter at start-up. getpass writes its prompt with
# sys.stderr.write(), which on Windows goes to the console: we send a copy down a pipe instead.

KEY_PROMPT = re.compile(r"Paste it here \(it won't show as you paste\) and press Enter: ?$")

LAUNCH_LOG = DATA_DIR / "launch.log"


def say(text: str) -> None:
    """Print (when there is a console) and keep a line in launch.log.

    The installed exe has no console, so a print goes nowhere; the log is how the launch can be
    read back - including the URL with this launch's token, which the tests use.
    """
    try:
        print(text, flush=True)
    except OSError:
        pass
    try:
        with LAUNCH_LOG.open("a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {text}\n")
    except OSError:
        pass


class _Sink(io.TextIOBase):
    """Everything the engine prints, turned into job lines as it is written.

    The engine draws progress with "\\r" and pads it with spaces, so a line is only complete when
    the engine starts a new one; each write is handed over whole and split here.
    """

    def __init__(self, app, job):
        self.app = app
        self.job = job
        self.buf = ""

    def write(self, text) -> int:
        if not isinstance(text, str):
            text = str(text)
        self.buf += text
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            self.app._line(self.job, line.rstrip("\r"), is_prompt=False)
        # A carriage return on its own means the engine is redrawing the same line: keep the tail.
        if "\r" in self.buf:
            self.buf = self.buf.rsplit("\r", 1)[1]
        return len(text)

    def flush(self) -> None:
        pass

    def isatty(self) -> bool:
        return False


class _Answers(io.TextIOBase):
    """The engine's questions, answered by the app instead of a console.

    getpass() is replaced, so a prompt becomes a job question and the answer comes back from the
    page. readline() is what the engine's own input() uses: it waits for the next answer and
    reports end-of-input if the run is stopped, which is what ends a waiting engine cleanly.
    """

    def __init__(self):
        self.queue: "queue.Queue[str | None]" = queue.Queue()
        self.job = None

    def getpass(self, prompt="Password: ", stream=None) -> str:
        self.job.lines.append(str(prompt).rstrip())
        self.job.status = "waiting"
        self.job.question = {"kind": "answer", "prompt": str(prompt).rstrip(), "secret": True}
        value = self.queue.get()
        self.job.status = "running"
        self.job.question = None
        if value is None:
            raise EOFError("stopped")
        self.job.lines.append("> " + "*" * 8)
        return value

    def readline(self, size=-1) -> str:
        value = self.queue.get()
        if value is None:
            return ""      # end of input: input() raises EOFError, the engine stops waiting
        self.job.lines.append("> " + value)
        return value + "\n"

    def writable(self) -> bool:
        return False


class Job:
    """One engine run."""

    def __init__(self, args: list[str], mode: str):
        self.id = f"{int(time.time() * 1000)}"
        self.mode = mode            # "check" | "update" | "install"
        self.args = args
        self.started = datetime.now().isoformat(timespec="seconds")
        self.status = "running"     # running | waiting | done | failed
        self.question = None        # {"kind":..., "prompt":..., "lines":[...], "options":[...]}
        self.question_lines: list[str] = []
        self.exit_code = None
        self.lines: deque = deque(maxlen=4000)
        self.done_summary = None    # parsed "Updated N, failed M"
        self.updates = 0            # parsed "N mod(s) have updates"
        self.new_mods = 0
        self.proc: subprocess.Popen | None = None
        self.lock = threading.Lock()
        self.backup_root = None
        self.tap = None          # read end of the pipe the engine's stderr copy arrives on
        self.tap_buf = ""
        self.answers = None      # the queue the engine's questions read their answers from


# --------------------------------------------------------------------------
# A cache for the engine's Nexus answers
# --------------------------------------------------------------------------

# A check asks Nexus twice per mod (its page, then its files), and both answers stay good for a
# while. The app keeps them for this run and the next, so a second check costs a fraction of the
# first, and going from Check to Update asks Nexus nothing it already knows.
NEXUS_CACHE_PATH = DATA_DIR / "nexus_cache.json"
NEXUS_CACHE_TTL = 30 * 60                      # seconds a cached answer is used
_NEXUS_CACHE: dict[str, tuple[float, object]] = {}


def _cache_load() -> None:
    try:
        raw = json.loads(NEXUS_CACHE_PATH.read_text(encoding="utf-8"))
        now = time.time()
        for path, (at, value) in raw.items():
            if now - at < NEXUS_CACHE_TTL:
                _NEXUS_CACHE[path] = (at, value)
    except (OSError, ValueError, TypeError):
        pass


def _cache_save() -> None:
    try:
        NEXUS_CACHE_PATH.write_text(json.dumps(_NEXUS_CACHE), encoding="utf-8")
    except OSError:
        pass


CACHE_HOOK = r"""
# Installed into the engine's interpreter before it runs: answers it has already had from Nexus
# come from the app's cache instead of the network.
import os, sys, json, time
_p = os.environ.get('SDV_NEXUS_CACHE', '')
_ttl = float(os.environ.get('SDV_NEXUS_CACHE_TTL', '1800'))
if _p:
    def _install():
        import urllib.request
        try:
            _data = json.load(open(_p, encoding='utf-8'))
        except (OSError, ValueError):
            _data = {}
        _now = time.time()
        _real = urllib.request.urlopen
        _hits = {'n': 0}

        def _urlopen(req, *a, **kw):
            url = getattr(req, 'full_url', req)
            if 'api.nexusmods.com' not in str(url):
                return _real(req, *a, **kw)
            key = str(url).split('api.nexusmods.com', 1)[1]
            hit = _data.get(key)
            if hit and _now - hit[0] < _ttl:
                _hits['n'] += 1
                return _Fake(json.dumps(hit[1]).encode())
            resp = _real(req, *a, **kw)
            try:
                body = resp.read()
                _data[key] = [time.time(), json.loads(body.decode('utf-8'))]
                json.dump(_data, open(_p, 'w', encoding='utf-8'))
                return _Fake(body)
            except Exception:
                return resp

        class _Fake:
            def __init__(self, body): self._body = body
            def read(self, *a): return self._body
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def close(self): pass

        urllib.request.urlopen = _urlopen
    try:
        _install()
    except Exception:
        pass
"""


class App:
    def __init__(self):
        self.job: Job | None = None
        self.lock = threading.Lock()

    # ---------------- settings ----------------
    def settings(self) -> dict:
        try:
            data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        data.setdefault("free_mode", "downloads")   # "downloads" | "nxm"
        data.setdefault("open_folder_after", False)
        return data

    def save_settings(self, patch: dict) -> dict:
        data = self.settings()
        for k in ("free_mode", "open_folder_after", "last_mods_dir"):
            if k in patch:
                data[k] = patch[k]
        SETTINGS_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return data

    # ---------------- engine config ----------------
    def config(self) -> dict:
        try:
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def write_config(self, data: dict) -> None:
        tmp = CONFIG_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(CONFIG_PATH)

    def has_key(self) -> bool:
        return bool(os.environ.get("NEXUS_API_KEY") or self.config().get("api_key"))

    def mods_dir(self) -> str | None:
        cfg = self.config()
        if cfg.get("mods_dir"):
            return cfg["mods_dir"]
        return self.settings().get("last_mods_dir")

    # ---------------- running the engine ----------------
    def busy(self) -> bool:
        return bool(self.job and self.job.status in ("running", "waiting"))

    def start(self, mode: str, only: list[str] | None = None,
              force: bool = False, install_components: bool = False) -> Job:
        if self.busy():
            raise RuntimeError("A run is already in progress.")
        # The engine reads its key once at start: never launch it without one.
        if not self.has_key():
            raise RuntimeError("Add your Nexus Mods API key in Setup first.")
        # The engine is a plain Python script, and it runs INSIDE the app: in its own thread, on
        # the interpreter already in this process. Nothing is spawned, so no second window can
        # appear and there is no console to hide. (A frozen app re-launching itself as "python"
        # opened a second, blank app window and got no usable stdout: that is what hid the
        # Update button, because the engine's "N mod(s) have updates" never arrived.)
        _cache_load()
        args = [str(ENGINE), "--no-pause"]
        if mode == "check":
            args.append("--check")
        elif mode == "update":
            args.append("--yes")
        elif mode == "install":
            args += ["--yes", "--force"]
        if force and mode != "install":
            args.append("--force")
        if install_components:
            args.append("--install-new-components")
        md = self.mods_dir()
        if md:
            args += ["--mods-dir", md]
        for item in only or []:
            args += ["--only", item]
        job = Job(args, mode)
        self.job = job
        threading.Thread(target=self._run, args=(job,), daemon=True).start()
        return job

    def _run(self, job: Job) -> None:
        """Run the engine in this process, in this thread, and turn what it prints into job lines.

        Nothing is spawned: no second window, no console, no Python needed on the machine. The
        engine's prints are caught by swapping sys.stdout/sys.stderr for a sink for the duration
        of the run, and its questions (getpass, and the numbered choices) are caught by the tap
        installed below, which reads answers from the app instead of a console.
        """
        _cache_load()   # answers from the last check, so this run does not ask Nexus again
        sink = _Sink(self, job)
        answers = _Answers()
        old_out, old_err, old_in, old_argv = sys.stdout, sys.stderr, sys.stdin, sys.argv
        old_dunder_out = sys.__stdout__
        old_getpass = getpass.getpass
        job.answers = answers
        code = 1
        try:
            # Both stdout and __stdout__: the engine builds its own tee around sys.__stdout__ when it
            # starts (so it can also write its log file), and anything left on the real one would go
            # straight past this sink and be lost.
            sys.stdout = sys.stderr = sink
            sys.__stdout__ = sink
            sys.stdin = answers
            sys.argv = list(job.args)
            getpass.getpass = answers.getpass
            # The cache hook comes first (it only patches urllib), then the engine itself.
            exec(compile(CACHE_HOOK, "<cache>", "exec"), {"__name__": "__cache__"})
            runpy.run_path(str(ENGINE), run_name="__main__")
            code = 0
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        except BaseException as e:  # noqa: BLE001 - a broken engine must not take the app down
            job.lines.append(f"! The updater stopped: {type(e).__name__}: {e}")
            code = 1
        finally:
            sys.stdout, sys.stderr, sys.stdin, sys.argv = old_out, old_err, old_in, old_argv
            sys.__stdout__ = old_dunder_out
            getpass.getpass = old_getpass
            sink.flush()
        job.exit_code = code
        if job.status == "waiting":
            job.status = "failed"
            job.lines.append("! The updater stopped without finishing.")
        else:
            job.status = "done" if code in (0, 2) else "failed"
        # Find the backup folder of this run, for the "Open backups" button.
        try:
            backups = Path(self.mods_dir() or "").parent / "ModBackups"
            if backups.is_dir():
                job.backup_root = str(max(backups.iterdir(), key=lambda p: p.stat().st_mtime))
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _is_prompt(text: str) -> bool:
        return bool(KEY_PROMPT.search(text)) or any(p.search(text) for p, _, _ in QUESTION_PATTERNS)

    @staticmethod
    def _prompt_text(screen: str) -> str | None:
        """The question line at the end of the console, if the engine is waiting for an answer."""
        tail = screen.replace("\r", "\n").split("\n")[-12:]
        for line in reversed(tail):
            line = line.strip()
            if not line:
                continue
            if KEY_PROMPT.search(line) or any(p.search(line) for p, _, _ in QUESTION_PATTERNS):
                return line
            if line.startswith(("Stardew Valley Mod Updater", ">", "  ", "-")):
                continue
        return None

    def _line(self, job: Job, text: str, is_prompt: bool) -> None:
        text = text.replace("\x1b[K", "").rstrip()
        if is_prompt:
            self._prompt(job, text)
            return
        if not text.strip():
            return
        job.lines.append(text)
        m = re.search(r"^Done\. Updated (\d+), failed (\d+)\.", text)
        if m:
            job.done_summary = {"updated": int(m.group(1)), "failed": int(m.group(2))}
        m = re.search(r"^Old versions backed up in: (.+)$", text)
        if m:
            job.backup_root = m.group(1)
        m = re.search(r"^(\d+) mod\(s\) have updates:", text)
        if m:
            job.updates = int(m.group(1))
        m = re.search(r"^Found (\d+) mods", text)
        if m:
            job.new_mods = int(m.group(1))

    def _prompt(self, job: Job, text: str) -> None:
        if KEY_PROMPT.search(text):
            job.status = "waiting"
            job.question = {
                "kind": "api_key",
                "prompt": "Paste your personal Nexus Mods API key. Get it from the bottom of "
                          "nexusmods.com/settings/api-keys — it is stored in updater_config.json next to the updater.",
                "secret": True,
                "options": [],
            }
            return
        for pattern, kind, prompt in QUESTION_PATTERNS:
            if pattern.search(text):
                job.status = "waiting"
                job.question_lines = []
                options: list[str] = []
                if kind == "file_choice":
                    # The engine prints the options before the "Number:" prompt.
                    options = [ln.strip() for ln in job.question_lines if re.match(r"^\s*\d+\. ", ln)]
                job.question = {"kind": kind, "prompt": prompt, "options": options,
                                "raw": job.question_lines[-8:], "secret": False}
                return
        job.question_lines.append(text)
        if job.status == "waiting":
            job.question = {**(job.question or {}), "raw": job.question_lines[-8:]}

    def answer(self, value: str) -> None:
        job = self.job
        if not job or job.status != "waiting" or not job.answers:
            raise RuntimeError("The updater isn't waiting for an answer.")
        with job.lock:
            # A typed key never belongs in the log or on screen; the sink logs the answer's echo.
            job.question = None
            job.question_lines = []
            job.status = "running"
            job.answers.queue.put(value)

    def cancel(self) -> None:
        job = self.job
        if job and job.status in ("running", "waiting"):
            job.lines.append("! Stopped by you.")
            job.status = "done"
            # The engine runs in this app, so it is stopped by telling it there is no more input:
            # a question it is waiting on ends, and it unwinds instead of being killed mid-copy.
            if job.answers:
                job.answers.queue.put(None)

    # ---------------- log + status ----------------
    def tail_log(self, n: int = 400) -> list[str]:
        try:
            with LOG_PATH.open("r", encoding="utf-8", errors="replace") as f:
                return [ln.rstrip() for ln in deque(f, maxlen=n)]
        except OSError:
            return []

    def snapshot(self) -> dict:
        job = self.job
        return {
            "app_version": APP_VERSION,
            "engine_version": self._engine_version(),
            "ui_ok": (UI_DIR / "index.html").is_file(),
            "python": sys.version.split()[0],
            "settings": self.settings(),
            "config": {k: v for k, v in self.config().items() if k != "api_key"},
            "has_key": self.has_key(),
            "mods_dir": self.mods_dir(),
            "job": None if not job else {
                "id": job.id, "mode": job.mode, "status": job.status,
                "started": job.started, "exit_code": job.exit_code,
                "question": job.question, "summary": job.done_summary,
                "updates": job.updates,
                "backup_root": job.backup_root, "lines": list(job.lines)[-1200:],
            },
            "last_log": self.tail_log(60) if not job else [],
        }

    @staticmethod
    def _engine_version() -> str:
        try:
            m = re.search(r'^APP_VERSION = "([^"]+)"', ENGINE.read_text(encoding="utf-8"), re.M)
            return m.group(1) if m else "?"
        except OSError:
            return "?"

    # ---------------- installs ----------------
    def install_nxm(self) -> str:
        """Make the app's engine the nxm:// handler (needs --nxm to point at this bridge)."""
        if sys.platform != "win32":
            raise RuntimeError("Mod Manager Download links only work on Windows.")
        cmd = (f'"{sys.executable}" --nxm "%1"' if FROZEN
               else f'"{sys.executable}" "{Path(__file__).resolve()}" --nxm "%1"')
        import winreg  # type: ignore
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\nxm\shell\open\command") as k:
                previous = winreg.QueryValueEx(k, "")[0]
        except OSError:
            previous = None
        cfg = self.config()
        if previous and previous != cmd and "sdv_mod_updater" not in previous.lower() and "bridge.py" not in previous.lower():
            cfg["nxm_previous"] = previous
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\nxm") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "URL:NXM Protocol")
            winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\nxm\shell\open\command") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, cmd)
        cfg["nxm_registered"] = True
        self.write_config(cfg)
        return previous or ""

    def uninstall_nxm(self) -> str:
        import winreg  # type: ignore
        cfg = self.config()
        previous = cfg.pop("nxm_previous", None)
        try:
            if previous:
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\nxm\shell\open\command") as k:
                    winreg.SetValueEx(k, "", 0, winreg.REG_SZ, previous)
            else:
                for sub in (r"\shell\open\command", r"\shell\open", r"\shell", ""):
                    try:
                        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\nxm" + sub)
                    except OSError:
                        pass
        finally:
            cfg["nxm_registered"] = False
            self.write_config(cfg)
        return previous or ""


APP = App()


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = f"SDVModUpdaterUI/{APP_VERSION}"

    def log_message(self, *a):  # keep the console quiet
        pass

    def _allowed(self) -> str:
        """The path to handle, or /__refused__ if this request did not come from the app.

        - A request that carries another site's Origin is refused: nothing on the internet may
          drive this app.
        - The app's own page is served only at the URL that carries this launch's token, and only
          that URL can call the API. A page cannot read another page's URL, so a site you visit
          cannot discover the token.
        - /api/health needs no token: the tests use it to see the app is up, and it says nothing
          about your machine beyond a version number.
        """
        origin = self.headers.get("Origin")
        if origin and not origin.startswith(("http://127.0.0.1", "http://localhost")):
            return "/__refused__"
        path = urllib.parse.urlsplit(self.path).path
        if path == "/api/health":
            return path
        if self.headers.get(TOKEN_HEADER) == TOKEN:
            return path
        given = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get(TOKEN_QUERY, [""])[0]
        if given and secrets.compare_digest(given, TOKEN):
            return path
        return "/__refused__"

    def _json(self, data, code=200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        return json.loads(self.rfile.read(n).decode("utf-8"))

    def do_GET(self):
        path = self._allowed()
        if path == "/__refused__":
            # No page, no API, nothing: this request did not come from the app.
            return self._json({"error": "forbidden - open the app from its own window"}, 403)
        if path == "/api/state":
            return self._json(APP.snapshot())
        if path == "/api/health":
            return self._json({"ok": True})
        if path.startswith("/api/"):
            return self._json({"error": "not found"}, 404)
        return self._static(path)

    def do_POST(self):
        path = self._allowed()
        if path == "/__refused__":
            return self._json({"error": "forbidden - open the app from its own window"}, 403)
        try:
            body = self._body()
            if path == "/api/run":
                mode = body.get("mode", "check")
                only = body.get("only") or []
                job = APP.start(mode, only=only, force=bool(body.get("force")),
                                install_components=bool(body.get("install_components")))
                return self._json({"ok": True, "job": job.id})
            if path == "/api/answer":
                APP.answer(str(body.get("value", "")))
                return self._json({"ok": True})
            if path == "/api/cancel":
                APP.cancel()
                return self._json({"ok": True})
            if path == "/api/settings":
                return self._json({"ok": True, "settings": APP.save_settings(body)})
            if path == "/api/mods-dir":
                cfg = APP.config()
                cfg["mods_dir"] = str(body.get("path", "")).strip()
                APP.write_config(cfg)
                APP.save_settings({"last_mods_dir": cfg["mods_dir"]})
                return self._json({"ok": True, "mods_dir": cfg["mods_dir"]})
            if path == "/api/api-key":
                cfg = APP.config()
                key = str(body.get("key", "")).strip()
                if key:
                    cfg["api_key"] = key
                else:
                    cfg.pop("api_key", None)
                APP.write_config(cfg)
                return self._json({"ok": True, "has_key": APP.has_key()})
            if path == "/api/vortex":
                cfg = APP.config()
                cfg["vortex_mode"] = body.get("mode") if body.get("mode") in ("update", "skip") else None
                if not cfg["vortex_mode"]:
                    cfg.pop("vortex_mode", None)
                APP.write_config(cfg)
                return self._json({"ok": True})
            if path == "/api/nxm":
                if body.get("on"):
                    prev = APP.install_nxm()
                    return self._json({"ok": True, "previous": prev})
                prev = APP.uninstall_nxm()
                return self._json({"ok": True, "previous": prev})
            if path == "/api/open":
                what = body.get("what")
                target = {
                    "folder": APP.mods_dir(),
                    "backups": APP.job.backup_root if APP.job else None,
                    "logs": str(DATA_DIR),
                    "nexus-keys": "https://next.nexusmods.com/settings/api-keys",
                }.get(what)
                if target:
                    if what == "nexus-keys":
                        webbrowser.open(target)
                    else:
                        os.startfile(target)  # noqa: S606 (Windows)
                return self._json({"ok": True})
            return self._json({"error": "not found"}, 404)
        except Exception as e:  # noqa: BLE001
            return self._json({"error": str(e)}, 400)

    def _static(self, path: str):
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        target = (UI_DIR / rel).resolve()
        if UI_DIR.resolve() not in target.parents and target != UI_DIR.resolve():
            return self._json({"error": "forbidden"}, 403)
        if not target.is_file():
            return self._json({"error": "not found"}, 404)
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") or "javascript" in ctype else ""))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


def ensure_api_key() -> None:
    """The installed app has never asked for a Nexus key: copy one from the old script folder."""
    if CONFIG_PATH.exists() or os.environ.get("NEXUS_API_KEY"):
        return
    if os.environ.get("SDV_DATA_DIR"):
        return  # pointed at a throwaway folder (the tests): never pull the real key in
    for candidate in (Path.home() / ".abacusai-bot" / "session-home" / "sdv-app" / "python",
                      Path.home() / "AppData" / "Roaming" / "SDV Mod Updater"):
        cfg = candidate / "updater_config.json"
        try:
            data = json.loads(cfg.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if data.get("api_key"):
            data.pop("mods_dir", None)
            CONFIG_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
            print(f"Imported your saved Nexus API key from {cfg}")
            return


def free_port(preferred: int) -> int:
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    return 0


def _open_window(url: str, port: int) -> None:
    """Show the app in its own window. Falls back to the default browser if no WebView is available."""
    try:
        import webview  # pywebview: WebView2 on Windows
    except ImportError:
        print("pywebview is not installed - opening in your browser instead.")
        webbrowser.open(url)
        return
    try:
        window = webview.create_window(APP_NAME, url, width=1120, height=820,
                                       min_size=(760, 560), text_select=True)
        # pywebview has no on_closed event on the window; closing it ends webview.start().
        webview.start()          # blocks until the window is closed
    except Exception as e:  # noqa: BLE001
        print(f"Could not open the app window ({e}) - opening in your browser instead.")
        webbrowser.open(url)
        return
    finally:
        # Closing the window ends the app: stop the local server too.
        pass
    os._exit(0)


def already_running() -> bool:
    """Is another copy of the app running? A second copy would run a second updater at once.

    The first copy holds a lock on a file in DATA_DIR for as long as it lives. Windows drops the
    lock the moment the process ends, however it ends, so a stale lock cannot keep the app shut.
    """
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        handle = open(DATA_DIR / "app.lock", "a+")   # noqa: SIM115 - held for the life of the process
    except OSError:
        return False
    try:
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return True
    globals()["_LOCK_HANDLE"] = handle      # keep it open: closing it would release the lock
    return False


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)

    if "--nxm" in argv:
        # Windows opened an nxm:// link. Hand it to the engine directly, as before.
        url = argv[argv.index("--nxm") + 1] if argv.index("--nxm") + 1 < len(argv) else ""
        subprocess.run([sys.executable, str(ENGINE), "--nxm", url, "--no-pause"], cwd=str(DATA_DIR))
        return 0
    if already_running():
        # Say it where the launch can be read back, then leave the first copy alone.
        say(f"SDV Mod Updater {APP_VERSION} is already running - using that window.")
        return 0
    ensure_api_key()
    _cache_load()
    port = 8765
    if "--port" in argv:
        port = int(argv[argv.index("--port") + 1])
    port = free_port(port)
    # The window opens at a URL carrying this launch's token; that page, and only that page, may
    # use the local API.
    url = f"http://127.0.0.1:{port}/?{TOKEN_QUERY}={TOKEN}"
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    # The token goes into the log the app already writes: that is how a test (or you) can reach
    # this launch's API. It is per launch and useless once the app stops.
    say(_WHERE)
    say(f"SDV Mod Updater UI {APP_VERSION} - http://127.0.0.1:{port}/?{TOKEN_QUERY}={TOKEN}")
    say("The app opens in its own window. Close the window to stop it.")
    if "--browser" in argv:
        # Only when asked for by name (the tests use it). A normal launch never goes to the browser.
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    else:
        # Its own window, always: a native WebView2 window showing the same page. This runs on the
        # main thread because the window system wants it there; the server has its own thread and
        # stays up until the window is closed.
        threading.Thread(target=server.serve_forever, daemon=True).start()
        _open_window(url, port)
        return 0
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        APP.cancel()
    return 0


if __name__ == "__main__":
    sys.exit(main())

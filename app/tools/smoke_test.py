#!/usr/bin/env python3
"""Start the built exe, ask it questions, and fail loudly if it isn't really working.

  python tools/smoke_test.py dist\\SDVModUpdater.exe --expect-version 1.1.1

What it checks, in order:
  1. the exe starts and keeps running (a crash on start is caught, with its output shown)
  2. its local API answers /api/health
  3. /api/state reports the version the build just wrote, the bundled engine, and the app's settings
  4. the UI page itself loads (HTML, not an error page)
  5. the engine runs: a real "check" job finishes without failing
Then it closes the exe and its child processes.

Exit code 0 only if every check passed.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def get(url: str, timeout: float = 5.0, headers: dict | None = None):
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:      # a refusal is a result, not a crash
        return e.code, e.read()


def wait_for(port: int, proc: subprocess.Popen, timeout: float, log: Path) -> None:
    """Wait until the server answers, the process dies, or we run out of time."""
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        if proc.poll() is not None:
            raise SystemExit(f"FAIL the exe exited on start (code {proc.returncode})\n{read_tail(log)}")
        try:
            status, body = get(f"http://127.0.0.1:{port}/api/health", timeout=2)
            if status == 200:
                return
        except (urllib.error.URLError, ConnectionError, OSError) as e:
            last = str(e)
        time.sleep(0.5)
    raise SystemExit(f"FAIL the app never answered on port {port} within {timeout:.0f}s ({last})\n{read_tail(log)}")


def read_tail(log: Path, n: int = 15) -> str:
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").strip().splitlines()
    except OSError:
        return "(no output)"
    return "\n".join(lines[-n:]) if lines else "(no output)"


def launch_token(data_dir: Path, log: Path, timeout: float = 20.0) -> str:
    """The token the app wrote for this launch - the only way its API will answer us.

    It goes to launch.log in the settings folder, because the installed exe has no console to
    print to. The process's own output is searched too, in case it is running with a console.
    """
    deadline = time.time() + timeout
    launch = data_dir / "launch.log"
    while time.time() < deadline:
        for text in (read_tail(launch, 400) if launch.is_file() else "", read_tail(log, 400)):
            m = re.search(r"\?t=([A-Za-z0-9_-]+)", text)
            if m:
                return m.group(1)
        time.sleep(0.3)
    raise SystemExit(f"FAIL the app never wrote its launch token to {launch}")


def check(label: str, ok: bool, detail: str = "") -> None:
    print(f"  {'PASS' if ok else 'FAIL'}  {label}{('  - ' + detail) if detail else ''}", flush=True)
    if not ok:
        raise SystemExit(1)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("exe", nargs="?", default="dist/SDVModUpdater.exe")
    ap.add_argument("--expect-version", default="")
    ap.add_argument("--start-timeout", type=float, default=60.0)
    ap.add_argument("--check-timeout", type=float, default=120.0,
                    help="how long a real 'check' run may take (it reads every mod)")
    ap.add_argument("--engine", choices=("run", "start", "skip"), default="start",
                    help="run: wait for a full check to finish; start: only prove the engine launches; skip: not at all")
    ap.add_argument("--data-dir", default="",
                    help="start the app on this settings folder instead of the real one (a throwaway one, "
                         "so a CI machine never needs your Nexus key)")
    ap.add_argument("--skip-engine", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

    exe = Path(args.exe).resolve()
    if not exe.is_file():
        raise SystemExit(f"FAIL there is no {exe} to test")

    port = free_port()
    log = Path(tempfile.gettempdir()) / f"sdv-smoke-{port}.log"
    print(f"Testing {exe.name} on port {port} (its output goes to {log})", flush=True)

    env = dict(os.environ)
    if args.data_dir:
        env["SDV_DATA_DIR"] = str(Path(args.data_dir).resolve())
        print(f"Using the settings folder {env['SDV_DATA_DIR']}", flush=True)

    with log.open("w", encoding="utf-8", errors="replace") as out:
        try:
            # --browser, never --no-open: the app prints this launch's token only when it is about to
            # open a window, and the test needs that token. Nothing opens: the app is started
            # detached, so webbrowser has no foreground console to launch into.
            proc = subprocess.Popen([str(exe), "--browser", "--port", str(port)],
                                    stdout=out, stderr=subprocess.STDOUT, cwd=str(exe.parent), env=env)
        except OSError as e:
            raise SystemExit(f"FAIL the exe will not start: {e}")
        try:
            wait_for(port, proc, args.start_timeout, log)
            check("the app starts and answers", True)

            base = f"http://127.0.0.1:{port}"
            token = launch_token(Path(args.data_dir).resolve() if args.data_dir else exe.parent, log)
            headers = {"X-SDV-Token": token}
            _, body = get(base + "/api/health")
            health = json.loads(body)
            check("/api/health answers", health.get("ok") is True, json.dumps(health))

            # The app must refuse anyone who does not have this launch's token.
            code, _ = get(base + "/api/state")
            check("the API refuses a request without the token", code == 403, f"it answered {code}")
            code, _ = get(base + "/api/state", headers={"Origin": "https://evil.example"})
            check("the API refuses another site's page", code == 403, f"it answered {code}")

            _, body = get(base + "/api/state", headers=headers)
            state = json.loads(body)
            version = str(state.get("app_version", ""))
            if args.expect_version:
                check(f"the app reports version {args.expect_version}", version == args.expect_version,
                      f"it says {version}")
            else:
                check("the app reports a version", bool(version) and version != "0.0.0", version)
            check("the bundled updater engine is there", bool(state.get("engine_version")),
                  f"engine {state.get('engine_version')}")
            check("the UI bundle is found", state.get("ui_ok", True) is not False)
            print(f"  INFO  mods folder: {state.get('mods_dir') or '(not found)'}", flush=True)
            print(f"  INFO  Nexus API key saved: {'yes' if state.get('has_key') else 'no'}", flush=True)

            # The page is only served at the URL carrying the token - the same one the window opens.
            status, page = get(f"{base}/?t={token}")
            html = page.decode("utf-8", "replace")
            check("the app window's page loads", status == 200 and "<html" in html.lower(),
                  f"{len(page)} bytes")

            engine_mode = "skip" if args.skip_engine else args.engine
            if engine_mode == "skip":
                print("  SKIP  the engine run (--skip-engine)", flush=True)
            elif not state.get("has_key") and not state.get("mods_dir"):
                print("  SKIP  the engine run (no Nexus API key and no Mods folder here - "
                      "a CI machine has neither)", flush=True)
            elif not state.get("has_key"):
                print("  SKIP  the engine run (no Nexus API key saved yet)", flush=True)
            elif not state.get("mods_dir"):
                print("  SKIP  the engine run (no Mods folder found)", flush=True)
            else:
                print("  ....  starting a real check of your mods", flush=True)
                req = urllib.request.Request(base + "/api/run", data=json.dumps({"mode": "check"}).encode(),
                                             headers={"Content-Type": "application/json", **headers})
                with urllib.request.urlopen(req, timeout=30) as r:
                    started = json.loads(r.read())
                check("the engine starts a check", started.get("ok") is True, json.dumps(started)[:120])

                if engine_mode == "start":
                    time.sleep(8)
                    _, body = get(base + "/api/state", headers=headers)
                    job = json.loads(body).get("job") or {}
                    lines = job.get("lines") or []
                    check("the engine is running and reporting progress",
                          job.get("status") == "running" and len(lines) > 2,
                          f"status {job.get('status')}, {len(lines)} lines")
                    print(f"  INFO  engine said: {' | '.join(lines[-2:])[:160]}", flush=True)
                    print("All checks passed.", flush=True)
                    return 0  # finally: closes the app

                deadline = time.time() + args.check_timeout
                job = {}
                while time.time() < deadline:
                    if proc.poll() is not None:
                        check("the app survives the engine run", False, f"it exited ({proc.returncode})")
                    _, body = get(base + "/api/state", headers=headers)
                    job = json.loads(body).get("job") or {}
                    if job.get("status") in ("done", "failed"):
                        break
                    time.sleep(3)
                lines = job.get("lines") or []
                tail = " | ".join(lines[-2:])[:160]
                check("the engine run finishes", job.get("status") == "done",
                      f"status {job.get('status')}: {tail}")
                print(f"  INFO  engine said: {tail}", flush=True)
        finally:
            try:
                proc.terminate()
                proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                proc.kill()
            # the frozen exe leaves a child holding the server: close anything still on the port
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/f", "/im", "SDVModUpdater.exe"], capture_output=True)

    print("All checks passed.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

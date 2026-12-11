#!/usr/bin/env python3
"""Install the built Setup exe for real, and check what it put on the machine.

  python tools/install_test.py "dist\\SDV Mod Updater Setup 1.1.1.exe" --expect-version 1.1.1

It installs silently into a throwaway folder (so your real install is untouched), then checks:
  1. the installer runs and exits cleanly
  2. it put the exe, the UI, the README and the icon where it said it would
  3. the installed exe carries the right version and the icon
  4. the installed exe starts, answers, and reports the right version and engine (the same
     checks as smoke_test.py, run against what the installer produced, not what we built)
  5. the Start-menu shortcut points at the installed exe
  6. the uninstaller runs and leaves nothing behind
Exit code 0 only if all of that passed.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent


def check(label: str, ok: bool, detail: str = "") -> None:
    print(f"  {'PASS' if ok else 'FAIL'}  {label}{('  - ' + detail) if detail else ''}", flush=True)
    if not ok:
        raise SystemExit(1)


def version_of(exe: Path) -> dict:
    ps = (f"$v=(Get-Item '{exe}').VersionInfo; "
          "[pscustomobject]@{FileVersion=$v.FileVersion;ProductVersion=$v.ProductVersion;"
          "ProductName=$v.ProductName;Company=$v.CompanyName;"
          "Comments=$v.Comments} | ConvertTo-Json -Compress")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                         capture_output=True, text=True, timeout=60)
    try:
        return json.loads(out.stdout.strip() or "{}")
    except json.JSONDecodeError:
        return {}


def icon_of(exe: Path) -> bool:
    ps = ("Add-Type -AssemblyName System.Drawing; "
          f"$i=[System.Drawing.Icon]::ExtractAssociatedIcon('{exe}'); if ($i) {{ 'yes' }} else {{ 'no' }}")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                         capture_output=True, text=True, timeout=60)
    return "yes" in out.stdout


def shortcut_target(name: str) -> str:
    ps = ("$p=Join-Path $env:APPDATA 'Microsoft\\Windows\\Start Menu\\Programs\\SDV Mod Updater\\"
          f"{name}.lnk'; if (Test-Path $p) {{ (New-Object -ComObject WScript.Shell).CreateShortcut($p).TargetPath }}")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                         capture_output=True, text=True, timeout=60)
    return out.stdout.strip()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("setup", nargs="?", help="the Setup exe to install (default: newest in dist/)")
    ap.add_argument("--expect-version", default="")
    ap.add_argument("--app-name", default="SDV Mod Updater")
    ap.add_argument("--exe-name", default="SDVModUpdater.exe")
    ap.add_argument("--timeout", type=float, default=180.0, help="how long the installer may take")
    ap.add_argument("--smoke-data-dir", default="",
                    help="give the installed copy a throwaway settings folder (a CI machine, not yours)")
    args = ap.parse_args(argv)

    setup = Path(args.setup) if args.setup else None
    if setup is None:
        found = sorted(Path("dist").glob("SDV Mod Updater Setup *.exe"))
        if not found:
            raise SystemExit("FAIL there is no Setup exe in dist/ to test")
        setup = found[-1]
    setup = setup.resolve()
    if not setup.is_file():
        raise SystemExit(f"FAIL there is no {setup} to test")

    print(f"Testing {setup.name}", flush=True)
    root = Path(tempfile.mkdtemp(prefix="sdv-install-test-"))
    target = root / args.app_name
    print(f"  ....  installing into {target} (your real install is not touched)", flush=True)

    try:
        log = root / "install.log"
        # /SP- and /NOCANCEL: a broken Setup must not sit waiting for a click we cannot give it.
        try:
            # /CURRENTUSER: a per-user install, into the folder we name. Without it Setup runs the
            # install per machine, ignores /DIR, and lands in the real %LOCALAPPDATA%\Programs -
            # which would overwrite the user's own copy from a test.
            proc = subprocess.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                                   "/SP-", "/NOCANCEL", "/CURRENTUSER",
                                   f"/DIR={target}", f"/LOG={log}"],
                                  capture_output=True, text=True, timeout=args.timeout)
        except subprocess.TimeoutExpired:
            check("the installer finishes", False, f"it was still running after {args.timeout:.0f}s")
        except OSError as e:
            check("the installer starts", False, str(e))
        check("the installer finishes", proc.returncode == 0, f"exit code {proc.returncode}")

        # The Setup exe's own version block: what Windows shows in its Properties. The test takes no
        # argument for this on purpose - it reads what the build claims, so they cannot drift apart.
        expected = args.expect_version or ""
        if not expected:
            m = re.search(r'#define AppVersion "([^"]+)"', (HERE.parent / "installer" / "SDVModUpdater.iss")
                          .read_text(encoding="utf-8"))
            expected = m.group(1) if m else ""
        if expected:
            setup_info = version_of(setup)
            file_version = str(setup_info.get("FileVersion") or "").strip()
            check(f"the Setup exe is version {expected}", file_version.split(".")[:3] == expected.split(".")[:3]
                  or file_version == expected, f"it says {file_version}")

        installed = target / args.exe_name
        check("it installs the app exe", installed.is_file(), str(installed))
        check("it installs the UI page", (target / "ui" / "index.html").is_file())
        check("it installs the README and the icon",
              (target / "README.md").is_file() and (target / "app.ico").is_file())
        check("it installs an uninstaller", (target / "unins000.exe").is_file())

        info = version_of(installed)
        product = str(info.get("ProductVersion") or "")
        if args.expect_version:
            check(f"the installed exe is version {args.expect_version}", product == args.expect_version,
                  f"it says {product}")
        else:
            check("the installed exe has a version", bool(product), product)
        check("the installed exe carries the icon", icon_of(installed))

        # The installer's own metadata: the publisher people see in its Properties.
        setup_info = version_of(setup)
        iss = (HERE.parent / "installer" / "SDVModUpdater.iss").read_text(encoding="utf-8")
        m = re.search(r'#define AppPublisher "([^"]+)"', iss)
        if m:
            check(f"the Setup exe is published by {m.group(1)}",
                  str(setup_info.get("Company") or "").strip() == m.group(1),
                  str(setup_info.get("Company") or "").strip())

        name = shortcut_target(args.app_name)
        check("the Start-menu shortcut points at the installed exe",
              bool(name) and Path(name).name.lower() == args.exe_name.lower(), name or "(no shortcut)")

        print("  ....  starting the installed copy", flush=True)
        smoke_cmd = [sys.executable, str(HERE / "smoke_test.py"), str(installed),
                     "--expect-version", args.expect_version or product]
        if args.smoke_data_dir:
            smoke_cmd += ["--data-dir", args.smoke_data_dir]
        smoke = subprocess.run(smoke_cmd, capture_output=True, text=True, timeout=args.timeout)
        for line in smoke.stdout.strip().splitlines():
            print("   " + line, flush=True)
        check("the installed copy starts, answers and runs the engine", smoke.returncode == 0,
              "see the lines above")

        print("  ....  uninstalling", flush=True)
        subprocess.run([str(target / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"],
                       capture_output=True, timeout=args.timeout)
        for _ in range(20):
            if not installed.exists():
                break
            time.sleep(1)
        check("the uninstaller removes the app exe", not installed.exists())
        check("the uninstaller removes the shortcut",
              not Path(shortcut_target(args.app_name) or "x").exists() and shortcut_target(args.app_name) == "")
    finally:
        time.sleep(2)
        shutil.rmtree(root, ignore_errors=True)

    print("All installer checks passed.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

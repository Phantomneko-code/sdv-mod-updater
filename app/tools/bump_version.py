#!/usr/bin/env python3
"""Keep the app version in one place for the build.

  python tools/bump_version.py            show the current version and where it lives
  python tools/bump_version.py 1.2.0      set it everywhere
  python tools/bump_version.py patch|minor|major   step it up

The four files that carry the version are rewritten together, so they can never drift apart:
  launcher.py                    APP_VERSION = "1.1.0"   <- the only copy
  version_info.txt               filevers/prodvers + FileVersion/ProductVersion
  installer/SDVModUpdater.iss    #define AppVersion "1.1.0"
  README.md                      the Setup exe named in the install section
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = ROOT / "launcher.py"
VERSION_INFO = ROOT / "version_info.txt"
ISS = ROOT / "installer" / "SDVModUpdater.iss"
# The README lives one level above app/, and in a lone copy of app/ it may not exist at all.
README = next((p for p in (ROOT / "README.md", ROOT.parent / "README.md") if p.is_file()),
              ROOT.parent / "README.md")


def read_version() -> str:
    m = re.search(r'^APP_VERSION = "([^"]+)"', LAUNCHER.read_text(encoding="utf-8"), re.M)
    if not m:
        sys.exit(f"Could not find APP_VERSION in {LAUNCHER}")
    return m.group(1)


def bump(current: str, step: str) -> str:
    parts = [int(p) for p in current.split(".")]
    while len(parts) < 3:
        parts.append(0)
    major, minor, patch = parts[:3]
    if step == "major":
        major, minor, patch = major + 1, 0, 0
    elif step == "minor":
        minor, patch = minor + 1, 0
    elif step == "patch":
        patch += 1
    else:
        sys.exit(f"Unknown step {step!r}: use major, minor or patch")
    return f"{major}.{minor}.{patch}"


def write(version: str) -> None:
    major, minor, patch = (version.split(".") + ["0", "0"])[:3]
    tuple_v = f"({major}, {minor}, {patch}, 0)"

    text = LAUNCHER.read_text(encoding="utf-8")
    text, n = re.subn(r'^APP_VERSION = "[^"]+"', f'APP_VERSION = "{version}"', text, count=1, flags=re.M)
    if n != 1:
        sys.exit("launcher.py: APP_VERSION line not found")
    LAUNCHER.write_text(text, encoding="utf-8")

    text = VERSION_INFO.read_text(encoding="utf-8")
    text, n1 = re.subn(r"filevers=\([^)]*\)", f"filevers={tuple_v}", text)
    text, n2 = re.subn(r"prodvers=\([^)]*\)", f"prodvers={tuple_v}", text)
    text, n3 = re.subn(r"StringStruct\('FileVersion', '[^']*'\)", f"StringStruct('FileVersion', '{version}')", text)
    text, n4 = re.subn(r"StringStruct\('ProductVersion', '[^']*'\)", f"StringStruct('ProductVersion', '{version}')", text)
    if min(n1, n2, n3, n4) != 1:
        sys.exit("version_info.txt: expected one filevers, prodvers, FileVersion and ProductVersion")
    VERSION_INFO.write_text(text, encoding="utf-8")

    text = ISS.read_text(encoding="utf-8")
    # The default sits under "#ifndef AppVersion"; the build passes the real one with ISCC /DAppVersion.
    text, n = re.subn(r'(#ifndef AppVersion\s*\n\s*#define AppVersion )"[^"]+"',
                      rf'\1"{version}"', text, count=1)
    if n != 1:
        sys.exit("installer/SDVModUpdater.iss: the #ifndef AppVersion default was not found")
    ISS.write_text(text, encoding="utf-8")

    if README.is_file():
        # A miss is an error, not a silent skip: otherwise the docs quietly keep naming the
        # previous version's file.
        text = README.read_text(encoding="utf-8")
        text, n = re.subn(r"SDV Mod Updater Setup [0-9][0-9A-Za-z.\-]*\.exe",
                          f"SDV Mod Updater Setup {version}.exe", text)
        if not n:
            sys.exit(f"{README}: the Setup exe name was not found - the install section changed")
        README.write_text(text, encoding="utf-8")   # every mention, wherever it is


def main(argv: list[str]) -> int:
    current = read_version()
    if not argv:
        print(f"current version: {current}")
        for f in (LAUNCHER, VERSION_INFO, ISS, README):
            print(f"  {f.relative_to(ROOT)}")
        return 0
    arg = argv[0].lstrip("v")
    new = bump(current, arg) if arg in ("major", "minor", "patch") else arg
    if not re.fullmatch(r"\d+\.\d+\.\d+", new):
        sys.exit(f"{arg!r} is not a version like 1.2.0, nor major/minor/patch")
    if new == current:
        print(f"version is already {current}")
        return 0
    write(new)
    print(f"version {current} -> {new}  (launcher.py, version_info.txt, installer/SDVModUpdater.iss, README.md)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""Entry point of the installed app (SDVModUpdater.exe).

Starts the local server and shows the app in its own window (WebView2 through pywebview).
Falls back to the default browser if no WebView is available, or with --browser.
"""
from __future__ import annotations

import sys
from pathlib import Path

import bridge

APP_NAME = "SDV Mod Updater"
APP_VERSION = "1.1.3"

if __name__ == "__main__":
    # This file is also PyInstaller's entry script, and in a frozen build it is imported as
    # __main__ - so everything that must happen on start goes here, never in an if __name__ guard.
    # Frozen builds carry the UI and the engine inside the bundle (sys._MEIPASS).
    bundle = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    if (bundle / "ui").is_dir():
        bridge.UI_DIR = bundle / "ui"
    bridge.APP_VERSION = APP_VERSION
    bridge.APP_NAME = APP_NAME
    sys.exit(bridge.main(sys.argv[1:]))

#!/usr/bin/env python3
"""
Stardew Valley Mod Updater
==========================

Scans your Stardew Valley Mods folder, checks every mod that has a Nexus or
GitHub update key (the same keys SMAPI uses) and installs the updates for you.

  * Nexus Premium accounts: fully automatic (download + install).
  * Free accounts: Nexus only lets apps download for free users after a click
    on the site, so the script opens each mod's download page in your browser.
    Click the download button once per mod and the script installs the file
    by itself (from your Downloads folder, or straight from the
    "Mod Manager Download" button after --register-nxm).
  * GitHub-hosted mods download directly for everyone.

Network access: only api.nexusmods.com (with your own API key), api.github.com,
and the download links those two APIs return. Nothing is sent anywhere else.

Safety:
  * Every replaced mod is backed up to "ModBackups/<date-time>/" next to
    your Mods folder.
  * Your config.json is kept for every mod it updates.
  * Mods without a Nexus or GitHub update key (including mods you're
    developing yourself) are never touched.

Usage (Windows: double-click "Update Mods.bat", or from a terminal):
  python sdv_mod_updater.py            check and update (asks before installing)
  python sdv_mod_updater.py --check    only list outdated mods
  python sdv_mod_updater.py --yes      update everything without asking
  python sdv_mod_updater.py --only 1915 --only "Content Patcher"
  python sdv_mod_updater.py --mods-dir "D:\\Games\\Stardew Valley\\Mods"
  python sdv_mod_updater.py --reset-key   enter a new Nexus API key

Needs Python 3.8+ and nothing else. .7z and .rar mods are unpacked with py7zr,
7-Zip, WinRAR or Windows' built-in tar, whichever is available.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import getpass
import json
import os
import platform
import re
import shutil
import subprocess
import ssl
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

APP_NAME = "SDV-Mod-Updater"
APP_VERSION = "1.2.4"
GAME = "stardewvalley"
API_ROOT = "https://api.nexusmods.com/v1"


def _ssl_context():
    """System certificates plus certifi's up-to-date list when available.

    Older Windows 10 installs often lack current root certificates, which makes
    HTTPS fail with "certificate has expired". The app build ships certifi.
    """
    ctx = ssl.create_default_context()
    try:
        import certifi
        ctx.load_verify_locations(cafile=certifi.where())
    except Exception:
        pass
    return ctx


SSL_CTX = _ssl_context()
FROZEN = bool(getattr(sys, "frozen", False))  # running as the installed .exe (no Python needed)
if os.environ.get("SDV_DATA_DIR"):
    # Set by the app: settings, state and log live in one folder (the app's data folder).
    SCRIPT_DIR = Path(os.environ["SDV_DATA_DIR"])
    SCRIPT_DIR.mkdir(parents=True, exist_ok=True)
elif FROZEN:
    # The installed program keeps its settings and log in the system's usual place for app data:
    # %LOCALAPPDATA% on Windows, ~/Library/Application Support on macOS, ~/.local/share on Linux.
    if sys.platform == "win32":
        _base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    elif sys.platform == "darwin":
        _base = Path.home() / "Library" / "Application Support"
    else:
        _base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    SCRIPT_DIR = _base / "SDV Mod Updater"
    SCRIPT_DIR.mkdir(parents=True, exist_ok=True)
else:
    SCRIPT_DIR = Path(__file__).resolve().parent
CONFIG_PATH = SCRIPT_DIR / "updater_config.json"
STATE_PATH = SCRIPT_DIR / "updater_state.json"
LOG_PATH = SCRIPT_DIR / "updater_log.txt"
API_KEYS_URL = "https://next.nexusmods.com/settings/api-keys"
VORTEX_MARKER = "__folder_managed_by_vortex"
PRESERVE_FILES = ["config.json"]  # kept from the old mod folder on update
CHECK_WORKERS = 8                 # mods asked about at the same time
CHECK_CACHE_MAX_AGE = 27 * 86400  # Nexus can list what changed in the last month, no further back


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def say(msg: str = "") -> None:
    print(msg, flush=True)


def progress(text: str) -> None:
    """Progress lines go to the console only, not the log file."""
    out = sys.__stdout__ or sys.stdout   # a windowed app has no console at all
    if out is None:
        return
    out.write(text)
    out.flush()


def ask_yes_no(question: str, default: bool = True) -> bool:
    suffix = " [Y/n] " if default else " [y/N] "
    try:
        answer = input(question + suffix).strip().lower()
    except EOFError:
        return default
    if not answer:
        return default
    return answer in ("y", "yes")


def load_json_file(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save_json_file(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(path)


def load_lenient_json(path: Path):
    """SMAPI manifests may contain comments and trailing commas; strip them."""
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    try:
        return json.loads(text)   # most manifests are plain JSON: skip the slow clean-up below
    except ValueError:
        pass

    # Pass 1: drop // and /* */ comments outside of strings.
    out, i, n, in_str = [], 0, len(text), False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if c == '"':
                in_str = False
            i += 1
            continue
        if c == '"':
            in_str = True
            out.append(c)
            i += 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j == -1 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j == -1 else j + 2
        else:
            out.append(c)
            i += 1
    text = "".join(out)

    # Pass 2: drop trailing commas before } or ] outside of strings.
    out, i, n, in_str = [], 0, len(text), False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if c == '"':
                in_str = False
            i += 1
            continue
        if c == '"':
            in_str = True
        elif c == ",":
            j = i + 1
            while j < n and text[j] in " \t\r\n":
                j += 1
            if j < n and text[j] in "}]":
                i += 1
                continue
        out.append(c)
        i += 1
    return json.loads("".join(out))


# --------------------------------------------------------------------------
# Versions
# --------------------------------------------------------------------------

def parse_version(raw):
    if raw is None:
        return None
    v = str(raw).strip().lstrip("vV").strip().split("+")[0].strip()
    m = re.match(r"^(\d+(?:\.\d+)+)\s*(?:[-+ ]?\s*(.*))?$", v)  # needs major.minor, like SMAPI
    if not m:
        return None
    nums = [int(x) for x in m.group(1).split(".")]
    while len(nums) > 1 and nums[-1] == 0:
        nums.pop()
    pre = (m.group(2) or "").split("+")[0].strip().lower()
    return nums, pre


def _cmp_prerelease(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return 1  # release > prerelease
    if not b:
        return -1
    pa, pb = re.split(r"[.\-]", a), re.split(r"[.\-]", b)
    for x, y in zip(pa, pb):
        if x == y:
            continue
        if x.isdigit() and y.isdigit():
            return 1 if int(x) > int(y) else -1
        if x.isdigit():
            return -1
        if y.isdigit():
            return 1
        return 1 if x > y else -1
    return (len(pa) > len(pb)) - (len(pa) < len(pb))


def compare_versions(a, b):
    """Return 1 if a > b, -1 if a < b, 0 if equal, None if either can't be parsed."""
    pa, pb = parse_version(a), parse_version(b)
    if pa is None or pb is None:
        return None
    na, nb = pa[0], pb[0]
    length = max(len(na), len(nb))
    na = na + [0] * (length - len(na))
    nb = nb + [0] * (length - len(nb))
    if na != nb:
        return 1 if na > nb else -1
    return _cmp_prerelease(pa[1], pb[1])


def max_version(versions):
    best = None
    for v in versions:
        if parse_version(v) is None:
            continue
        if best is None or compare_versions(v, best) == 1:
            best = v
    return best


# --------------------------------------------------------------------------
# Mods folder
# --------------------------------------------------------------------------

@dataclass
class InstalledMod:
    folder: Path
    unique_id: str
    name: str
    version: str
    nexus_id: int | None
    github_repo: str | None = None
    vortex: bool = False


@dataclass
class ModGroup:
    source: str            # "nexus" or "github"
    key: str               # Nexus mod ID or "owner/repo"
    mods: list = field(default_factory=list)

    @property
    def nexus_id(self) -> int:
        return int(self.key)

    @property
    def state_key(self) -> str:
        return self.key if self.source == "nexus" else f"github:{self.key.lower()}"

    @property
    def vortex(self) -> bool:
        return any(m.vortex for m in self.mods)

    @property
    def page_url(self) -> str:
        if self.source == "nexus":
            return mod_page_url(self.nexus_id)
        return f"https://github.com/{self.key}/releases"

    @property
    def display_name(self) -> str:
        return self.mods[0].name if self.mods else self.key

    @property
    def installed_version(self):
        return max_version(m.version for m in self.mods) or self.mods[0].version


def nexus_id_from_keys(keys) -> int | None:
    if isinstance(keys, str):
        keys = [keys]
    for key in keys or []:
        m = re.match(r"^\s*nexus\s*:\s*(\d+)", str(key), re.IGNORECASE)
        if m:
            return int(m.group(1))
    return None


def github_repo_from_keys(keys) -> str | None:
    if isinstance(keys, str):
        keys = [keys]
    for key in keys or []:
        m = re.match(r"^\s*github\s*:\s*([\w.\-]+/[\w.\-]+)", str(key), re.IGNORECASE)
        if m:
            return m.group(1)
    return None


def is_vortex_managed(folder: Path, mods_dir: Path, _marker_cache=None) -> bool:
    """Vortex hard-links files from its own storage and drops a marker file in folders it owns."""
    try:
        if (folder / "manifest.json").stat().st_nlink > 1:
            return True
    except OSError:
        pass
    cache = {} if _marker_cache is None else _marker_cache
    current, seen = folder, []
    while True:
        if current in cache:
            hit = cache[current]
            break
        seen.append(current)
        if (current / VORTEX_MARKER).exists():
            hit = True
            break
        if current == mods_dir or current.parent == current:
            hit = False
            break
        current = current.parent
    for f in seen:              # a marker higher up covers every folder below it
        cache[f] = hit
    return hit


def scan_mods(mods_dir: Path):
    """Find every folder with a manifest.json, like SMAPI does."""
    found, problems, manifests = [], [], []

    def walk(folder: Path, depth: int):
        try:
            with os.scandir(folder) as it:
                entries = sorted((Path(e.path) for e in it if e.is_dir()), key=lambda p: p.name)
        except OSError as e:
            problems.append(f"Can't read {folder}: {e}")
            return
        for sub in entries:
            if sub.name.startswith("."):
                continue  # SMAPI ignores folders starting with a dot
            manifest = sub / "manifest.json"
            if manifest.is_file():
                manifests.append(sub)
            elif depth < 6:
                walk(sub, depth + 1)

    walk(mods_dir, 0)
    markers: dict = {}

    def read(sub: Path):
        data = load_lenient_json(sub / "manifest.json")
        return {k.lower(): v for k, v in data.items()}

    # Reading hundreds of small files is mostly waiting on the disk (and on antivirus): read in parallel.
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        datas = list(pool.map(lambda sub: _try(read, sub), manifests))
    for sub, (data, err) in zip(manifests, datas):
        if err is not None:
            problems.append(f"Bad manifest in {sub}: {err}")
            continue
        try:
            found.append(InstalledMod(
                folder=sub,
                unique_id=str(data.get("uniqueid", "")).strip(),
                name=str(data.get("name", sub.name)).strip(),
                version=str(data.get("version", "")).strip(),
                nexus_id=nexus_id_from_keys(data.get("updatekeys")),
                github_repo=github_repo_from_keys(data.get("updatekeys")),
                vortex=is_vortex_managed(sub, mods_dir, markers),
            ))
        except Exception as e:  # noqa: BLE001
            problems.append(f"Bad manifest in {sub}: {e}")
    return found, problems


def _try(fn, *args):
    try:
        return fn(*args), None
    except Exception as e:  # noqa: BLE001
        return None, e


def _steam_libraries(steam_roots) -> list:
    """Every Steam library folder: the Steam folder itself plus those in libraryfolders.vdf."""
    libraries = []
    for root in steam_roots:
        if root in libraries:
            continue
        libraries.append(root)
        vdf = root / "steamapps" / "libraryfolders.vdf"
        try:
            text = vdf.read_text(errors="ignore") if vdf.is_file() else ""
        except OSError:
            text = ""
        for m in re.finditer(r'"path"\s+"(.+?)"', text):
            lib = Path(m.group(1).replace("\\\\", "\\"))
            if lib not in libraries:
                libraries.append(lib)
    return libraries


def find_mods_dir() -> Path | None:
    candidates = []
    system = platform.system()
    home = Path.home()
    if system == "Windows":
        steam_roots = []
        try:
            import winreg  # type: ignore
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                steam_roots.append(Path(winreg.QueryValueEx(k, "SteamPath")[0]))
        except Exception:  # noqa: BLE001
            pass
        steam_roots += [Path(r"C:\Program Files (x86)\Steam"), Path(r"C:\Program Files\Steam")]
        for lib in _steam_libraries(steam_roots):
            candidates.append(lib / "steamapps" / "common" / "Stardew Valley" / "Mods")
        candidates += [
            Path(r"C:\Program Files (x86)\GOG Galaxy\Games\Stardew Valley\Mods"),
            Path(r"C:\GOG Games\Stardew Valley\Mods"),
            Path(r"C:\XboxGames\Stardew Valley\Content\Mods"),
        ]
    elif system == "Darwin":
        for lib in _steam_libraries([home / "Library/Application Support/Steam"]):
            candidates.append(lib / "steamapps/common/Stardew Valley/Contents/MacOS/Mods")
        candidates += [
            Path("/Applications/Stardew Valley.app/Contents/MacOS/Mods"),        # GOG
            home / "Applications/Stardew Valley.app/Contents/MacOS/Mods",
        ]
    else:
        steam_roots = [
            home / ".local/share/Steam",
            home / ".steam/steam",
            home / ".steam/debian-installation",
            home / ".var/app/com.valvesoftware.Steam/.local/share/Steam",   # Flatpak Steam
            home / "snap/steam/common/.local/share/Steam",                    # Snap Steam
        ]
        for lib in _steam_libraries(steam_roots):
            candidates.append(lib / "steamapps/common/Stardew Valley/Mods")
        candidates += [
            home / "GOG Games/Stardew Valley/game/Mods",
            home / "Games/stardew-valley/drive_c/GOG Games/Stardew Valley/Mods",
        ]
    for c in candidates:
        try:
            if c.is_dir():
                return c
        except OSError:
            continue
    return None


def game_is_running() -> bool:
    if platform.system() == "Windows":
        try:
            raw = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, timeout=10,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
            out = raw.decode("utf-8", errors="replace").lower()  # odd names can't crash the check
        except Exception:  # noqa: BLE001
            return False
        return "stardewmoddingapi.exe" in out or "stardew valley.exe" in out
    # macOS / Linux: look at program names only (never arguments, which may hold the Mods path).
    try:
        raw = subprocess.run(["ps", "-A", "-o", "comm="], capture_output=True, timeout=10).stdout
    except Exception:  # noqa: BLE001
        return False
    for line in raw.decode("utf-8", errors="replace").splitlines():
        name = line.strip().rsplit("/", 1)[-1].lower()
        # Linux cuts names to 15 characters ("StardewModdingA").
        if name.startswith(("stardewmodding", "stardew valley", "stardewvalley")):
            return True
    return False


# --------------------------------------------------------------------------
# Nexus API
# --------------------------------------------------------------------------

class NexusError(Exception):
    pass


class NexusClient:
    def __init__(self, api_key: str):
        self.api_key = api_key

    def get(self, path: str):
        for attempt in range(3):  # retry brief connection drops
            try:
                return self._get_once(path)
            except NexusError as e:
                if "Network error" not in str(e) or attempt == 2:
                    raise
                time.sleep(2 * (attempt + 1))

    def _get_once(self, path: str):
        req = urllib.request.Request(API_ROOT + path, headers={
            "apikey": self.api_key,
            "Accept": "application/json",
            "Application-Name": APP_NAME,
            "Application-Version": APP_VERSION,
            "User-Agent": f"{APP_NAME}/{APP_VERSION} (Python {platform.python_version()})",
        })
        try:
            with urllib.request.urlopen(req, timeout=30, context=SSL_CTX) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:300]
            if e.code == 401:
                raise NexusError("Nexus rejected the API key (401). Run with --reset-key.") from e
            if e.code == 429:
                raise NexusError("Nexus rate limit reached (429). Try again in an hour.") from e
            raise NexusError(f"HTTP {e.code} for {path}: {body}") from e
        except urllib.error.URLError as e:
            raise NexusError(f"Network error for {path}: {e.reason}") from e

    def validate(self):
        return self.get("/users/validate.json")

    def mod_info(self, mod_id: int):
        return self.get(f"/games/{GAME}/mods/{mod_id}.json")

    def mod_files(self, mod_id: int):
        return self.get(f"/games/{GAME}/mods/{mod_id}/files.json").get("files", [])

    def download_links(self, mod_id: int, file_id: int, key: str = "", expires: str = ""):
        query = ""
        if key and expires:  # one-time permission from a "Mod Manager Download" click (free accounts)
            query = "?" + urllib.parse.urlencode({"key": key, "expires": expires})
        return self.get(f"/games/{GAME}/mods/{mod_id}/files/{file_id}/download_link.json{query}")


def mod_page_url(mod_id: int) -> str:
    return f"https://www.nexusmods.com/{GAME}/mods/{mod_id}"


def file_page_url(mod_id: int, file_id: int) -> str:
    return f"https://www.nexusmods.com/{GAME}/mods/{mod_id}?tab=files&file_id={file_id}"


def is_main_file(f) -> bool:
    cat = str(f.get("category_name") or "").upper()
    return cat == "MAIN" or (not cat and f.get("category_id") == 1)


def latest_nexus_version(info, files):
    """Like SMAPI: the newest of the page version and every main/optional file version."""
    candidates = [info.get("version")]
    candidates += [f.get("version") for f in files
                   if str(f.get("category_name") or "").upper() in ("MAIN", "OPTIONAL")
                   or f.get("category_id") in (1, 3)]
    return max_version(candidates) or info.get("version")


def github_latest(repo: str):
    """Return (version, asset_name, download_url) for the newest GitHub release, or raise."""
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/latest", headers={
        "Accept": "application/vnd.github+json", "User-Agent": f"{APP_NAME}/{APP_VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=30, context=SSL_CTX) as resp:
            rel = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise NexusError(f"GitHub HTTP {e.code} for {repo}") from e
    except urllib.error.URLError as e:
        raise NexusError(f"GitHub network error for {repo}: {e.reason}") from e
    version = str(rel.get("tag_name") or rel.get("name") or "")
    m = re.search(r"\d+(?:\.\d+)+(?:[-+][\w.\-]+)?", version)
    version = m.group(0) if m else version
    assets = [a for a in rel.get("assets", []) if str(a.get("name", "")).lower().endswith((".zip", ".7z"))]
    zips = [a for a in assets if a["name"].lower().endswith(".zip")] or assets
    asset = zips[0] if zips else None
    return version, (asset or {}).get("name"), (asset or {}).get("browser_download_url")


def slim_files(files) -> list:
    """The parts of a mod's file list the updater uses: main and optional files, a few fields each."""
    keep = ("file_id", "name", "version", "category_name", "category_id", "is_primary",
            "uploaded_timestamp", "file_name")
    return [{k: f.get(k) for k in keep} for f in files
            if str(f.get("category_name") or "").upper() in ("MAIN", "OPTIONAL")
            or f.get("category_id") in (1, 3)]


def nexus_changes_since(client: NexusClient, oldest: float):
    """{mod id: last change time} for every mod changed since `oldest`, in one request.

    None when Nexus can't say (the oldest check is over a month old, or the request failed):
    then every mod is asked about directly, as before.
    """
    age = time.time() - oldest
    if age < 23 * 3600:
        period = "1d"
    elif age < 6.5 * 86400:
        period = "1w"
    elif age < CHECK_CACHE_MAX_AGE:
        period = "1m"
    else:
        return None
    try:
        rows = client.get(f"/games/{GAME}/mods/updated.json?period={period}")
    except NexusError:
        return None
    changed = {}
    for r in rows or []:
        try:
            changed[int(r["mod_id"])] = max(int(r.get("latest_file_update") or 0),
                                            int(r.get("latest_mod_activity") or 0))
        except (KeyError, TypeError, ValueError):
            continue
    return changed


def pick_main_file(group: ModGroup, files, target_version, state, interactive: bool):
    """Choose which Nexus file to install. Returns the file dict or None."""
    mains = [f for f in files if is_main_file(f)]
    if not mains:
        return None
    if len(mains) == 1:
        return mains[0]

    # Reuse the choice made last time (by file display name).
    remembered = state.get("mods", {}).get(group.state_key, {}).get("file_name_choice")
    if remembered:
        same = [f for f in mains if f.get("name") == remembered]
        if same:
            return max(same, key=lambda f: f.get("uploaded_timestamp", 0))

    matching = [f for f in mains if compare_versions(f.get("version"), target_version) == 0]
    if len(matching) == 1:
        return matching[0]

    primary = [f for f in (matching or mains) if f.get("is_primary")]
    if len(primary) == 1:
        return primary[0]

    if not interactive:
        return None
    say(f"\n  {group.display_name} has several main files. Which one do you use?")
    options = sorted(mains, key=lambda f: -f.get("uploaded_timestamp", 0))
    for i, f in enumerate(options, 1):
        say(f"    {i}. {f.get('name')}  (v{f.get('version')}, {f.get('file_name')})")
    say("    0. Skip this mod")
    while True:
        try:
            choice = input("  Number: ").strip()
        except EOFError:
            return None
        if choice.isdigit() and 0 <= int(choice) <= len(options):
            if choice == "0":
                return None
            picked = options[int(choice) - 1]
            state.setdefault("mods", {}).setdefault(group.state_key, {})[
                "file_name_choice"] = picked.get("name")
            return picked


# --------------------------------------------------------------------------
# Getting the archive
# --------------------------------------------------------------------------

def safe_url(url: str) -> str:
    """Percent-encode spaces and other unsafe characters (Nexus CDN links contain raw file names)."""
    parts = urllib.parse.urlsplit(url)
    path = urllib.parse.quote(parts.path, safe="/%:@!$&'()*+,;=~-._")
    query = urllib.parse.quote(parts.query, safe="=&%/:+,;@!$'()*~-._?")
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, query, parts.fragment))


def download_file(url: str, dest: Path) -> None:
    req = urllib.request.Request(safe_url(url), headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=60, context=SSL_CTX) as resp, open(dest, "wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if total:
                pct = done * 100 // total
                progress(f"\r    downloading... {pct:3d}%  ({done // 1024:,} KB)")
    progress("\r" + " " * 60 + "\r")


def downloads_folder() -> Path:
    """Where the browser saves files. Linux desktops may name it in the user's own language."""
    if platform.system() == "Linux":
        try:
            out = subprocess.run(["xdg-user-dir", "DOWNLOAD"], capture_output=True, text=True,
                                 timeout=5).stdout.strip()
            if out and Path(out).is_dir() and Path(out) != Path.home():
                return Path(out)
        except Exception:  # noqa: BLE001
            pass
    return Path.home() / "Downloads"


def find_in_downloads(downloads: Path, file_name: str) -> Path | None:
    """Find a finished download, allowing for browser suffixes like ' (1)'."""
    if not file_name:
        return None
    stem, ext = os.path.splitext(file_name)
    pattern = re.compile(re.escape(stem) + r"(?: ?\(\d+\))?" + re.escape(ext) + r"$", re.IGNORECASE)
    try:
        hits = [p for p in downloads.iterdir() if p.is_file() and pattern.match(p.name)]
    except OSError:
        return None
    if not hits:
        return None
    newest = max(hits, key=lambda p: p.stat().st_mtime)
    # Make sure the browser has finished writing it.
    size = newest.stat().st_size
    time.sleep(1.0)
    if newest.stat().st_size != size or size == 0:
        return None
    return newest


# --------------------------------------------------------------------------
# Installing
# --------------------------------------------------------------------------

def _find_tool(names, extra_dirs):
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    for d in extra_dirs:
        for name in names:
            candidate = Path(d) / name
            if candidate.is_file():
                return str(candidate)
    return None


def _extract_with_external_tool(archive: Path, dest: Path) -> None:
    """Unpack .7z/.rar with whatever is on this PC: py7zr, 7-Zip, WinRAR, or Windows' tar."""
    errors = []
    name = archive.name.lower()
    if name.endswith(".7z"):
        try:
            import py7zr  # type: ignore
            with py7zr.SevenZipFile(archive, "r") as z:
                z.extractall(dest)
            return
        except ImportError:
            errors.append("py7zr not installed")
        except Exception as e:  # noqa: BLE001
            errors.append(f"py7zr: {e}")

    system = platform.system()
    if system == "Windows":
        pf = [os.environ.get("ProgramFiles", r"C:\Program Files"),
              os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")]
        seven_dirs, rar_dirs = [Path(d) / "7-Zip" for d in pf], [Path(d) / "WinRAR" for d in pf]
        tar_names = ["tar.exe", "bsdtar"]
    else:
        # An app started from the Dock or a menu may not have Homebrew's folders on its PATH.
        seven_dirs = rar_dirs = ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"]
        tar_names = ["bsdtar", "tar"] if system == "Darwin" else ["bsdtar"]  # macOS tar is bsdtar
    tools = [
        (_find_tool(["7z.exe", "7z", "7zz", "7za.exe", "7za"], seven_dirs),
         lambda exe: [exe, "x", "-y", f"-o{dest}", str(archive)]),
        (_find_tool(["WinRAR.exe"], rar_dirs) if system == "Windows" else None,
         lambda exe: [exe, "x", "-ibck", "-y", "-inul", str(archive), str(dest) + os.sep]),
        (_find_tool(["unrar"], rar_dirs) if system != "Windows" else None,
         lambda exe: [exe, "x", "-y", "-idq", str(archive), str(dest) + os.sep]),
        (_find_tool(["unar"], rar_dirs) if system != "Windows" else None,
         lambda exe: [exe, "-q", "-f", "-D", "-o", str(dest), str(archive)]),
        (_find_tool(tar_names, rar_dirs if system != "Windows" else []),
         lambda exe: [exe, "-xf", str(archive), "-C", str(dest)]),
    ]
    for exe, make_cmd in tools:
        if not exe:
            continue
        try:
            result = subprocess.run(make_cmd(exe), capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", timeout=600, stdin=subprocess.DEVNULL,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as e:  # noqa: BLE001
            errors.append(f"{Path(exe).name}: {e}")
            continue
        if result.returncode == 0 and any(dest.iterdir()):
            return
        errors.append(f"{Path(exe).name} exit {result.returncode}: {(result.stderr or result.stdout).strip()[:150]}")
        for child in dest.iterdir():  # clean up a partial attempt
            shutil.rmtree(child, ignore_errors=True) if child.is_dir() else child.unlink()
    raise RuntimeError(f"Couldn't unpack {archive.suffix} file ({'; '.join(errors) or 'no unpacking tool found'}). "
                       + ("Installing 7-Zip (7-zip.org) fixes this." if system == "Windows" else
                        "Installing 7-Zip or unar (e.g. 'brew install sevenzip' / "
                        "'sudo apt install 7zip') fixes this."))


def extract_archive(archive: Path, dest: Path) -> None:
    name = archive.name.lower()
    if name.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            root = dest.resolve()
            for member in z.infolist():
                target = (dest / member.filename).resolve()
                if root not in target.parents and target != root:
                    raise RuntimeError(f"Unsafe path in archive: {member.filename}")
            z.extractall(dest)
    elif name.endswith((".7z", ".rar")):
        _extract_with_external_tool(archive, dest)
    else:
        raise RuntimeError(f"Unknown archive type: {archive.name}")
    # Refuse anything that escaped the folder (external tools do their own checks, but be sure).
    root = dest.resolve()
    for path in dest.rglob("*"):
        if root not in path.resolve().parents:
            raise RuntimeError("Unsafe path in archive")


def manifests_in(folder: Path):
    """Map lower-case UniqueID -> folder for every mod inside an extracted archive."""
    result = {}
    for manifest in folder.rglob("manifest.json"):
        if any(part.startswith(".") or part == "__MACOSX" for part in manifest.relative_to(folder).parts):
            continue
        try:
            data = {k.lower(): v for k, v in load_lenient_json(manifest).items()}
        except Exception:  # noqa: BLE001
            continue
        uid = str(data.get("uniqueid", "")).strip().lower()
        if uid and uid not in result:
            result[uid] = (manifest.parent, str(data.get("version", "")),
                           nexus_id_from_keys(data.get("updatekeys")))
    return result


def install_archive(archive: Path, group: ModGroup, backup_root: Path,
                    install_new_components: bool) -> list:
    """Replace each installed component with the version in the archive."""
    log = []
    with tempfile.TemporaryDirectory(prefix="sdvmod_") as tmp:
        tmp = Path(tmp)
        extract_archive(archive, tmp)
        new_mods = manifests_in(tmp)
        if not new_mods:
            raise RuntimeError("No manifest.json found in the download.")

        installed_by_uid = {}
        for m in group.mods:
            installed_by_uid.setdefault(m.unique_id.lower(), []).append(m)
        matched = [uid for uid in new_mods if uid in installed_by_uid]
        if not matched and group.source == "nexus":
            # The author may have renamed the mod's UniqueID. Accept it when there's exactly one mod
            # on each side and the new one points at the same Nexus page.
            same_page = [uid for uid, v in new_mods.items() if v[2] == group.nexus_id]
            if len(installed_by_uid) == 1 and len(same_page) == 1:
                old_uid = next(iter(installed_by_uid))
                installed_by_uid[same_page[0]] = installed_by_uid.pop(old_uid)
                matched = same_page
                log.append(f"(UniqueID changed by the author: {old_uid} -> {same_page[0]})")
        if not matched:
            raise RuntimeError("The download doesn't contain any of the installed mods "
                               "(UniqueIDs don't match); left untouched.")

        backup_root.mkdir(parents=True, exist_ok=True)
        for old, uid in [(m, uid) for uid in matched for m in installed_by_uid[uid]]:
            src, new_version = new_mods[uid][:2]
            backup = backup_root / old.folder.name
            n = 2
            while backup.exists():
                backup = backup_root / f"{old.folder.name} ({n})"
                n += 1

            shutil.move(str(old.folder), str(backup))
            try:
                shutil.copytree(src, old.folder)
                for keep in PRESERVE_FILES:
                    if (backup / keep).is_file():
                        shutil.copy2(backup / keep, old.folder / keep)
            except Exception:
                shutil.rmtree(old.folder, ignore_errors=True)
                shutil.move(str(backup), str(old.folder))
                raise
            log.append(f"{old.name}: {old.version} -> {new_version}")

        extra = [uid for uid in new_mods if uid not in installed_by_uid]
        if extra:
            parent = installed_by_uid[matched[0]][0].folder.parent
            for uid in extra:
                src, ver = new_mods[uid][:2]
                if install_new_components:
                    target = parent / src.name
                    if target.exists():
                        log.append(f"(skipped new component {src.name}: folder already exists)")
                        continue
                    shutil.copytree(src, target)
                    log.append(f"new component installed: {src.name} {ver}")
                else:
                    log.append(f"(not installed: extra component '{src.name}' — "
                               f"use --install-new-components if you want it)")
    return log


def install_new_mods(archive: Path, mods_dir: Path, fallback_name: str) -> list:
    """Install a mod that isn't installed yet: copy each mod folder in the archive into Mods."""
    log = []
    with tempfile.TemporaryDirectory(prefix="sdvmod_") as tmp:
        tmp = Path(tmp)
        extract_archive(archive, tmp)
        new_mods = manifests_in(tmp)
        if not new_mods:
            raise RuntimeError("No manifest.json found in the download.")
        for uid, (src, ver, _) in new_mods.items():
            folder_name = src.name if src != tmp else re.sub(r'[<>:"/\\|?*]', "", fallback_name).strip() or uid
            target = mods_dir / folder_name
            if target.exists():
                log.append(f"(skipped {folder_name}: a folder with that name already exists)")
                continue
            shutil.copytree(src, target)
            log.append(f"installed new mod: {folder_name} {ver}")
    return log


class InstallLock:
    """Stops two runs (e.g. several Mod Manager Download clicks) from installing at the same time."""

    def __init__(self, path: Path):
        self.path = path

    def __enter__(self):
        waited = False
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                return self
            except FileExistsError:
                try:
                    if time.time() - self.path.stat().st_mtime > 900:  # stale (crashed run)
                        self.path.unlink()
                        continue
                except OSError:
                    continue
                if not waited:
                    say("Another install is running - waiting for it to finish...")
                    waited = True
                time.sleep(1)

    def __exit__(self, *exc):
        try:
            self.path.unlink()
        except OSError:
            pass


# --------------------------------------------------------------------------
# "Mod Manager Download" (nxm://) links
# --------------------------------------------------------------------------

NXM_KEY = r"Software\Classes\nxm"


def _console_python() -> str:
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").is_file():
        return str(exe.parent / "python.exe")
    return str(exe)


def nxm_handler_command() -> str:
    if FROZEN:
        return f'"{sys.executable}" --nxm "%1"'
    return f'"{_console_python()}" "{Path(__file__).resolve()}" --nxm "%1"'


def is_our_handler(command) -> bool:
    c = (command or "").lower()
    return any(x in c for x in ("sdv_mod_updater", "sdv mod updater", "sdvmodupdater", "sdv-mod-updater"))


def read_nxm_handler():
    if platform.system() == "Linux":
        # The desktop file that opens nxm:// links, e.g. "sdv-mod-updater-nxm.desktop".
        try:
            return subprocess.run(["xdg-mime", "query", "default", "x-scheme-handler/nxm"],
                                  capture_output=True, text=True, timeout=10).stdout.strip() or None
        except Exception:  # noqa: BLE001
            return None
    try:
        import winreg  # type: ignore
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, NXM_KEY + r"\shell\open\command") as k:
            return winreg.QueryValueEx(k, "")[0]
    except Exception:  # noqa: BLE001
        return None


def write_nxm_handler(command: str) -> None:
    import winreg  # type: ignore
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, NXM_KEY) as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "URL:NXM Protocol")
        winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, NXM_KEY + r"\shell\open\command") as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, command)


def register_nxm(config) -> int:
    if platform.system() != "Windows":
        say("Registering for Mod Manager Download links is only supported on Windows.")
        return 1
    current = read_nxm_handler()
    mine = nxm_handler_command()
    if current and current != mine and not is_our_handler(current):
        config["nxm_previous"] = current
        say(f"Current handler (saved, restored by --unregister-nxm):\n  {current}")
        if "vortex" in current.lower():
            say("Note: while the updater is registered, Vortex's own 'Mod Manager Download' button\n"
                "won't open Vortex. Run with --unregister-nxm to give it back.")
    write_nxm_handler(mine)
    config["nxm_registered"] = True
    save_json_file(CONFIG_PATH, config)
    say("Done. 'Mod Manager Download' buttons on Nexus (Stardew Valley) now go to this updater.")
    return 0


def unregister_nxm(config) -> int:
    if platform.system() != "Windows":
        return 1
    if not is_our_handler(read_nxm_handler()):
        # Never touch a handler that isn't ours (e.g. Vortex's).
        config["nxm_registered"] = False
        save_json_file(CONFIG_PATH, config)
        say("The updater isn't the Mod Manager Download handler, so nothing to change.")
        return 0
    previous = config.pop("nxm_previous", None)
    if previous:
        write_nxm_handler(previous)
        say(f"Restored the previous handler:\n  {previous}")
    else:
        try:
            import winreg  # type: ignore
            for sub in (r"\shell\open\command", r"\shell\open", r"\shell", ""):
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, NXM_KEY + sub)
        except Exception:  # noqa: BLE001
            pass
        say("Removed the updater as the Mod Manager Download handler.")
    config["nxm_registered"] = False
    save_json_file(CONFIG_PATH, config)
    return 0


def parse_nxm(url: str):
    parts = urllib.parse.urlsplit(url.strip().strip('"'))
    m = re.match(r"^/mods/(\d+)/files/(\d+)", parts.path)
    if parts.scheme.lower() != "nxm" or not m:
        raise ValueError(f"Not a Nexus mod download link: {url}")
    query = dict(urllib.parse.parse_qsl(parts.query))
    return parts.netloc.lower(), int(m.group(1)), int(m.group(2)), query


def handle_nxm(url: str, client: NexusClient, mods_dir: Path, state) -> int:
    game, mod_id, file_id, query = parse_nxm(url)
    if game != GAME:
        say(f"This link is for '{game}', not Stardew Valley. Nothing to do.")
        return 1
    files = client.mod_files(mod_id)
    f = next((x for x in files if x.get("file_id") == file_id), {"file_id": file_id})
    file_name = f.get("file_name") or f"{mod_id}-{file_id}.zip"
    say(f"> {file_name}")

    while game_is_running():
        input("Stardew Valley / SMAPI is running. Close the game, then press Enter... ")

    installed, _ = scan_mods(mods_dir)
    group = ModGroup("nexus", str(mod_id))
    group.mods = [m for m in installed if m.nexus_id == mod_id]
    links = client.download_links(mod_id, file_id, query.get("key", ""), query.get("expires", ""))
    if not links:
        raise NexusError("Nexus returned no download link")

    backup_root = mods_dir.parent / "ModBackups" / datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    with tempfile.TemporaryDirectory(prefix="sdvdl_") as tmp:
        archive = Path(tmp) / file_name
        download_file(links[0]["URI"], archive)
        if group.mods:
            lines = install_archive(archive, group, backup_root, install_new_components=False)
        else:
            info = client.mod_info(mod_id)
            lines = install_new_mods(archive, mods_dir, info.get("name") or file_name)
    for line in lines:
        say(f"    {line}")
    entry = state.setdefault("mods", {}).setdefault(str(mod_id), {})
    entry.update({"file_id": file_id, "file_name": file_name, "version": f.get("version"),
                  "installed": datetime.now().isoformat()})
    save_json_file(STATE_PATH, state)
    if group.mods:
        say(f"Old version backed up in: {backup_root}")
    return 0


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

class _Tee:
    """Send everything printed to the console and to updater_log.txt."""

    def __init__(self, stream, log_file):
        self.stream, self.log_file = stream, log_file

    def write(self, text):
        self.stream.write(text)
        try:
            if text.strip():
                self.log_file.write(text.replace("\r", "\n"))
            elif "\n" in text:
                self.log_file.write("\n")
        except Exception:  # noqa: BLE001
            pass

    def flush(self):
        self.stream.flush()
        try:
            self.log_file.flush()
        except Exception:  # noqa: BLE001
            pass


def get_api_key(config, reset: bool) -> str:
    key = os.environ.get("NEXUS_API_KEY") or ("" if reset else config.get("api_key", ""))
    if key:
        return key
    say("You need your personal Nexus Mods API key. Opening the page in your browser:")
    say(f"  {API_KEYS_URL}")
    say("Sign in if asked, scroll to 'Personal API Key' at the bottom, and copy it.")
    say("(Paste with Ctrl+V or a right-click.)")
    try:
        webbrowser.open(API_KEYS_URL)
    except Exception:  # noqa: BLE001
        pass
    key = getpass.getpass("Paste it here (it won't show as you paste) and press Enter: ").strip()
    if not key:
        sys.exit("No API key given.")
    config["api_key"] = key
    save_json_file(CONFIG_PATH, config)
    say(f"Saved to {CONFIG_PATH.name} next to this script.\n")
    return key


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Update Stardew Valley mods from Nexus Mods and GitHub.")
    p.add_argument("--mods-dir", help="Path to your Stardew Valley Mods folder")
    p.add_argument("--downloads-dir", help="Where your browser saves files (free accounts)")
    p.add_argument("--check", action="store_true", help="Only list outdated mods")
    p.add_argument("--yes", "-y", action="store_true", help="Don't ask, update everything")
    p.add_argument("--only", action="append", default=[],
                   help="Only these mods (Nexus ID, GitHub repo or part of the name); repeatable")
    p.add_argument("--vortex", choices=["update", "skip"], default="update",
                   help="Mods Vortex installed are updated like any other; 'skip' leaves them alone this run")
    p.add_argument("--install-new-components", action="store_true",
                   help="Also install extra mods that come in an update's archive")
    p.add_argument("--reset-key", action="store_true", help="Enter a new Nexus API key")
    p.add_argument("--force", action="store_true", help="Run even if the game is open")
    p.add_argument("--register-nxm", action="store_true",
                   help="Make Nexus 'Mod Manager Download' buttons send mods to this updater")
    p.add_argument("--unregister-nxm", action="store_true",
                   help="Give 'Mod Manager Download' back to the previous handler (e.g. Vortex)")
    p.add_argument("--nxm", help=argparse.SUPPRESS)  # called by Windows with an nxm:// link
    p.add_argument("--no-pause", action="store_true", help=argparse.SUPPRESS)
    args = p.parse_args(argv)

    log_file = None
    try:
        log_file = open(LOG_PATH, "a" if args.nxm else "w", encoding="utf-8")
        sys.stdout = _Tee(sys.__stdout__, log_file)
    except OSError:
        pass

    say(f"Stardew Valley Mod Updater {APP_VERSION}   ({datetime.now():%Y-%m-%d %H:%M})\n")
    config = load_json_file(CONFIG_PATH, {})
    state = load_json_file(STATE_PATH, {})
    if config.pop("vortex_mode", None) is not None:   # the old remembered "skip" choice is gone
        save_json_file(CONFIG_PATH, config)
    if args.register_nxm:
        return register_nxm(config)
    if args.unregister_nxm:
        return unregister_nxm(config)

    # Mods folder
    mods_dir = Path(args.mods_dir) if args.mods_dir else (
        Path(config["mods_dir"]) if config.get("mods_dir") else find_mods_dir())
    if not mods_dir or not mods_dir.is_dir():
        entered = input("Couldn't find your Mods folder. Paste its full path: ").strip().strip('"')
        mods_dir = Path(entered)
        if not mods_dir.is_dir():
            say(f"Not a folder: {mods_dir}")
            return 1
    if config.get("mods_dir") != str(mods_dir):
        config["mods_dir"] = str(mods_dir)
        save_json_file(CONFIG_PATH, config)
    say(f"Mods folder: {mods_dir}")

    if not args.check and not args.force and game_is_running():
        say("Stardew Valley / SMAPI is running. Close the game first (or use --force).")
        return 1

    # Nexus
    client = NexusClient(get_api_key(config, args.reset_key))
    try:
        me = client.validate()
    except NexusError as e:
        say(str(e))
        return 1
    premium = bool(me.get("is_premium"))
    say(f"Nexus account: {me.get('name')} "
        f"({'Premium - fully automatic' if premium else 'free - one click per Nexus mod'})\n")

    if args.nxm:
        with InstallLock(SCRIPT_DIR / "updater.lock"):  # noqa: SIM117
            try:
                handle_nxm(args.nxm, client, mods_dir, state)
                say("Installed. This window closes in a few seconds.")
                time.sleep(4)
                return 0
            except Exception as e:  # noqa: BLE001
                say(f"! {e}")
                input("Press Enter to close... ")
                return 2

    # Scan
    installed, problems = scan_mods(mods_dir)
    for prob in problems:
        say(f"  ! {prob}")
    groups: dict[tuple, ModGroup] = {}
    no_key = []
    for m in installed:
        if m.nexus_id is not None:
            k = ("nexus", str(m.nexus_id))
        elif m.github_repo:
            k = ("github", m.github_repo.lower())
        else:
            no_key.append(m)
            continue
        if k not in groups:
            groups[k] = ModGroup(k[0], str(m.nexus_id) if k[0] == "nexus" else m.github_repo)
        groups[k].mods.append(m)
    n_nexus = sum(1 for g in groups.values() if g.source == "nexus")
    say(f"Found {len(installed)} mods ({sum(m.vortex for m in installed)} installed by Vortex): "
        f"{n_nexus} Nexus pages and {len(groups) - n_nexus} GitHub repos to check, "
        f"{len(no_key)} with no update key (left alone).")

    if args.only:
        wanted = [w.lower() for w in args.only]
        groups = {k: g for k, g in groups.items()
                  if g.key.lower() in wanted or any(w in m.name.lower() for w in wanted for m in g.mods)}
        say(f"Limited to {len(groups)} by --only.")

    # Check versions. Mods whose Nexus page hasn't changed since the last check are answered from
    # that check (one request covers them all); the rest are asked about several at a time.
    outdated = []  # dicts: group, latest, files / asset
    ordered = sorted(groups.values(), key=lambda g: g.display_name.lower())
    known = state.setdefault("check_cache", {})
    now = time.time()
    usable = {k: v for k, v in known.items()
              if isinstance(v, dict) and now - float(v.get("checked") or 0) < CHECK_CACHE_MAX_AGE}
    changed = None
    if usable and any(g.source == "nexus" and g.key in usable for g in ordered):
        changed = nexus_changes_since(client, min(float(v["checked"]) for v in usable.values()))

    def still_good(g) -> bool:
        entry = usable.get(g.key)
        if g.source != "nexus" or changed is None or not entry:
            return False
        return changed.get(g.nexus_id, 0) < float(entry["checked"]) - 300   # 5 min for clock drift

    from_cache = [g for g in ordered if still_good(g)]
    to_ask = [g for g in ordered if not still_good(g)]
    say(f"Checking {len(ordered)} mods for updates..."
        + (f" ({len(from_cache)} unchanged on Nexus since the last check, {len(to_ask)} to ask about)"
           if from_cache else ""))

    def look_up(g):
        """Runs on a worker thread: network only, no printing."""
        if g.source == "github":
            return {"github": github_latest(g.key)}
        info = client.mod_info(g.nexus_id)
        status = info.get("status")
        if status and status != "published":
            return {"hidden": True}
        files = slim_files(client.mod_files(g.nexus_id))
        return {"latest": latest_nexus_version(info, files), "files": files}

    def judge(g, res, cached: bool):
        """Record the answer and say what it means for this mod (main thread)."""
        if "github" in res:
            latest, asset_name, url = res["github"]
            if compare_versions(latest, g.installed_version) == 1:
                outdated.append({"group": g, "latest": latest, "asset": asset_name, "url": url})
                return f"update {g.installed_version} -> {latest}"
            return f"up to date ({g.installed_version})"
        if not cached:
            known[g.key] = {"checked": time.time(), **res}
        if res.get("hidden"):
            return "page hidden or removed on Nexus - skipped"
        latest, files = res["latest"], res["files"]
        if compare_versions(latest, g.installed_version) != 1:
            return f"up to date ({g.installed_version})"
        chosen = pick_main_file(g, files, latest, state, interactive=False)
        recorded = state.get("mods", {}).get(g.state_key, {}).get("file_id")
        if chosen and recorded and chosen.get("file_id") == recorded:
            return "up to date (newest file already installed)"
        outdated.append({"group": g, "latest": latest, "files": files})
        return f"update {g.installed_version} -> {latest}"

    for g in from_cache:
        judge(g, usable[g.key], cached=True)

    stop_error = None
    if to_ask:
        busy_names: dict = {}
        lock = threading.Lock()

        def work(g):
            with lock:
                busy_names[g.key] = g.display_name
            try:
                return look_up(g)
            finally:
                with lock:
                    busy_names.pop(g.key, None)

        pool = concurrent.futures.ThreadPoolExecutor(max_workers=CHECK_WORKERS)
        futures = {pool.submit(work, g): g for g in to_ask}
        pending, done_n = set(futures), 0
        try:
            while pending:
                finished, pending = concurrent.futures.wait(
                    pending, timeout=0.5, return_when=concurrent.futures.FIRST_COMPLETED)
                for fut in finished:
                    g = futures[fut]
                    done_n += 1
                    try:
                        verdict = judge(g, fut.result(), cached=False)
                    except Exception as e:  # noqa: BLE001 - one odd answer must not end the check
                        verdict = f"! {e}"
                        if isinstance(e, NexusError) and ("(429)" in str(e) or "(401)" in str(e)):
                            stop_error = e
                    progress("\r" + " " * 100 + "\r")
                    say(f"  [{done_n}/{len(to_ask)}] {g.display_name}: {verdict}")
                if stop_error:
                    break
                with lock:
                    now_checking = ", ".join(sorted(busy_names.values())[:4])
                if now_checking:
                    progress(f"\r  checking {done_n + 1}-{min(done_n + len(busy_names), len(to_ask))}"
                             f" of {len(to_ask)}: {now_checking[:90]}")
        finally:
            for fut in pending:
                fut.cancel()
            pool.shutdown(wait=False)
            progress("\r" + " " * 100 + "\r")
    for k in [k for k, v in known.items()   # forget mods long gone from the folder
              if not isinstance(v, dict) or now - float(v.get("checked") or 0) > CHECK_CACHE_MAX_AGE]:
        del known[k]
    save_json_file(STATE_PATH, state)
    if stop_error:
        return 1

    if not outdated:
        say("Everything is up to date.")
        return 0

    say(f"{len(outdated)} mod(s) have updates:")
    for u in outdated:
        g = u["group"]
        tag = "  [Vortex]" if g.vortex else ""
        say(f"  - {g.display_name}: {g.installed_version} -> {u['latest']}{tag}   ({g.page_url})")
    if args.check:
        return 0

    vortex_jobs = [u for u in outdated if u["group"].vortex]
    if vortex_jobs and args.vortex == "skip":
        say(f"\nLeaving {len(vortex_jobs)} Vortex mod(s) alone (--vortex skip).")
        outdated = [u for u in outdated if not u["group"].vortex]
        if not outdated:
            return 0
    if not args.yes and not ask_yes_no(f"\nUpdate {len(outdated)} mod(s) now?"):
        return 0

    # Decide files (may ask about mods with several main files)
    jobs = []
    for u in outdated:
        g = u["group"]
        if g.source == "github":
            if not u.get("url"):
                say(f"  ? {g.display_name}: the latest GitHub release has no .zip - update by hand: {g.page_url}")
                continue
            jobs.append(u)
            continue
        f = pick_main_file(g, u["files"], u["latest"], state, interactive=not args.yes)
        if not f:
            say(f"  ? {g.display_name}: couldn't tell which file to download - update by hand: {g.page_url}")
            continue
        u["file"] = f
        jobs.append(u)
    save_json_file(STATE_PATH, state)

    backup_root = mods_dir.parent / "ModBackups" / datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    results = {"ok": [], "fail": []}

    def do_install(u, archive: Path):
        g = u["group"]
        try:
            for line in install_archive(archive, g, backup_root, args.install_new_components):
                say(f"    {line}")
            entry = state.setdefault("mods", {}).setdefault(g.state_key, {})
            f = u.get("file") or {}
            entry.update({"file_id": f.get("file_id"), "file_name": f.get("file_name") or u.get("asset"),
                          "version": f.get("version") or u["latest"],
                          "installed": datetime.now().isoformat()})
            save_json_file(STATE_PATH, state)
            results["ok"].append(g.display_name)
        except PermissionError as e:
            say(f"    ! Permission denied ({e}). "
                + ("Try running as administrator." if platform.system() == "Windows"
                   else "Check that you can write to the Mods folder."))
            results["fail"].append(g.display_name)
        except Exception as e:  # noqa: BLE001
            say(f"    ! {e}")
            results["fail"].append(g.display_name)

    def download_and_install(u, url: str, file_name: str):
        g = u["group"]
        try:
            with tempfile.TemporaryDirectory(prefix="sdvdl_") as tmp:
                archive = Path(tmp) / (file_name or "download.zip")
                download_file(url, archive)
                do_install(u, archive)
        except Exception as e:  # noqa: BLE001 - one bad download must not stop the run
            say(f"    ! download failed: {e}")
            results["fail"].append(g.display_name)

    # GitHub mods download directly for everyone.
    nexus_jobs = []
    for u in jobs:
        g = u["group"]
        if g.source == "github":
            say(f"\n> {g.display_name} {u['latest']}  [{u['asset']}] (GitHub)")
            download_and_install(u, u["url"], u["asset"])
        else:
            nexus_jobs.append(u)

    if premium:
        for u in nexus_jobs:
            g, f = u["group"], u["file"]
            say(f"\n> {g.display_name} {u['latest']}  [{f.get('file_name')}]")
            try:
                links = client.download_links(g.nexus_id, f["file_id"])
                if not links:
                    raise NexusError("no download link returned")
            except NexusError as e:
                say(f"    ! {e}")
                results["fail"].append(g.display_name)
                continue
            download_and_install(u, links[0]["URI"], f.get("file_name") or f"{g.nexus_id}.zip")
    elif nexus_jobs:
        downloads = Path(args.downloads_dir or config.get("downloads_dir") or downloads_folder())
        use_nxm = bool(config.get("nxm_registered") and is_our_handler(read_nxm_handler()))
        if use_nxm:
            say("\nFree account: I'll open each mod's download page. Click 'Slow download' and each mod\n"
                "installs by itself. Press Ctrl+C to stop waiting.\n")
        else:
            say(f"\nFree account: I'll open each mod's download page. Click 'Manual download' and save to\n"
                f"{downloads}. I'll install each file as it arrives. Press Ctrl+C to stop waiting.\n"
                f"(Tip: run with --register-nxm once so the 'Mod Manager Download' button installs mods\n"
                f"directly, without saving to Downloads.)\n")
        pending = list(nexus_jobs)
        batch_size, opened = 5, set()
        try:
            while pending:
                if use_nxm:  # the nxm handler records each install in the state file
                    fresh = load_json_file(STATE_PATH, {}).get("mods", {})
                    for u in list(pending):
                        if fresh.get(u["group"].state_key, {}).get("file_id") == u["file"]["file_id"]:
                            say(f"> {u['group'].display_name} {u['latest']} installed")
                            results["ok"].append(u["group"].display_name)
                            pending.remove(u)
                    state = load_json_file(STATE_PATH, state)
                for u in list(pending):
                    found = find_in_downloads(downloads, u["file"].get("file_name"))
                    if found:
                        say(f"> {u['group'].display_name} {u['latest']}  [{found.name}]")
                        do_install(u, found)
                        pending.remove(u)
                waiting = sum(1 for u in pending if u["group"].key in opened)
                for u in pending:
                    if waiting >= batch_size:
                        break
                    if u["group"].key not in opened:
                        url = file_page_url(u["group"].nexus_id, u["file"]["file_id"])
                        webbrowser.open(url + ("&nmm=1" if use_nxm else ""))
                        opened.add(u["group"].key)
                        waiting += 1
                        time.sleep(0.5)
                if pending:
                    progress(f"\r  waiting for {len(pending)} download(s)...   ")
                    time.sleep(2)
            print()
        except KeyboardInterrupt:
            print()
            for u in pending:
                say(f"  - not updated: {u['group'].display_name} ({u['group'].page_url})")

    say(f"\nDone. Updated {len(results['ok'])}, failed {len(results['fail'])}.")
    vortex_done = [u["group"].display_name for u in vortex_jobs if u["group"].display_name in results["ok"]]
    if vortex_done:
        say(f"({len(vortex_done)} of these came from Vortex. If Vortex later says files changed outside it, "
            f"choose to keep the changes.)")
    if results["ok"]:
        say(f"Old versions backed up in: {backup_root}")
    for name in results["fail"]:
        say(f"  failed: {name}")
    say(f"(This output is saved in {LOG_PATH} - send that file along if you report a problem.)")
    return 0 if not results["fail"] else 2


if __name__ == "__main__":
    try:
        code = main()
    except KeyboardInterrupt:
        code = 130
    except Exception as e:  # noqa: BLE001 - show the problem instead of a vanishing window
        import traceback
        traceback.print_exc(file=sys.stdout)
        say(f"\nSomething went wrong: {e}\nPlease send {LOG_PATH} to the mod author.")
        code = 1
    # A double-clicked .exe closes its window immediately; keep it open so people can read it.
    quiet = any(a in sys.argv for a in ("--nxm", "--register-nxm", "--unregister-nxm", "--no-pause"))
    if FROZEN and not quiet:
        try:
            input("\nPress Enter to close...")
        except EOFError:
            pass
    sys.exit(code)

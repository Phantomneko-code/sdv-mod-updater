# Contributing

Thanks for helping. This is a desktop front end for the Stardew Valley Mod Updater engine — a real
window (WebView2), a local server, and an installer. Everything is plain Python and one HTML file; there
is no framework and no bundler to learn.

**The one rule that matters:** the engine is `sdv_mod_updater.py` at the repo root — one file, no second
copy. The app runs that same file from source and packs it into the exe for the installer, so what you test
is what ships. All the safety behaviour
people rely on — `ModBackups/<date-time>/` before each replaced mod, `config.json` preserved, mods without an
update key never touched, refusing to run while the game is open — comes from that script. If you think the
engine itself has a bug, fix it in the engine, not in the window around it.

---

## Get set up

You need:

- **Python 3.8 or newer** (3.15 is what this is developed on), with `python` on PATH
- **Windows 10/11** to build the Windows app by hand (WebView2 for the window, Inno Setup for the installer).
  The Linux and macOS builds are made by the GitHub workflow.
- **[Inno Setup 6](https://jrsoftware.org/isdl.php)** — only if you want to build the installer.

Then:

```
git clone https://github.com/Phantomneko-code/sdv-mod-updater.git
cd sdv-mod-updater
python -m pip install pywebview          # for the app window
cd app
```

You do **not** need PyInstaller to run or work on the app — only to build the exe.

## Run it while you work

```
python bridge.py                 # app in its own window at http://127.0.0.1:8765/
python bridge.py --browser       # same page in your normal browser (handy for dev tools)
python bridge.py --port 8811     # a different port
```

Run it **from `app/`**. The bridge finds `ui/index.html` there and `sdv_mod_updater.py` one level up; the
installed exe has both packed inside itself.

Edit `app/ui/index.html` and reload the window (Ctrl+R) — there is no build step for the UI.

## How the pieces fit

| Path | What it is |
|---|---|
| `app/launcher.py` | Entry point of the built exe. Holds `APP_NAME` and `APP_VERSION` — **the only copy of the version** |
| `app/bridge.py` | The local server: starts the engine, relays its output, answers the UI's API calls |
| `app/ui/index.html` | The whole UI: markup, styles and script in one file |
| `sdv_mod_updater.py` | The engine, at the repo root. The app runs this very file and packs it into the exe. **Do not edit** |
| `app/version_info.txt` | The exe's version block (Windows Properties → Details) |
| `app/installer/SDVModUpdater.iss` | Inno Setup script; `app/installer/app.ico` is the icon |
| `app/tools/` | The build's helpers: version bumping and the two test passes |

Data lives in one folder per machine: `%LOCALAPPDATA%\SDV Mod Updater` for the installed app, `app/` when run from source (`app/updater_config.json`, `app/updater_log.txt`, `app/app_settings.json`, `app/launch.log`). **Never commit
those** — they hold your Nexus API key.

**The local API is private to the app.** Every launch gets a random token; the window opens at
`/?t=<token>` and the page sends it as `X-SDV-Token` on every call. Requests carrying another site's
`Origin`, or without the token, get a 403. `/api/health` is the one open route, and it returns only
`{"ok": true}`. The token is written to `launch.log` for this launch only, which is how the tests reach
the API. Keep it that way: a browser or any other program on the machine must not be able to drive the app.

### How the engine runs: in the app, not beside it

The engine is a console script. It asks things like "paste your Nexus API key", "this mod has several
main files, which one?", "Vortex is running — continue?" — and under the app there is no console.

`App._run` runs the engine **in a thread of the app itself**, with `runpy`. Nothing is spawned. That is
deliberate, and it is the thing to keep: an earlier version re-launched the app's own exe as "python",
which (being a windowed GUI exe) opened a second, blank app window and produced no usable stdout — so the
engine's "N mod(s) have updates" never reached the page and the *Update now* button never appeared.

While the run is going, `bridge.py` swaps three things for the duration:

| What | Swapped for | Why |
|---|---|---|
| `sys.stdout`, `sys.stderr` | `_Sink` | every write becomes a log line as it is written |
| `sys.__stdout__` | the same `_Sink` | the engine builds its own tee around `sys.__stdout__` at start, so anything left there bypasses the log entirely |
| `sys.stdin`, `getpass.getpass` | `_Answers` | the engine's questions become prompts in the window; the answer comes back from the page |

`_Answers` is a small queue: `getpass` raises the question in the UI and waits for the answer, and
`readline()` (what `input()` uses) reads the same queue. Stop puts `None` in it, which ends the question
with end-of-input so the engine unwinds instead of being killed mid-copy.

If you touch that code path, test it with a mod that triggers a question, not just with `--check`. The API
key prompt is the easiest: delete `updater_config.json` (keep a copy of the key) and run a check.

### Fast checks

The engine keeps each mod's last answer from Nexus (page version and main/optional files) in
`updater_state.json` under `check_cache`. On the next check it asks Nexus's `mods/updated.json` once
for every mod that changed in the last day, week or month, and only asks again about those. Anything
older than 27 days is asked about anyway, since Nexus can't list changes further back than a month.
The mods it does ask about are checked `CHECK_WORKERS` (8) at a time. Network calls run on worker
threads; all printing happens on the main thread. To force a full fresh check, delete `check_cache`
from the state file.

### One copy at a time

`already_running()` takes a lock on `app.lock` in the settings folder for the life of the process. A
second launch writes "already running" to `launch.log` and exits, instead of starting a second app on
another port — which used to be how a check "went nowhere". Windows drops the lock when the process ends,
however it ends, so a crashed copy never locks the app out.

## Test it

Two passes, and the build runs both:

```
python app\tools\smoke_test.py app\dist\SDVModUpdater\SDVModUpdater.exe --expect-version X.Y.Z
python app\tools\install_test.py "app\dist\SDV Mod Updater Setup X.Y.Z.exe" --expect-version X.Y.Z
```

- **`smoke_test.py`** starts the exe, waits for it to answer, checks the version it reports (catching a
  stale bundle), the bundled engine and the UI, then starts a real check and confirms the engine is
  running and reporting progress. Then it closes the app.
  `--engine run` waits for a whole check to finish; `--engine skip` leaves the engine alone.
- **`install_test.py`** installs the Setup exe **for real** into a throwaway folder and checks the installed
  files, the exe's version and icon, the Setup exe's own version, the Start-menu shortcut, that the
  installed copy starts and runs the engine, and that the uninstaller cleans up. Your own install and
  settings are never touched.

Both exit non-zero on failure and print a `FAIL` line saying what went wrong. If you add behaviour, add a
check to one of them — a test that only restates the implementation is worse than none.

Things worth knowing when writing tests here:

- The app binds `127.0.0.1` on port 8765 by default, and takes a free port if it is busy. The tests pick
  a free port themselves so they never talk to a copy you have open.
- Only one copy runs at a time (`app.lock`), so close the app you are testing by hand before the tests run
  — otherwise the test's copy exits with "already running" and every check fails.
- `install_test.py` passes `/CURRENTUSER` to the Setup exe. Without it Inno Setup installs per machine,
  ignores `/DIR` and puts the app in your real `%LOCALAPPDATA%\Programs` — it did that once and it is not a
  mistake worth repeating. The test also uses a throwaway settings folder (`--smoke-data-dir`) so it never
  reads your Nexus key; pass it whenever you run the test by hand on your own machine.
- The installed app keeps settings in `%LOCALAPPDATA%`, so a test install can inherit a real Nexus key.

## Build a release

**Releases are built by the GitHub workflow**, not on your PC: publish a release named `vX.Y.Z` on the
Releases page (or push that tag) and `.github/workflows/build.yml` builds the Windows, Linux and macOS
versions, tests each one (the Windows installer is also installed into a throwaway folder and tested), and
attaches the installer, the AppImage and the .dmg to the release. It refuses a tag that does not match
`APP_VERSION`, and a failing test stops it before anything is published. Close a running copy of the app first.

To build by hand, from `app/`:

```
python tools\bump_version.py X.Y.Z      # or: patch | minor | major
python -m pip install pyinstaller pywebview
python -m PyInstaller --noconfirm --clean --onedir --windowed --name SDVModUpdater ^
    --icon installer\app.ico --version-file version_info.txt ^
    --add-data "ui;ui" --add-data "..\sdv_mod_updater.py;." ^
    --hidden-import webview --hidden-import webview.platforms.edgechromium ^
    --collect-all webview --collect-all clr_loader --collect-all pythonnet ^
    --distpath dist --workpath build --specpath build launcher.py
python tools\smoke_test.py dist\SDVModUpdater\SDVModUpdater.exe --expect-version X.Y.Z
"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" /DAppVersion=X.Y.Z installer\SDVModUpdater.iss
python tools\install_test.py "dist\SDV Mod Updater Setup X.Y.Z.exe" --expect-version X.Y.Z
```

Any failure means nothing in `dist\` is fit to ship.

`--windowed` is not a style choice: a console build shows a black window while the app runs, and the app
is a window, not a terminal. It keeps `launch.log` instead. Because there is no console, nothing the app
prints can be seen — `say()` in `bridge.py` writes both to the console (when there is one) and to
`launch.log`, so start-up lines and the per-launch URL are always readable there.

PyInstaller must run **after** `bump_version.py` (the exe's version block is read at build time) and the
Inno Setup compile must run after PyInstaller (it packages the `dist\SDVModUpdater` folder). Skipping one is how
you end up with a Setup exe from the previous version — the install test's `--expect-version` catches it.

**Never edit a version number by hand.** `tools/bump_version.py` writes `APP_VERSION` in `app/launcher.py` and
keeps `app/version_info.txt`, `app/installer/SDVModUpdater.iss` and the filename in `README.md` in step. If they
drift, the exe reports one version and the installer another, and the build's own test is what catches it.

## House style

- **Python**: standard library only. `app/bridge.py` must run with nothing installed; `pywebview` is the one
  dependency, and only the window needs it. Type hints where they help, `from __future__ import annotations`.
- **`sdv_mod_updater.py` is Chloe Fons' updater (MIT), with this project's changes** (faster checks,
  Vortex mods, Linux and macOS, from 1.1.9). Keep changes to it small and note them in CHANGELOG.md;
  anything about the window or the questions goes in `bridge.py`.
- **UI**: one self-contained `index.html` — no CDN, no framework, no external fonts. The palette is red,
  purple and black (`--red`, `--purple` at the top of the file); keep new UI on it.
- **Never** log, print or commit the API key. Config files are per-machine, not in the repo.
- Keep user-facing text plain and specific. If something fails, say what failed and what to do next.

## Sending a change

1. Fork, branch, make the change.
2. Run `python bridge.py` and try the thing you changed by hand.
3. Run the two tests; rebuild by hand (see *Build a release*) if you touched the build, the installer or packaging.
4. Open a pull request saying what changed, how you tested it, and what you could not test.

If you changed what users see, add a line to `README.md`. If you bumped the version, say so — the
maintainer may want to choose the number.

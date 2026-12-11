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
- **Windows 10/11** — the app is Windows-only: WebView2 for the window, Inno Setup for the installer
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

or double-click `app/Start SDV Mod Updater.bat`, which does the same thing.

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

### The hard part: the engine's console questions

The engine is a console script. It asks things like "paste your Nexus API key", "this mod has several
main files, which one?", "Vortex is running — continue?". Under the app there is no console to type into.

The bridge handles this by starting the engine through a tiny interpreter-level shim that patches
`sys.stderr.write`, `sys.__stderr__.write` and `getpass.getpass`, appending any prompt text to a temp
file. The bridge polls that file and raises the question in the UI; the answer goes back to the engine's
stdin. Screen scraping was tried first and does not work here — the engine's prompt never reaches stdout.

If you touch that code path, test it with a mod that triggers a question, not just with `--check`.

## Test it

Two passes, and the build runs both:

```
python app\tools\smoke_test.py app\dist\SDVModUpdater.exe --expect-version 1.1.1
python app\tools\install_test.py "app\dist\SDV Mod Updater Setup 1.1.1.exe" --expect-version 1.1.1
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

- The app binds `127.0.0.1` on port 8765 by default. If something is already there (an old copy, a
  leftover from a crashed run), a new instance quietly takes another port and you end up testing the old
  process. The tests pick a free port themselves for exactly this reason.
- A frozen exe leaves a child process holding the server; both tests `taskkill` the app by name in cleanup.
- The installed app keeps settings in `%LOCALAPPDATA%`, so a test install can inherit a real Nexus key.

## Build a release

**Releases are built by the GitHub workflow**, not on your PC: push a tag `v1.1.2` and
`.github/workflows/build.yml` builds the exe, tests it, builds the installer, installs it into a throwaway
folder, tests that, and attaches the Setup exe to a release. It refuses a tag that does not match
`APP_VERSION`, and a failing test stops it before anything is published. Close a running copy of the app first.

To build by hand, from `app/`:

```
python tools\bump_version.py 1.1.2      # or: patch | minor | major
python -m pip install pyinstaller pywebview
python -m PyInstaller --noconfirm --clean --onefile --console --name SDVModUpdater ^
    --icon installer\app.ico --version-file version_info.txt ^
    --add-data "ui;ui" --add-data "..\sdv_mod_updater.py;." ^
    --hidden-import webview --hidden-import webview.platforms.edgechromium ^
    --collect-all webview --collect-all clr_loader --collect-all pythonnet ^
    --distpath dist --workpath build --specpath build launcher.py
python tools\smoke_test.py dist\SDVModUpdater.exe --expect-version 1.1.2
"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" /DAppVersion=1.1.2 installer\SDVModUpdater.iss
python tools\install_test.py "dist\SDV Mod Updater Setup 1.1.2.exe" --expect-version 1.1.2
```

Any failure means nothing in `dist\` is fit to ship.

**Never edit a version number by hand.** `tools/bump_version.py` writes `APP_VERSION` in `app/launcher.py` and
keeps `app/version_info.txt`, `app/installer/SDVModUpdater.iss` and the filename in `README.md` in step. If they
drift, the exe reports one version and the installer another, and the build's own test is what catches it.

## House style

- **Python**: standard library only. `app/bridge.py` must run with nothing installed; `pywebview` is the one
  dependency, and only the window needs it. Type hints where they help, `from __future__ import annotations`.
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

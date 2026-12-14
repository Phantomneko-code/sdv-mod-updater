# Stardew Valley Mod Updater

Updates all your Stardew Valley mods from Nexus Mods (and GitHub) in one go, the same updates SMAPI tells you about.

**Download:** [Stardew Valley Mod Auto Updater on Nexus Mods](https://www.nexusmods.com/stardewvalley/mods/56455)
or from the [latest GitHub release](https://github.com/Phantomneko-code/sdv-mod-updater/releases/latest) — same installer, no Nexus account needed to download it.

## Install
1. Download **SDV Mod Updater Setup 1.2.1.exe** from either link above and run it.
   - The installer isn't digitally signed yet, so Windows SmartScreen may show "Windows protected your PC". If you'd rather not run an unsigned .exe, use the Python version instead: it's one readable file, [`sdv_mod_updater.py`](sdv_mod_updater.py), and does exactly the same thing.
   - No admin rights and no Python needed.
2. Close Stardew Valley, then open **Update Stardew Valley Mods** (desktop or Start menu).
3. The first time, it opens the Nexus page with your **Personal API Key** (bottom of the page). Copy it and paste it into the updater window with Ctrl+V or a right-click, then press Enter. You only do this once.

It finds your game automatically (Steam, GOG or Xbox). If it can't, it asks you to paste the path to your Mods folder.

### Linux and macOS
- **Linux:** download **SDV-Mod-Updater-1.2.0-x86_64.AppImage** from the GitHub release, make it executable (right-click > Properties > *Allow executing file as program*, or `chmod +x`), and double-click it. The app opens in your web browser; use its **Quit** button when you're done. It finds Steam (including Flatpak and Snap Steam) and GOG installs. For .7z/.rar mods, install 7-Zip or unar (`sudo apt install 7zip`).
- **macOS (Apple Silicon, M1 and newer):** open **SDV-Mod-Updater-1.2.0-macOS.dmg** and drag the app into Applications. It isn't notarized yet, so the first time, right-click it and choose **Open**. For .7z/.rar mods, `brew install sevenzip`. On macOS, free Nexus accounts use the Downloads-folder mode (Mod Manager Download links aren't supported there yet).

## Using it
- **Nexus Premium:** everything downloads and installs by itself.
- **Free Nexus account:** Nexus requires one click on their site per download. The updater opens each mod's download page (5 at a time). Click the download button and the updater installs the mod by itself.
- **Check Stardew Valley Mods (no changes)** in the Start menu only lists what's outdated.

## Is it safe?
- Old versions are moved to a `ModBackups` folder next to your Mods folder. To undo an update, copy the old folder back.
- Your mod settings (`config.json`) are kept.
- Mods without a Nexus or GitHub update key (like your own mods) are never touched.
- It won't run while the game is open.

## Vortex users
Mods installed through Vortex are marked `[Vortex]` and are updated like any other mod. Vortex will later say files were changed outside Vortex: keep the changes.

During setup you can choose to let the updater handle Nexus **Mod Manager Download** buttons. If you use Vortex, leave that unticked, otherwise those buttons stop opening Vortex.

## Something went wrong?
Open **Updater log and settings folder** from the Start menu and send `updater_log.txt` to the mod author. It contains your mod list and what happened, but never your API key.

---

## Running the Python script directly
If you have Python 3.8+, you can skip the installer entirely. Put `sdv_mod_updater.py` in a folder and run it:

```
python sdv_mod_updater.py            # asks before it changes anything
python sdv_mod_updater.py --check    # only list what is outdated
```

Settings and the log then live next to the script. This is the updater by Chloe Fons (with this project's
changes, see below), and it does exactly what the app does — the app is a window around this same file.

Options (add after the command, e.g. `python sdv_mod_updater.py --check`):

| Option | What it does |
|---|---|
| `--check` | only list outdated mods |
| `--yes` | update everything without asking |
| `--only 1915` / `--only "lookup"` | only that Nexus ID or name (can be repeated) |
| `--mods-dir "D:\...\Mods"` | use a different Mods folder |
| `--vortex skip` | leave Vortex-installed mods alone for this run (by default they're updated like any other) |
| `--register-nxm` / `--unregister-nxm` | take over / give back the Mod Manager Download button |
| `--install-new-components` | also install extra parts that come in an update's download |
| `--reset-key` | enter a new API key |

## Desktop app (this is what the installer ships)

`app/` is the window the installer puts on your PC: the same engine, in a real window instead of a
console, with a one-click build and two test passes. It is plain Python plus one HTML file — no framework.

```
app\bridge.py          local server: runs the engine in a thread, turns its output into the log and
                       its questions (API key, multi-file mods, Vortex) into prompts in the window
app\ui\index.html      the whole UI in one file
app\launcher.py        entry point of the built exe; the only copy of the app's version
app\tools\             version bumping and the two test passes
app\installer\         Inno Setup script and icon
```

The engine is `sdv_mod_updater.py` at the repo root: the app runs that one file, and packs it into the exe,
so there is only ever one copy. The app needs no Python on the machine it is installed on.

Run it from source:

```
python -m pip install pywebview
cd app
python bridge.py                 # own window;  --browser opens it in your browser instead
```

To make a release, publish a release named `vX.Y.Z` on GitHub's **Releases** page (or push that tag). GitHub builds the Windows, Linux and macOS versions, tests them, and attaches the Windows installer, the AppImage and the .dmg to the release.
The Windows build is also installed into a throwaway folder and tested there. A failing test stops it
before anything is published. To build by hand, see
[CONTRIBUTING.md](CONTRIBUTING.md#build-a-release).

Only one copy of the app runs at a time: a second launch says "already running" in `launch.log` and leaves
the first window alone.

Checks are fast. After the first check, the updater asks Nexus once which mods changed and only
re-checks those, 8 at a time. The log lists every mod as it's checked. To force a full fresh check,
delete `check_cache` from `updater_state.json`.

See [CONTRIBUTING.md](CONTRIBUTING.md) for the architecture, how the engine's questions reach the window,
and what the two test passes check.

## Building the installer (for the author)
**Releases are built by GitHub Actions.** Bump the version, then publish a release named `vX.Y.Z` on GitHub's **Releases** page (or push that tag). GitHub builds the Windows, Linux and macOS versions, tests them, and attaches the Windows installer, the AppImage and the .dmg to the release. To build locally instead, see *Build a release* in [CONTRIBUTING.md](CONTRIBUTING.md#build-a-release).

To release a new version, bump it with `python app\tools\bump_version.py X.Y.Z` (or `patch`, `minor`, `major`) — never by hand, it keeps `APP_VERSION`, the exe's version block, the installer and this README in step.

**Running the Setup exe over an existing install updates it in place.** Same folder, same shortcuts, and
your API key, Mods folder and settings are left alone. It can run with the app open: it closes it for the
file swap and starts it again.

## Picking this up

Read [CONTRIBUTING.md](CONTRIBUTING.md) first — it has the architecture, the two test passes and the build.
Then these four things, because each of them cost real time to find:

1. **The engine runs inside the app.** Do not "fix" it by launching it as a child process. A windowed exe
   re-launched as `python` opens a second, blank window and returns no output, which silently breaks the
   Update button. `App._run` in `app/bridge.py` explains it where it happens.
2. **`sdv_mod_updater.py` is Chloe Fons' updater (MIT), with this project's changes.** From 1.1.9 it has
   faster checks (it asks Nexus which mods changed and checks the rest in parallel), updates Vortex mods,
   and supports Linux and macOS. Keep changes to it small and noted in CHANGELOG.md; the question handling
   and everything about the window live in `bridge.py`.
3. **`--windowed` and `/CURRENTUSER` are load-bearing.** Without the first there is a console window; without
   the second the installer tests install into your real `%LOCALAPPDATA%\Programs`.
4. **Versions come from `app/tools/bump_version.py`, never by hand.** It rewrites `launcher.py`,
   `version_info.txt`, the installer and this README together, and CI refuses a tag that disagrees with it.

Where it stands: 1.2.1 is released for Windows, Linux and macOS, every build is tested by GitHub, and the
Windows installer upgrades an existing install in place.

## Credits

The updater itself is [`sdv_mod_updater.py`](sdv_mod_updater.py) by **Chloe Fons** — the mod that has been
on Nexus since the start — with changes made for this app (see CHANGELOG.md). This repository is the desktop
app around it.

## License
MIT. See [LICENSE](LICENSE).

# Stardew Valley Mod Updater

Updates all your Stardew Valley mods from Nexus Mods (and GitHub) in one go, the same updates SMAPI tells you about.

**Download:** [Stardew Valley Mod Auto Updater on Nexus Mods](https://www.nexusmods.com/stardewvalley/mods/56455)
or from the [latest GitHub release](https://github.com/Phantomneko-code/sdv-mod-updater/releases/latest) — same installer, no Nexus account needed to download it.

## Install
1. Download **SDV Mod Updater Setup 1.1.2.exe** from either link above and run it.
   - The installer isn't digitally signed yet, so Windows SmartScreen may show "Windows protected your PC". If you'd rather not run an unsigned .exe, use the Python version instead: it's one readable file, [`sdv_mod_updater.py`](sdv_mod_updater.py), and does exactly the same thing.
   - No admin rights and no Python needed.
2. Close Stardew Valley, then open **Update Stardew Valley Mods** (desktop or Start menu).
3. The first time, it opens the Nexus page with your **Personal API Key** (bottom of the page). Copy it and paste it into the updater window with Ctrl+V or a right-click, then press Enter. You only do this once.

It finds your game automatically (Steam, GOG or Xbox). If it can't, it asks you to paste the path to your Mods folder.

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
Mods installed through Vortex are marked `[Vortex]`. The first time, the updater asks whether to update them too or leave them to Vortex, and remembers your answer. If you let it update them, Vortex will later say files were changed outside Vortex: keep the changes.

During setup you can choose to let the updater handle Nexus **Mod Manager Download** buttons. If you use Vortex, leave that unticked, otherwise those buttons stop opening Vortex.

## Something went wrong?
Open **Updater log and settings folder** from the Start menu and send `updater_log.txt` to the mod author. It contains your mod list and what happened, but never your API key.

---

## Running the Python script directly
If you have Python 3.8+, you can skip the installer: put `sdv_mod_updater.py` and `Update Mods.bat` in a folder and double-click `Update Mods.bat`. Settings and the log then live next to the script.

Options (add after the command, e.g. `Update Mods.bat --check`):

| Option | What it does |
|---|---|
| `--check` | only list outdated mods |
| `--yes` | update everything without asking |
| `--only 1915` / `--only "lookup"` | only that Nexus ID or name (can be repeated) |
| `--mods-dir "D:\...\Mods"` | use a different Mods folder |
| `--vortex update` / `--vortex skip` | change what happens to Vortex-installed mods |
| `--register-nxm` / `--unregister-nxm` | take over / give back the Mod Manager Download button |
| `--install-new-components` | also install extra parts that come in an update's download |
| `--reset-key` | enter a new API key |

## Desktop app (this is what the installer ships)

`app/` is the window the installer puts on your PC: the same engine, in a real window instead of a
console, with a one-click build and two test passes. It is plain Python plus one HTML file — no framework.

```
app\bridge.py          local server: runs the engine, relays its output, turns its console
                       questions (API key, multi-file mods, Vortex) into prompts in the window
app\ui\index.html      the whole UI in one file
app\launcher.py        entry point of the built exe; the only copy of the app's version
app\python\            the engine copy the app bundles (same script, plus SDV_DATA_DIR so the
                       app and the engine share one settings folder)
app\tools\             version bumping and the two test passes
app\installer\         Inno Setup script and icon
```

Run it from source:

```
python -m pip install pywebview
cd app
python bridge.py                 # own window;  --browser opens it in your browser instead
```

Build a release (bumps the version, builds the exe, tests it, builds the installer, installs it into a
throwaway folder, tests that, uninstalls it — any failure stops the build):

```
cd app
build_installer.bat              # patch bump;  minor | major | 2.3.1 | same also work
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for the architecture, how the console-question bridge works, and
what the two test passes check.

## Building the installer (for the author)
**On your PC:** double-click `build_installer.bat`. It sets up its own Python 3.12 build environment and Inno Setup if needed (your normal Python is untouched), then puts `SDV Mod Updater Setup <version>.exe` in the `dist` folder.

To release a new version, change `APP_VERSION` near the top of `sdv_mod_updater.py` first.

## License
MIT. See [LICENSE](LICENSE).

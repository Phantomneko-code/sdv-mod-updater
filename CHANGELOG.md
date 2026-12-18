# Changelog

## App 1.2.2 (updater engine 1.2.4)

- Fixed "certificate has expired" network errors on some Windows 10 PCs. The app now ships its own up-to-date list of trusted certificates instead of relying only on Windows' list, which can be out of date.

## App 1.2.1 (updater engine 1.2.3)

- The Windows app is now installed as a folder of files instead of one self-unpacking .exe. Antivirus tools flagged the old build as a virus (a false positive); this build gives them far less reason to. It also starts faster.

## App 1.2.0 (updater engine 1.2.3)

**Now for Linux and macOS**
- **Linux:** one AppImage file, nothing to install. The app opens in your web browser and has a Quit button. It finds Steam (including Flatpak and Snap Steam) and GOG installs. Mod Manager Download links work too, and "Give it back" hands them back to whatever had them before.
- **macOS (Apple Silicon):** a .dmg with the app in its own window. Free Nexus accounts use the Downloads-folder mode there.
- Settings live in each system's usual place: `%LOCALAPPDATA%` on Windows (unchanged), `~/Library/Application Support` on macOS, and `~/.local/share` on Linux.
- Linux finds your real Downloads folder, even when it has a translated name.
- If the app's window can't open, it now carries on in the browser instead of closing.
- Every release is built and tested on all three systems before it's published.

## App 1.1.9 (updater engine 1.2.2)

**Faster, and you can see what it's doing**
- Checking for updates is much faster. After the first check, the updater asks Nexus once which mods have changed and only re-checks those. A check that used to make about 440 requests now usually makes a handful.
- The mods it does have to ask about are checked 8 at a time instead of one by one.
- The log lists every mod as it's checked ("[12/220] Content Patcher: up to date"), and a live line shows which mods are being checked right now.
- Reading the Mods folder is faster: manifests are read in parallel, and plain ones skip the slow comment clean-up.

**Vortex**
- Mods installed through Vortex are now updated like any other mod. There's no question and no "update them in Vortex" message. If Vortex later says files were changed outside it, choose to keep the changes. (From the command line, `--vortex skip` still leaves them alone for one run.)

**Fixes**
- "Mod Manager Download" links now install. Before, a click started the app again and again in a loop instead of installing. Now the link goes to the open window, or opens it, and installs there. While an update is waiting for downloads, links install alongside it.
- The app never sits waiting on a question it isn't showing. Every question the updater asks (Mods folder, which file, close the game, and so on) now appears in the window with a box to answer it.
- Stop really stops the run, at a safe point and never half-way through swapping a mod's folder. The app shows "Stopping…" until it has finished.
- The API key prompt has a text box again.
- Running from source, the window and the updater now share one settings file. Before, they used two different files.
- The Nexus answer cache actually works now. It was switched off by mistake. It never keeps download links or the account check.
- The question box no longer clears what you're typing every second.
- Uninstalling removes the "Mod Manager Download" link if it points at this app.
- Opening another copy of the app brings the existing window forward.
- "Open backups" only opens a folder the run actually made.
- Removed a leftover path to an old tool folder from the key import.

**Groundwork for Linux and Mac (engine)**
- Finds the Mods folder in every Steam library on all three systems, including Flatpak and Snap Steam on Linux and GOG on Mac.
- Detects whether the game is running on Linux and Mac.
- Unpacks .7z and .rar files with 7-Zip, unrar, unar or bsdtar on Linux and Mac.
- Opening folders works on Linux and Mac.
- No console windows flash up while checking for the game or unpacking archives.

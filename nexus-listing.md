# Nexus listing — SDV Mod Updater (mods/56455)

Everything below is written for the **1.1.4** upload. Copy each block into its Nexus field.

---

## SUMMARY (the one-liner under the title)

> A desktop app that keeps your Stardew Valley mods up to date. One click to check, one click to update — no batch files, no console windows.

---

## DESCRIPTION

> Paste this into the Description tab. Nexus strips most formatting, so it is written to read
> cleanly as plain text; the short lines are deliberate.

**SDV Mod Updater is a desktop app that keeps your Stardew Valley mods up to date.**

It checks every mod in your Mods folder against Nexus Mods and SMAPI, tells you which ones have updates, and updates the ones you pick. It opens in its own window — no console, no batch files, no copy-pasting API keys into a terminal.

This app is built on top of **sdv_mod_updater** by **Chloe Fons**, which does the actual updating. All credit for the update engine goes to them. This project wraps it in a proper app and keeps it working.

—


**WHAT IT DOES**

• **Check or update, one click.** Scan your whole Mods folder and see exactly what is out of date, with the current and new version for each mod.
• **Only the mods you choose.** Review the list before anything is touched. Cancel at any point and the update stops.
• **Nexus API key handled for you.** Paste your key once, on the app's own setup screen. It is stored on your PC and never leaves it.
• **Remembers your answers.** Mods with several files, or ones installed through Vortex, are remembered so you are not asked twice.
• **A real log.** Everything the updater does is written down, in a log you can open from the app.
• **Its own window.** The app runs in a native window — it does not take over your browser.

**REQUIREMENTS**

• Windows 10 or 11 (64-bit)
• Stardew Valley with **SMAPI** installed
• A free **Nexus Mods account** and an API key — [how to find yours](https://help.nexusmods.com/article/114-how-do-i-find-my-api-key)

**INSTALLING**

1. Download **SDV Mod Updater Setup 1.1.4.exe** and run it.
2. It installs for your user only — **no administrator rights needed**.
3. Launch it from the Start menu. The first time, it asks for your Nexus API key.

Windows SmartScreen may warn you that the app is unsigned. That is expected for a free app with no code-signing certificate: choose **More info → Run anyway**.

**YOUR MODS ARE SAFE**

• The app updates the mods you select, and nothing else.
• It never deletes mods you already have — a mod that is no longer on Nexus is reported, not removed.
• Close Stardew Valley before updating. The app will tell you if the game is running.
• Your settings and log live in `%LOCALAPPDATA%\SDV Mod Updater`, so you can back them up or remove them at any time.

**UNINSTALLING**

Use **Settings → Apps → SDV Mod Updater → Uninstall**, or the Start menu folder. Your mods and your saved games are not touched. The settings folder above can be deleted afterwards if you want a clean removal.

**TROUBLESHOOTING**

• **"It says my Mods folder is missing."** Point it at the right place: usually `C:\Program Files (x86)\Steam\steamapps\common\Stardew Valley\Mods`. The app asks you to confirm this once.
• **"My API key is not accepted."** Keys are long and easy to truncate when copied. Copy it again from the Nexus site and paste it in full.
• **"A mod did not update."** Some mods have several files, or are maintained outside Nexus. The app lists what it could not do rather than guessing.
• **Something else?** Post in the **Posts** tab with your log (`Updater log and settings folder` in the Start menu) and I will look.

**SOURCE CODE AND ISSUES**

The app is open source: [github.com/Phantomneko-code/sdv-mod-updater](https://github.com/Phantomneko-code/sdv-mod-updater). Bugs and suggestions are welcome there as issues.

---

## CHANGELOG

Nexus shows the newest version first. Paste each version as its own entry.

**1.1.4**

• The app now always opens in its own window. In 1.1.3 it could fall back to a browser tab, and close itself when it did.
• Closing the window now quits the app cleanly, local server and all.
• No changes to how mods are updated.

**1.1.3**

• **Security:** the app's local service now only answers the app itself. A page open in your browser can no longer drive the updater.
• Every launch gets its own key, and the app writes it to a log that is cleared of meaning the moment the app closes.

**1.1.2**

• Fixed the app reading a Nexus API key from the machine during automated builds. The app is unchanged for you.

**1.1.1**

• First public build of the desktop app: check, review and update your mods from one window.

---

## BEFORE YOU PUBLISH (not part of the description)

- [ ] Upload **SDV Mod Updater Setup 1.1.4.exe** (in `app/dist/`). Nexus renames it with dots — that is fine.
- [ ] Set the file's version to **1.1.4** on the upload form.
- [ ] Mirror to the GitHub release if you want a second download link: `v1.1.4` on GitHub has the same installer.
- [ ] Keep the old file listed until you have confirmed the new one installs and launches.

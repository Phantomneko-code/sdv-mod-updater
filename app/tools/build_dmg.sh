#!/usr/bin/env bash
# Put the macOS app in a .dmg with the usual "drag to Applications" shortcut.
#   bash tools/build_dmg.sh 1.2.0      (run in app/, after PyInstaller made "dist/SDV Mod Updater.app")
set -euo pipefail
VERSION="$1"
STAGE=build/dmg
rm -rf "$STAGE"
mkdir -p "$STAGE"
cp -R "dist/SDV Mod Updater.app" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
hdiutil create -volname "SDV Mod Updater $VERSION" -srcfolder "$STAGE" -ov -format UDZO \
  "dist/SDV-Mod-Updater-$VERSION-macOS.dmg"
echo "Built dist/SDV-Mod-Updater-$VERSION-macOS.dmg"

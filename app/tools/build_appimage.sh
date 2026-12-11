#!/usr/bin/env bash
# Wrap the Linux build in a single AppImage file.
#   bash tools/build_appimage.sh 1.2.0      (run in app/, after PyInstaller made dist/SDVModUpdater/)
set -euo pipefail
VERSION="$1"
APPDIR=build/AppDir
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin"
cp -a dist/SDVModUpdater "$APPDIR/usr/bin/"

# Icon: the largest picture in the Windows icon.
python3 -c "from PIL import Image; Image.open('installer/app.ico').save('$APPDIR/sdv-mod-updater.png')"
ln -sf sdv-mod-updater.png "$APPDIR/.DirIcon"

cat > "$APPDIR/sdv-mod-updater.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=SDV Mod Updater
Comment=Update your Stardew Valley mods from Nexus Mods and GitHub
Exec=SDVModUpdater
Icon=sdv-mod-updater
Categories=Game;Utility;
Terminal=false
DESKTOP

cat > "$APPDIR/AppRun" <<'APPRUN'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/bin/SDVModUpdater/SDVModUpdater" "$@"
APPRUN
chmod +x "$APPDIR/AppRun"

TOOL=build/appimagetool
if [ ! -x "$TOOL" ]; then
  curl -fsSL -o "$TOOL" \
    https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
  chmod +x "$TOOL"
fi
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$TOOL" --no-appstream "$APPDIR" \
  "dist/SDV-Mod-Updater-$VERSION-x86_64.AppImage"
echo "Built dist/SDV-Mod-Updater-$VERSION-x86_64.AppImage"

#!/bin/bash
# Monta o AppImage a partir de AppDir (Python portátil + PySide6 já preparados em build/AppDir).
set -e
SRC="$(cd "$(dirname "$0")/.." && pwd)"
B=/home/claude/build
A=$B/AppDir
rm -rf "$A/usr/share/netscope"
mkdir -p "$A/usr/share/netscope" "$A/usr/share/applications" "$A/usr/share/icons/hicolor/256x256/apps"
cp -r "$SRC/netscope" "$SRC/scopekit" "$SRC/data" "$SRC/run.py" "$A/usr/share/netscope/"
find "$A/usr/share/netscope" -name __pycache__ -type d -prune -exec rm -rf {} +
rm -f "$A/usr/share/netscope/netscope/shots.py"
cp "$SRC/packaging/AppRun" "$A/AppRun"; chmod +x "$A/AppRun"
cp "$SRC/packaging/netscope.desktop" "$A/netscope.desktop"
cp "$SRC/packaging/netscope.desktop" "$A/usr/share/applications/"
cp "$SRC/packaging/netscope.png" "$A/netscope.png"
cp "$SRC/packaging/netscope.png" "$A/usr/share/icons/hicolor/256x256/apps/"
ln -sf netscope.png "$A/.DirIcon"
cd $B
VER=$(python3 -c "import sys;sys.path.insert(0,'$SRC');import netscope;print(netscope.VERSION)")
OUT="$B/NetScope-$VER-x86_64.AppImage"
# AppImage tipo 2 = runtime oficial (AppImage/type2-runtime) + imagem squashfs do AppDir
rm -f "$B/app.squashfs" "$OUT"
mksquashfs "$A" "$B/app.squashfs" -root-owned -noappend -comp zstd -Xcompression-level 19 -b 1M -quiet
cat "$B/runtime-x86_64" "$B/app.squashfs" > "$OUT"
chmod +x "$OUT"
rm -f "$B/app.squashfs"
ls -la "$OUT"

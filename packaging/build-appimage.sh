#!/bin/bash
# Monta o AppImage do NetScope do zero: Python portátil (python-build-standalone) + PySide6 Essentials
# enxuto + código do app, empacotados com o runtime oficial do AppImage (type2-runtime).
#
# Uso:  packaging/build-appimage.sh [pasta-de-saida]
# Precisa de: curl, tar, mksquashfs (squashfs-tools), python3 e as bibliotecas xcb do sistema
# (Debian/Ubuntu: libxcb-cursor0 libxcb-image0 libxcb-render-util0 libxcb-util1).
# No GitHub Actions o workflow .github/workflows/release.yml roda este script a cada tag vX.Y.Z.
set -euo pipefail

SRC="$(cd "$(dirname "$0")/.." && pwd)"
OUTDIR="$(mkdir -p "${1:-$SRC/dist}" && cd "${1:-$SRC/dist}" && pwd)"
B="${BUILD_DIR:-$SRC/build}"
A="$B/AppDir"
PY_SERIES="${PY_SERIES:-3.12}"
PYSIDE_VERSION="${PYSIDE_VERSION:-}"
ARCH=x86_64
VER=$(python3 -c "import re,sys;print(re.search(r'VERSION = \"([^\"]+)\"', open(sys.argv[1]).read()).group(1))" "$SRC/netscope/__init__.py")
OUT="$OUTDIR/NetScope-$VER-$ARCH.AppImage"
CURL=(curl -fL --retry 4 --retry-delay 3 -sS)
GH_HEADERS=()
[ -n "${GITHUB_TOKEN:-}" ] && GH_HEADERS=(-H "Authorization: Bearer $GITHUB_TOKEN")

mkdir -p "$B/cache"
echo "==> NetScope $VER"

# ---------------------------------------------------------------- Python portátil
# AppDir de uma build anterior já vem enxugado (sem pip): se faltar algum módulo Qt, recomeça do zero
if [ -x "$A/usr/python3/bin/python3" ] && ! "$A/usr/python3/bin/python3" -c "import PySide6.QtWidgets, PySide6.QtDBus" 2>/dev/null; then
  rm -rf "$A"
fi
if [ ! -x "$A/usr/python3/bin/python3" ]; then
  rm -rf "$A"
  mkdir -p "$A/usr"
  tarball=$(ls "$B"/cache/cpython-"$PY_SERIES".*-install_only_stripped.tar.gz 2>/dev/null | head -1 || true)
  if [ -z "$tarball" ]; then
    echo "==> Procurando o Python $PY_SERIES portátil (python-build-standalone)"
    PAT="cpython-${PY_SERIES//./\\.}\\.[0-9]+(\\+|%2B)[0-9]+-$ARCH-unknown-linux-gnu-install_only_stripped\\.tar\\.gz"
    url=$("${CURL[@]}" "${GH_HEADERS[@]}" https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest |
      grep -oE "https://[^\"]*/$PAT" | head -1 || true)
    if [ -z "$url" ]; then  # sem acesso à API: lista os anexos pela página do lançamento
      tag=$(curl -fsSLI -o /dev/null -w '%{url_effective}' https://github.com/astral-sh/python-build-standalone/releases/latest || true)
      tag=${tag##*/}
      name=$("${CURL[@]}" "https://github.com/astral-sh/python-build-standalone/releases/expanded_assets/$tag" |
        grep -oE "$PAT" | head -1 || true)
      [ -n "$name" ] && url="https://github.com/astral-sh/python-build-standalone/releases/download/$tag/$name"
    fi
    if [ -z "$url" ]; then  # sem API nem página: última tag pelo git e a versão exata pelo downloads.json
      tag=$(git ls-remote --tags https://github.com/astral-sh/python-build-standalone 2>/dev/null |
        grep -oE 'refs/tags/[0-9]{8}$' | sort | tail -1 | cut -d/ -f3 || true)
      ver=$("${CURL[@]}" "https://raw.githubusercontent.com/astral-sh/python-build-standalone/$tag/pythonbuild/downloads.json" |
        python3 -c "import json,sys;print(json.load(sys.stdin)['cpython-$PY_SERIES']['version'])" 2>/dev/null || true)
      [ -n "$tag" ] && [ -n "$ver" ] && url="https://github.com/astral-sh/python-build-standalone/releases/download/$tag/cpython-$ver%2B$tag-$ARCH-unknown-linux-gnu-install_only_stripped.tar.gz"
    fi
    [ -n "$url" ] || { echo "Python $PY_SERIES não encontrado"; exit 1; }
    tarball="$B/cache/$(basename "$url" | sed 's/%2B/+/g')"
    "${CURL[@]}" -o "$tarball" "$url"
  fi
  echo "==> Extraindo $(basename "$tarball")"
  tar -xzf "$tarball" -C "$A/usr"
  mv "$A/usr/python" "$A/usr/python3"
fi
PY="$A/usr/python3/bin/python3"
PYLIB=$(ls -d "$A"/usr/python3/lib/python3.*/ | head -1)

# ---------------------------------------------------------------- PySide6
if ! "$PY" -c "import PySide6.QtWidgets, PySide6.QtDBus" 2>/dev/null; then
  echo "==> Instalando PySide6 Essentials ${PYSIDE_VERSION:-(última)}"
  "$PY" -m pip install --quiet --no-compile --disable-pip-version-check "pyside6-essentials${PYSIDE_VERSION:+==$PYSIDE_VERSION}"
fi

# ---------------------------------------------------------------- enxugar
echo "==> Removendo o que o app não usa"
SP="$PYLIB/site-packages"
QT="$SP/PySide6/Qt"
( cd "$PYLIB" && rm -rf idlelib tkinter turtledemo test unittest/test lib2to3 ensurepip pydoc_data \
    config-3.* __phello__ lib-dynload/_tkinter* lib-dynload/_test* lib-dynload/xxlimited* )
rm -rf "$A"/usr/python3/include "$A"/usr/python3/share "$A"/usr/python3/lib/pkgconfig "$A"/usr/python3/lib/tcl* \
       "$A"/usr/python3/lib/tk* "$A"/usr/python3/lib/itcl* "$A"/usr/python3/lib/thread*
rm -f "$A"/usr/python3/bin/{2to3*,idle3*,pydoc3*,python3*-config,pip*}
rm -rf "$SP"/pip "$SP"/pip-* "$SP"/setuptools* "$SP"/_distutils_hack "$SP"/distutils-precedence.pth
# só os módulos Qt usados (Core, Gui, Widgets, DBus) e as bibliotecas de que dependem
( cd "$SP/PySide6" && for f in *.abi3.so *.pyi; do
    case "$f" in QtCore.*|QtGui.*|QtWidgets.*|QtDBus.*) ;; *) rm -f "$f";; esac; done
  rm -rf assistant designer linguist lrelease lupdate qmlls qmlformat qmllint qmlimportscanner qmltyperegistrar \
         uic rcc balsam* svgtoqml *.exe include typesystems glue scripts examples Qt/qml Qt/metatypes Qt/libexec \
         Qt/resources/qtwebengine* )
KEEP_LIBS="Core DBus Gui OpenGL Svg WaylandClient Widgets WlShellIntegration XcbQpa"
for f in "$QT"/lib/libQt6*.so*; do
  n=$(basename "$f" | sed -E 's/^libQt6([A-Za-z]+)\.so.*/\1/')
  case " $KEEP_LIBS " in *" $n "*) ;; *) rm -f "$f";; esac
done
( cd "$QT/plugins" && for d in *; do
    case "$d" in iconengines|imageformats|platforminputcontexts|platforms|platformthemes|wayland-*|xcbglintegrations) ;;
      *) rm -rf "$d";; esac; done
  rm -f platforms/libqvnc* platforms/libqlinuxfb* platforms/libqeglfs* platforms/libqvkkhrdisplay* platforms/libqminimalegl*
  find platformthemes -type f ! -name 'libqxdgdesktopportal.so' -delete 2>/dev/null || true
  rm -f imageformats/libqpdf* )
find "$QT/translations" -type f ! -name 'qt_pt_BR.qm' ! -name 'qtbase_pt_BR.qm' ! -name 'qt_pt_PT.qm' -delete 2>/dev/null || true
find "$A/usr/python3" -name __pycache__ -type d -prune -exec rm -rf {} +

# ---------------------------------------------------------------- bibliotecas xcb que nem toda distro traz
mkdir -p "$A/usr/lib"
for lib in libxcb-cursor.so.0 libxcb-image.so.0 libxcb-render-util.so.0 libxcb-util.so.1; do
  p=$(ldconfig -p | awk -v l="$lib" '$1==l && /x86-64/ {print $NF; exit}')
  if [ -n "$p" ]; then cp -L "$p" "$A/usr/lib/$lib"; else echo "aviso: $lib não encontrada no sistema"; fi
done

# ---------------------------------------------------------------- app
echo "==> Copiando o NetScope"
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

# teste rápido: o Python portátil importa o app e o Qt?
QT_QPA_PLATFORM=offscreen "$PY" -I -c "import sys; sys.path.insert(0, '$A/usr/share/netscope');
from PySide6 import QtWidgets; import netscope.app, scopekit.updater; print('import ok')"

# ---------------------------------------------------------------- AppImage tipo 2
RT="$B/cache/runtime-$ARCH"
if [ ! -s "$RT" ]; then
  echo "==> Baixando o runtime do AppImage"
  "${CURL[@]}" -o "$RT" "https://github.com/AppImage/type2-runtime/releases/download/continuous/runtime-$ARCH"
fi
echo "==> Gerando $(basename "$OUT")"
rm -f "$B/app.squashfs" "$OUT"
mksquashfs "$A" "$B/app.squashfs" -root-owned -noappend -comp zstd -Xcompression-level 19 -b 1M -quiet
cat "$RT" "$B/app.squashfs" > "$OUT"
chmod +x "$OUT"
rm -f "$B/app.squashfs"
( cd "$OUTDIR" && sha256sum "$(basename "$OUT")" > "$(basename "$OUT").sha256" )
ls -la "$OUT" "$OUT.sha256"

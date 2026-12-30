#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
MODE="${1:-onedir}"

if [ -d "$REPO_ROOT/.venv" ]; then
    # shellcheck disable=SC1091
    source "$REPO_ROOT/.venv/bin/activate"
fi

VERSION="$(tr -d '[:space:]' < "$REPO_ROOT/src/resources/version.txt")"
if [ -z "$VERSION" ]; then
    VERSION="0.0.0"
fi

echo "=== Building SP Audiobook Player v${VERSION} (mode: ${MODE}) ==="
cd "$SCRIPT_DIR"

rm -rf build dist/SPAudiobookPlayer dist/AppDir
rm -f dist/*.AppImage* dist/*.tar.gz*
pyinstaller --noconfirm --clean SPAudiobookPlayer_linux.spec
rm -rf "$SCRIPT_DIR/build/SPAudiobookPlayer_linux"

if [ "$MODE" = "onedir" ]; then
    echo "=== PyInstaller onedir build complete: $SCRIPT_DIR/dist/SPAudiobookPlayer ==="
    exit 0
fi

TAR_NAME="SP_Audiobook_Player_v${VERSION}_linux_x86_64.tar.gz"
APPIMAGE_NAME="SP_Audiobook_Player_v${VERSION}_linux_x86_64.AppImage"

echo "=== Creating ${TAR_NAME} ==="
tar -C "$SCRIPT_DIR/dist" -czf "$SCRIPT_DIR/dist/${TAR_NAME}" SPAudiobookPlayer

echo "=== Assembling AppDir ==="
APPDIR="$SCRIPT_DIR/dist/AppDir"
mkdir -p "$APPDIR/usr/bin" \
         "$APPDIR/usr/share/applications" \
         "$APPDIR/usr/share/icons/hicolor/256x256/apps"
mv "$SCRIPT_DIR/dist/SPAudiobookPlayer/"* "$APPDIR/usr/bin/"
rmdir "$SCRIPT_DIR/dist/SPAudiobookPlayer"
cp "$SCRIPT_DIR/linux/sp-audiobook-player.desktop" "$APPDIR/sp-audiobook-player.desktop"
cp "$SCRIPT_DIR/linux/sp-audiobook-player.desktop" "$APPDIR/usr/share/applications/sp-audiobook-player.desktop"
cp "$SCRIPT_DIR/linux/AppRun" "$APPDIR/AppRun"
chmod +x "$APPDIR/AppRun" "$APPDIR/usr/bin/SPAudiobookPlayer"

python3 - <<PY
from PIL import Image
src = "$REPO_ROOT/src/resources/icons/app_icon.png"
dst = "$APPDIR/sp-audiobook-player.png"
with Image.open(src) as im:
    im.convert("RGBA").resize((256, 256), Image.Resampling.LANCZOS).save(dst, "PNG")
PY
cp "$APPDIR/sp-audiobook-player.png" "$APPDIR/.DirIcon"
cp "$APPDIR/sp-audiobook-player.png" "$APPDIR/usr/share/icons/hicolor/256x256/apps/sp-audiobook-player.png"

APPIMAGETOOL="$SCRIPT_DIR/appimagetool-x86_64.AppImage"
if [ ! -x "$APPIMAGETOOL" ]; then
    echo "=== Downloading appimagetool-x86_64.AppImage ==="
    curl -fsSL -o "$APPIMAGETOOL" \
        "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"
    chmod +x "$APPIMAGETOOL"
fi

echo "=== Building ${APPIMAGE_NAME} ==="
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$APPIMAGETOOL" \
    "$APPDIR" "$SCRIPT_DIR/dist/${APPIMAGE_NAME}"

echo "=== Generating SHA-256 checksums ==="
(
    cd "$SCRIPT_DIR/dist"
    sha256sum "${APPIMAGE_NAME}" > "${APPIMAGE_NAME}.sha256"
    sha256sum "${TAR_NAME}" > "${TAR_NAME}.sha256"
)

echo "=== Done! Artifacts in $SCRIPT_DIR/dist/ ==="
ls -lh "$SCRIPT_DIR/dist/${APPIMAGE_NAME}" "$SCRIPT_DIR/dist/${TAR_NAME}"

#!/usr/bin/env bash
# Builds an All-in-One macOS Evrak.app and Evrak-macOS.dmg (no App Store required).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DIST="${ROOT}/dist"
BIN_DIR="${ROOT}/packaging/macos/bundled_bin"
mkdir -p "${BIN_DIR}"

for tool in gs ffmpeg ffprobe tesseract pandoc qpdf; do
  if p="$(command -v "$tool" 2>/dev/null)"; then
    cp -L "$p" "${BIN_DIR}/"
  fi
done

pyinstaller --noconfirm "${ROOT}/packaging/macos/evrak_macos.spec"

DMG_STAGE="${DIST}/dmg_stage"
rm -rf "${DMG_STAGE}"
mkdir -p "${DMG_STAGE}"
cp -R "${DIST}/Evrak.app" "${DMG_STAGE}/"
ln -s /Applications "${DMG_STAGE}/Applications"

hdiutil create -volname "Evrak" -srcfolder "${DMG_STAGE}" -ov -format UDZO "${DIST}/Evrak-macOS.dmg"
echo "✔ Built ${DIST}/Evrak-macOS.dmg"

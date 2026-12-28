#!/usr/bin/env bash
# Builds a macOS Evrak.app and Evrak-<version>-macOS-<arch>.dmg (no App Store required).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DIST="${ROOT}/dist"
VERSION="${VERSION:-1.1.0}"
ARCH_NAME="$(uname -m)"
ICONSET="${ROOT}/build/evrak.iconset"
ICNS="${ROOT}/packaging/macos/evrak.icns"

echo "==> Generating macOS .icns icon"
rm -rf "${ICONSET}"
mkdir -p "${ICONSET}"
python3 - "${ROOT}/resources/evrak.svg" "${ICONSET}" <<'PY' || true
import os, sys
import pymupdf
doc = pymupdf.open(sys.argv[1])
page = doc[0]
out = sys.argv[2]
for sz in (16, 32, 128, 256, 512):
    for scale, suffix in ((1, ""), (2, "@2x")):
        px = sz * scale
        pix = page.get_pixmap(matrix=pymupdf.Matrix(px / page.rect.width, px / page.rect.height), alpha=True)
        pix.save(os.path.join(out, f"icon_{sz}x{sz}{suffix}.png"))
PY
if command -v iconutil >/dev/null 2>&1 && ls "${ICONSET}"/*.png >/dev/null 2>&1; then
  iconutil -c icns "${ICONSET}" -o "${ICNS}"
  echo "  [OK] Generated ${ICNS}"
fi

echo "==> Building Evrak.app (${VERSION}, ${ARCH_NAME})"
VERSION="${VERSION}" pyinstaller --noconfirm "${ROOT}/packaging/macos/evrak_macos.spec"

if command -v codesign >/dev/null 2>&1; then
  codesign --force --deep --sign - "${DIST}/Evrak.app" || true
fi

DMG_STAGE="${DIST}/dmg_stage"
rm -rf "${DMG_STAGE}"
mkdir -p "${DMG_STAGE}"
cp -R "${DIST}/Evrak.app" "${DMG_STAGE}/"
ln -s /Applications "${DMG_STAGE}/Applications"

OUT_DMG="${DIST}/Evrak-${VERSION}-macOS-${ARCH_NAME}.dmg"
rm -f "${OUT_DMG}"
hdiutil create -volname "Evrak ${VERSION}" -srcfolder "${DMG_STAGE}" -ov -format UDZO "${OUT_DMG}"
echo "✔ Built ${OUT_DMG}"

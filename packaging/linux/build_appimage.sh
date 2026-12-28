#!/usr/bin/env bash
# Evrak Portable Linux AppImage & Tarball Builder (x86_64)
# Builds a truly portable PyInstaller-based AppImage and .tar.gz archive.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DIST="${ROOT}/dist"
VERSION="${VERSION:-1.1.0}"
APPDIR="${DIST}/Evrak.AppDir"
BUNDLE="${DIST}/Evrak"

if [[ ! -x "${BUNDLE}/Evrak" ]]; then
  echo "==> Building portable PyInstaller bundle (Linux x86_64)"
  pyinstaller --noconfirm --distpath "${DIST}" --workpath "${ROOT}/build/linux" \
    "${ROOT}/packaging/linux/evrak_linux.spec"
fi

echo "==> Assembling AppDir (${VERSION})"
rm -rf "${APPDIR}"
mkdir -p "${APPDIR}/usr/bin" "${APPDIR}/usr/lib/evrak" \
  "${APPDIR}/usr/share/icons/hicolor/scalable/apps" \
  "${APPDIR}/usr/share/icons/hicolor/256x256/apps"

cp -a "${BUNDLE}/." "${APPDIR}/usr/lib/evrak/"
ln -sf "../lib/evrak/Evrak" "${APPDIR}/usr/bin/evrak"

cp "${ROOT}/resources/evrak.svg" "${APPDIR}/usr/share/icons/hicolor/scalable/apps/evrak.svg"
cp "${ROOT}/resources/evrak.svg" "${APPDIR}/evrak.svg"

python3 - "${ROOT}/resources/evrak.svg" "${APPDIR}/evrak.png" <<'PY' || true
import sys
import pymupdf
doc = pymupdf.open(sys.argv[1])
pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(256 / doc[0].rect.width, 256 / doc[0].rect.height), alpha=True)
pix.save(sys.argv[2])
PY
if [[ -f "${APPDIR}/evrak.png" ]]; then
  cp "${APPDIR}/evrak.png" "${APPDIR}/.DirIcon"
  cp "${APPDIR}/evrak.png" "${APPDIR}/usr/share/icons/hicolor/256x256/apps/evrak.png"
fi

cat > "${APPDIR}/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "${HERE}/usr/lib/evrak/Evrak" "$@"
EOF
chmod +x "${APPDIR}/AppRun"

cat > "${APPDIR}/evrak.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Evrak
Comment=Offline PDF, document, image, and media toolkit
Exec=evrak %F
Icon=evrak
Categories=Office;Utility;
Terminal=false
MimeType=application/pdf;image/jpeg;image/png;image/webp;image/heic;image/avif;image/tiff;
EOF

if command -v appimagetool >/dev/null 2>&1; then
  RT_ARGS=()
  if [[ -n "${RUNTIME_FILE:-}" && -f "${RUNTIME_FILE}" ]]; then
    RT_ARGS+=(--runtime-file "${RUNTIME_FILE}")
  fi
  OUT_APPIMAGE="${DIST}/Evrak-${VERSION}-x86_64.AppImage"
  ARCH=x86_64 appimagetool "${RT_ARGS[@]}" "${APPDIR}" "${OUT_APPIMAGE}"
  chmod +x "${OUT_APPIMAGE}"
  echo "✔ Built ${OUT_APPIMAGE}"
else
  echo "! appimagetool not found; AppDir prepared at ${APPDIR}"
fi

# Portable .tar.gz for Arch / CachyOS / any x86_64 Linux distro
TAR_STAGE="${DIST}/evrak-${VERSION}-linux-x86_64"
rm -rf "${TAR_STAGE}"
mkdir -p "${TAR_STAGE}"
cp -a "${BUNDLE}/." "${TAR_STAGE}/"
cp "${ROOT}/resources/evrak.svg" "${TAR_STAGE}/evrak.svg"
cat > "${TAR_STAGE}/evrak" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "${HERE}/Evrak" "$@"
EOF
chmod +x "${TAR_STAGE}/evrak"
tar -C "${DIST}" -czf "${DIST}/evrak-${VERSION}-linux-x86_64.tar.gz" "evrak-${VERSION}-linux-x86_64"
rm -rf "${TAR_STAGE}"
echo "✔ Built ${DIST}/evrak-${VERSION}-linux-x86_64.tar.gz"

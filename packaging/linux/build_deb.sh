#!/usr/bin/env bash
# Builds a native Debian / Ubuntu / Mint (.deb) package from dist/Evrak.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DIST="${ROOT}/dist"
VERSION="${VERSION:-1.1.0}"
BUNDLE="${DIST}/Evrak"
PKG_ROOT="${ROOT}/build/deb/evrak_${VERSION}_amd64"

if [[ ! -x "${BUNDLE}/Evrak" ]]; then
  echo "==> Building portable PyInstaller bundle (Linux x86_64)"
  pyinstaller --noconfirm --distpath "${DIST}" --workpath "${ROOT}/build/linux" \
    "${ROOT}/packaging/linux/evrak_linux.spec"
fi

echo "==> Building Debian package evrak_${VERSION}_amd64.deb"
rm -rf "${PKG_ROOT}"
mkdir -p \
  "${PKG_ROOT}/DEBIAN" \
  "${PKG_ROOT}/opt/evrak" \
  "${PKG_ROOT}/usr/bin" \
  "${PKG_ROOT}/usr/share/applications" \
  "${PKG_ROOT}/usr/share/icons/hicolor/scalable/apps" \
  "${PKG_ROOT}/usr/share/icons/hicolor/256x256/apps"

cp -a "${BUNDLE}/." "${PKG_ROOT}/opt/evrak/"

cat > "${PKG_ROOT}/usr/bin/evrak" <<'EOF'
#!/bin/sh
exec /opt/evrak/Evrak "$@"
EOF
chmod 755 "${PKG_ROOT}/usr/bin/evrak"

cp "${ROOT}/resources/evrak.svg" "${PKG_ROOT}/usr/share/icons/hicolor/scalable/apps/evrak.svg"
python3 - "${ROOT}/resources/evrak.svg" "${PKG_ROOT}/usr/share/icons/hicolor/256x256/apps/evrak.png" <<'PY' || true
import sys
import pymupdf
doc = pymupdf.open(sys.argv[1])
pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(256 / doc[0].rect.width, 256 / doc[0].rect.height), alpha=True)
pix.save(sys.argv[2])
PY

cat > "${PKG_ROOT}/usr/share/applications/evrak.desktop" <<'EOF'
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

INSTALLED_SIZE="$(du -sk "${PKG_ROOT}/opt" "${PKG_ROOT}/usr" | awk '{s+=$1} END {print s}')"

cat > "${PKG_ROOT}/DEBIAN/control" <<EOF
Package: evrak
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: amd64
Installed-Size: ${INSTALLED_SIZE}
Maintainer: Evrak Project <noreply@github.com>
Homepage: https://github.com/rAenSteel/evrak
Depends: libc6, libegl1 | libgl1, libxkbcommon0
Recommends: ghostscript, tesseract-ocr, tesseract-ocr-eng, tesseract-ocr-tur, ffmpeg, pandoc, libreoffice-writer, libreoffice-calc, libreoffice-impress, qpdf, libseccomp2
Description: Offline PDF, document, image, and audio/video toolkit
 Evrak is a privacy-first offline PDF and multi-format file toolkit with 26+
 desktop tools, 15 built-in languages, and kernel-level offline sandboxing.
 Your files never leave your computer.
EOF

OUT_DEB="${DIST}/evrak_${VERSION}_amd64.deb"
dpkg-deb --root-owner-group --build "${PKG_ROOT}" "${OUT_DEB}"
echo "✔ Built ${OUT_DEB}"

#!/usr/bin/env bash
# Evrak All-in-One Linux AppImage Builder (x86_64)
# Produces a self-contained AppImage with Python, PySide6, MuPDF, Ghostscript,
# FFmpeg, Tesseract, Pandoc, and optional bundled LibreOffice.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DIST="${ROOT}/dist"
APPDIR="${DIST}/Evrak.AppDir"
INCLUDE_OFFICE="${INCLUDE_OFFICE:-1}"

rm -rf "${APPDIR}"
mkdir -p "${APPDIR}/usr/bin" "${APPDIR}/usr/share/evrak" "${APPDIR}/usr/share/icons/hicolor/scalable/apps"

echo "==> Copying Evrak application & 15 locale packs"
cp -r "${ROOT}/evrak" "${ROOT}/resources" "${APPDIR}/usr/share/evrak/"
cp "${ROOT}/resources/evrak.svg" "${APPDIR}/usr/share/icons/hicolor/scalable/apps/evrak.svg"
cp "${ROOT}/resources/evrak.svg" "${APPDIR}/evrak.svg"
echo "==> Preparing Python runtime inside AppDir"
if [[ -n "${REUSE_VENV:-}" && -d "${REUSE_VENV}" ]]; then
  cp -a "${REUSE_VENV}" "${APPDIR}/usr/venv"
else
  python3 -m venv --copies "${APPDIR}/usr/venv"
  "${APPDIR}/usr/venv/bin/python" -m pip install --upgrade pip wheel
  "${APPDIR}/usr/venv/bin/python" -m pip install -r "${ROOT}/requirements.txt" PySide6-Essentials PyMuPDF Pillow pikepdf
fi
"${APPDIR}/usr/venv/bin/python" - "${ROOT}/resources/evrak.svg" "${APPDIR}/evrak.png" <<'PY' || true
import sys
import pymupdf
doc = pymupdf.open(sys.argv[1])
pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(256 / doc[0].rect.width, 256 / doc[0].rect.height), alpha=True)
pix.save(sys.argv[2])
PY
if [[ -f "${APPDIR}/evrak.png" ]]; then
  cp "${APPDIR}/evrak.png" "${APPDIR}/.DirIcon"
fi

echo "==> Bundling CLI engines (Ghostscript, FFmpeg, Tesseract, Pandoc)"
mkdir -p "${APPDIR}/usr/share/evrak/bin"
for tool in gs ffmpeg ffprobe tesseract pandoc qpdf; do
  if p="$(command -v "$tool" 2>/dev/null)"; then
    cp -L "$p" "${APPDIR}/usr/share/evrak/bin/"
  fi
done
if [[ -d /usr/share/tessdata ]]; then
  mkdir -p "${APPDIR}/usr/share/tessdata"
  cp -a /usr/share/tessdata/*.traineddata "${APPDIR}/usr/share/tessdata/" 2>/dev/null || true
fi

if [[ "${INCLUDE_OFFICE}" == "1" ]] && command -v soffice >/dev/null 2>&1; then
  LO_DIR="$(dirname "$(readlink -f "$(command -v soffice)")")/.."
  if [[ -d "${LO_DIR}/program" ]]; then
    echo "==> Bundling LibreOffice (All-in-One mode)"
    mkdir -p "${APPDIR}/usr/lib/libreoffice"
    cp -a "${LO_DIR}/"* "${APPDIR}/usr/lib/libreoffice/"
    ln -sf "../lib/libreoffice/program/soffice" "${APPDIR}/usr/share/evrak/bin/soffice"
  fi
fi

cat > "${APPDIR}/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
export PYTHONSAFEPATH=1
export PYTHONPATH="${HERE}/usr/share/evrak"
export PATH="${HERE}/usr/share/evrak/bin:${HERE}/usr/bin:${PATH}"
if [ -d "${HERE}/usr/share/tessdata" ]; then
  export TESSDATA_PREFIX="${HERE}/usr/share/tessdata"
fi
exec "${HERE}/usr/venv/bin/python" -P -m evrak "$@"
EOF
chmod +x "${APPDIR}/AppRun"

cat > "${APPDIR}/evrak.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Evrak
Comment=Offline PDF and multi-format file toolkit
Exec=evrak %F
Icon=evrak
Categories=Office;
Terminal=false
MimeType=application/pdf;image/jpeg;image/png;image/webp;image/heic;image/avif;image/tiff;
EOF

if command -v appimagetool >/dev/null 2>&1; then
  RT_ARGS=()
  if [[ -n "${RUNTIME_FILE:-}" && -f "${RUNTIME_FILE}" ]]; then
    RT_ARGS+=(--runtime-file "${RUNTIME_FILE}")
  fi
  ARCH=x86_64 appimagetool "${RT_ARGS[@]}" "${APPDIR}" "${DIST}/Evrak-AllInOne-x86_64.AppImage"
  echo "✔ Built ${DIST}/Evrak-AllInOne-x86_64.AppImage"
else
  echo "! appimagetool not found; AppDir prepared at ${APPDIR}"
fi

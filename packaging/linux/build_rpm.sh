#!/usr/bin/env bash
# Builds a native Fedora / RHEL / openSUSE (.rpm) package from dist/Evrak.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DIST="${ROOT}/dist"
VERSION="${VERSION:-1.1.0}"
RELEASE="${RELEASE:-1}"
BUNDLE="${DIST}/Evrak"
RPM_TOP="${ROOT}/build/rpmbuild"

if [[ ! -x "${BUNDLE}/Evrak" ]]; then
  echo "==> Building portable PyInstaller bundle (Linux x86_64)"
  pyinstaller --noconfirm --distpath "${DIST}" --workpath "${ROOT}/build/linux" \
    "${ROOT}/packaging/linux/evrak_linux.spec"
fi

echo "==> Building RPM package evrak-${VERSION}-${RELEASE}.x86_64.rpm"
rm -rf "${RPM_TOP}"
mkdir -p "${RPM_TOP}"/{BUILD,RPMS,SOURCES,SPECS,SRPMS}

ICON_PNG="${RPM_TOP}/SOURCES/evrak.png"
python3 - "${ROOT}/resources/evrak.svg" "${ICON_PNG}" <<'PY' || true
import sys
import pymupdf
doc = pymupdf.open(sys.argv[1])
pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(256 / doc[0].rect.width, 256 / doc[0].rect.height), alpha=True)
pix.save(sys.argv[2])
PY

cat > "${RPM_TOP}/SPECS/evrak.spec" <<EOF
%global debug_package %{nil}
%define _build_id_links none

Name:           evrak
Version:        ${VERSION}
Release:        ${RELEASE}
Summary:        Offline PDF, document, image, and audio/video toolkit
License:        MIT
URL:            https://github.com/rAenSteel/evrak
BuildArch:      x86_64
AutoReqProv:    no
Recommends:     ghostscript
Recommends:     tesseract
Recommends:     ffmpeg
Recommends:     pandoc
Recommends:     libreoffice-writer
Recommends:     qpdf
Recommends:     libseccomp

%description
Evrak is a privacy-first offline PDF and multi-format file toolkit with 26+
desktop tools, 15 built-in languages, and kernel-level offline sandboxing.
Your files never leave your computer.

%install
mkdir -p %{buildroot}/opt/evrak
mkdir -p %{buildroot}/usr/bin
mkdir -p %{buildroot}/usr/share/applications
mkdir -p %{buildroot}/usr/share/icons/hicolor/scalable/apps
mkdir -p %{buildroot}/usr/share/icons/hicolor/256x256/apps

cp -a "${BUNDLE}/." %{buildroot}/opt/evrak/
cat > %{buildroot}/usr/bin/evrak <<'WRAPPER'
#!/bin/sh
exec /opt/evrak/Evrak "\$@"
WRAPPER
chmod 755 %{buildroot}/usr/bin/evrak

cp "${ROOT}/resources/evrak.svg" %{buildroot}/usr/share/icons/hicolor/scalable/apps/evrak.svg
if [ -f "${ICON_PNG}" ]; then
  cp "${ICON_PNG}" %{buildroot}/usr/share/icons/hicolor/256x256/apps/evrak.png
fi

cat > %{buildroot}/usr/share/applications/evrak.desktop <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Evrak
Comment=Offline PDF, document, image, and media toolkit
Exec=evrak %F
Icon=evrak
Categories=Office;Utility;
Terminal=false
MimeType=application/pdf;image/jpeg;image/png;image/webp;image/heic;image/avif;image/tiff;
DESKTOP

%files
/opt/evrak
/usr/bin/evrak
/usr/share/applications/evrak.desktop
/usr/share/icons/hicolor/scalable/apps/evrak.svg
/usr/share/icons/hicolor/256x256/apps/evrak.png
EOF

rpmbuild --define "_topdir ${RPM_TOP}" -bb "${RPM_TOP}/SPECS/evrak.spec"
OUT_RPM="$(find "${RPM_TOP}/RPMS" -name "*.rpm" | head -n 1)"
cp -f "${OUT_RPM}" "${DIST}/evrak-${VERSION}-${RELEASE}.x86_64.rpm"
echo "✔ Built ${DIST}/evrak-${VERSION}-${RELEASE}.x86_64.rpm"

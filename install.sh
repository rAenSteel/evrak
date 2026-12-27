#!/usr/bin/env bash
# Evrak kurulum betiği: CachyOS / Arch Linux
# Kullanım: ./install.sh [--no-office] [--no-system]
#   --no-office : LibreOffice'i kurma (Office ↔ PDF araçları çalışmaz, ~400 MB tasarruf)
#   --no-system : pacman'e dokunma, sadece uygulamayı kur
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_DIR="$DATA/evrak"
BIN_DIR="$HOME/.local/bin"
LAUNCHER="$BIN_DIR/evrak"
NO_OFFICE=0; NO_SYSTEM=0
for a in "$@"; do
  case "$a" in
    --no-office) NO_OFFICE=1 ;;
    --no-system) NO_SYSTEM=1 ;;
    -h|--help) sed -n '2,6p' "$0"; exit 0 ;;
    *) echo "Bilinmeyen seçenek: $a"; exit 1 ;;
  esac
done

c_ok=$'\e[32m'; c_warn=$'\e[33m'; c_err=$'\e[31m'; c_b=$'\e[1m'; c_0=$'\e[0m'
step() { echo; echo "${c_b}==> $*${c_0}"; }
ok()   { echo "  ${c_ok}✔${c_0} $*"; }
warn() { echo "  ${c_warn}!${c_0} $*"; }
die()  { echo "${c_err}HATA:${c_0} $*" >&2; exit 1; }

[[ $EUID -eq 0 ]] && die "Bu betiği root olarak değil, normal kullanıcı olarak çalıştır (gerektiğinde sudo sorar)."

# ------------------------------------------------------------------ 1. sistem paketleri (Arch/CachyOS, Debian/Ubuntu, Fedora, openSUSE)
if [[ $NO_SYSTEM -eq 0 ]]; then
  step "Sistem paketleri kontrol ediliyor"
  if command -v pacman >/dev/null 2>&1; then
    WANT=(python pyside6 python-pymupdf python-pikepdf python-pillow python-numpy python-openpyxl
          libseccomp ghostscript qpdf tesseract tesseract-data-tur tesseract-data-eng tesseract-data-osd
          unpaper pngquant ffmpeg pandoc-cli fontconfig noto-fonts
          ttf-carlito ttf-caladea ttf-liberation)
    if [[ $NO_OFFICE -eq 0 ]]; then
      if pacman -Qq libreoffice-fresh >/dev/null 2>&1 || pacman -Qq libreoffice-still >/dev/null 2>&1; then
        ok "LibreOffice zaten kurulu"
      else
        WANT+=(libreoffice-fresh)
      fi
    fi
    INSTALL=()
    for p in "${WANT[@]}"; do
      if pacman -Qq "$p" >/dev/null 2>&1; then continue; fi
      if pacman -Si "$p" >/dev/null 2>&1; then INSTALL+=("$p"); else warn "Depoda bulunamadı, atlanıyor: $p"; fi
    done
    if [[ ${#INSTALL[@]} -gt 0 ]]; then
      echo "  Kurulacak: ${INSTALL[*]}"
      sudo pacman -S --needed --noconfirm "${INSTALL[@]}"
    fi
  elif command -v apt-get >/dev/null 2>&1; then
    APT_PKGS=(python3 python3-venv python3-pip ghostscript qpdf tesseract-ocr tesseract-ocr-tur tesseract-ocr-eng
              tesseract-ocr-osd unpaper pngquant ffmpeg pandoc fontconfig fonts-noto-core fonts-crosextra-carlito
              fonts-crosextra-caladea fonts-liberation libseccomp2)
    [[ $NO_OFFICE -eq 0 ]] && APT_PKGS+=(libreoffice-writer libreoffice-calc libreoffice-impress)
    sudo apt-get update -qq && sudo apt-get install -y "${APT_PKGS[@]}"
  elif command -v dnf >/dev/null 2>&1; then
    DNF_PKGS=(python3 python3-pip ghostscript qpdf tesseract tesseract-langpack-tur tesseract-langpack-eng
              unpaper pngquant ffmpeg pandoc fontconfig google-noto-sans-fonts liberation-fonts libseccomp)
    [[ $NO_OFFICE -eq 0 ]] && DNF_PKGS+=(libreoffice-writer libreoffice-calc libreoffice-impress)
    sudo dnf install -y --skip-unavailable "${DNF_PKGS[@]}"
  elif command -v zypper >/dev/null 2>&1; then
    ZYP_PKGS=(python3 python3-pip ghostscript qpdf tesseract-ocr tesseract-ocr-traineddata-turkish
              tesseract-ocr-traineddata-english pngquant ffmpeg pandoc fontconfig liberation-fonts libseccomp2)
    [[ $NO_OFFICE -eq 0 ]] && ZYP_PKGS+=(libreoffice-writer libreoffice-calc libreoffice-impress)
    sudo zypper --non-interactive install --no-recommends "${ZYP_PKGS[@]}"
  else
    warn "Bilinen paket yöneticisi bulunamadı (pacman/apt/dnf/zypper); sistem paketleri atlanıyor (--no-system gibi)."
  fi
  ok "Sistem paketleri hazır"
fi

# ------------------------------------------------------------------ 2. uygulama + venv
step "Uygulama kuruluyor: $APP_DIR"
command -v python3 >/dev/null || die "python3 yok."
mkdir -p "$APP_DIR"
rm -rf "$APP_DIR/app.new"
mkdir -p "$APP_DIR/app.new"
cp -r "$SRC/evrak" "$SRC/resources" "$APP_DIR/app.new/"
find "$APP_DIR/app.new" -name '__pycache__' -type d -prune -exec rm -rf {} +
rm -rf "$APP_DIR/app"
mv "$APP_DIR/app.new" "$APP_DIR/app"
ok "Kaynak kopyalandı"

PYV="$(python3 -c 'import sys;print(f"{sys.version_info[0]}.{sys.version_info[1]}")')"
if [[ -x "$APP_DIR/venv/bin/python" ]] && [[ "$("$APP_DIR/venv/bin/python" -c 'import sys;print(f"{sys.version_info[0]}.{sys.version_info[1]}")' 2>/dev/null)" != "$PYV" ]]; then
  warn "Python sürümü değişmiş ($PYV); venv yeniden oluşturuluyor"
  rm -rf "$APP_DIR/venv"
fi
if [[ ! -x "$APP_DIR/venv/bin/python" ]]; then
  # --system-site-packages: pacman'in PySide6/PyMuPDF/pikepdf paketlerini kullan (KDE teması, uyumluluk)
  python3 -m venv --system-site-packages "$APP_DIR/venv"
fi
PY="$APP_DIR/venv/bin/python"
"$PY" -m pip install -q --upgrade pip >/dev/null 2>&1 || true

# Her modülü gerçekten içe aktararak doğrula. Yoksa kur; sistemdeki kopya bozuksa
# (ör. eski bir AUR paketi) venv'e temiz bir kopya kur (--ignore-installed).
ensure() { # ensure <pip paketi> <test komutu...> ; dönüş: 0 çalışıyor, 1 çalışmıyor
  local pkg="$1"; shift
  "$@" >/dev/null 2>&1 && return 0
  "$PY" -m pip install -q --upgrade-strategy only-if-needed "$pkg" >/dev/null 2>&1 || true
  "$@" >/dev/null 2>&1 && return 0
  "$PY" -m pip install -q --ignore-installed "$pkg" >/dev/null 2>&1 || true
  "$@" >/dev/null 2>&1
}
ensure PySide6-Essentials "$PY" -c "import PySide6.QtWidgets" || die "PySide6 kurulamadı."
ensure PyMuPDF "$PY" -c "import pymupdf"                       || die "PyMuPDF kurulamadı."
ensure Pillow  "$PY" -c "import PIL.Image"                      || die "Pillow kurulamadı."
ok "Çekirdek: PySide6, PyMuPDF, Pillow"
ensure pikepdf     "$PY" -c "import pikepdf"            && ok "pikepdf"     || warn "pikepdf kurulamadı (şifreleme araçları devre dışı)"
ensure openpyxl    "$PY" -c "import openpyxl"           && ok "openpyxl"    || warn "openpyxl kurulamadı (PDF → Excel devre dışı)"
ensure pdf2docx    "$PY" -c "import pdf2docx"           && ok "pdf2docx"    || warn "pdf2docx kurulamadı (PDF → Word devre dışı)"
ensure ocrmypdf    "$PY" -m ocrmypdf --version          && ok "ocrmypdf"    || warn "ocrmypdf kurulamadı (OCR ve PDF/A devre dışı)"
ensure pillow-heif "$PY" -c "import pillow_heif"        && ok "pillow-heif" || warn "pillow-heif kurulamadı (HEIC desteği yok)"

# ------------------------------------------------------------------ 3. başlatıcı, menü, Dolphin
step "Masaüstü entegrasyonu"
mkdir -p "$BIN_DIR"
cat > "$LAUNCHER" <<SH
#!/bin/sh
export PYTHONSAFEPATH=1
export PYTHONPATH="$APP_DIR/app"
exec "$PY" -P -m evrak "\$@"
SH
chmod +x "$LAUNCHER"
ok "Komut: $LAUNCHER"

ICON_DIR="$DATA/icons/hicolor/scalable/apps"
mkdir -p "$ICON_DIR" "$DATA/applications"
cp "$SRC/resources/evrak.svg" "$ICON_DIR/evrak.svg"

MIMES="application/pdf;image/jpeg;image/png;image/webp;image/heic;image/heif;image/avif;image/tiff;image/bmp;image/gif;"
MIMES+="application/vnd.openxmlformats-officedocument.wordprocessingml.document;application/msword;"
MIMES+="application/vnd.oasis.opendocument.text;application/rtf;text/plain;text/markdown;text/csv;"
MIMES+="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet;application/vnd.ms-excel;"
MIMES+="application/vnd.oasis.opendocument.spreadsheet;"
MIMES+="application/vnd.openxmlformats-officedocument.presentationml.presentation;application/vnd.ms-powerpoint;"
MIMES+="application/vnd.oasis.opendocument.presentation;application/epub+zip;video/mp4;video/x-matroska;video/webm;"
MIMES+="video/quicktime;video/x-msvideo;audio/mpeg;audio/flac;audio/x-wav;audio/ogg;audio/mp4;audio/aac;"

cat > "$DATA/applications/evrak.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Evrak
GenericName=PDF ve Dosya Dönüştürücü
Comment=PDF birleştir, böl, sıkıştır, dönüştür, OCR; görsel, belge, ses ve video dönüştür (çevrimdışı)
Exec="$LAUNCHER" %F
Icon=evrak
Terminal=false
Categories=Office;
Keywords=pdf;merge;split;compress;convert;ocr;word;birleştir;böl;sıkıştır;dönüştür;
MimeType=$MIMES
StartupWMClass=evrak
Actions=Merge;Compress;Editor;

[Desktop Action Merge]
Name=PDF Birleştir
Exec="$LAUNCHER" --tool merge

[Desktop Action Compress]
Name=PDF Sıkıştır
Exec="$LAUNCHER" --tool compress

[Desktop Action Editor]
Name=Sayfa Düzenleyici
Exec="$LAUNCHER" --tool editor
DESK
ok "Uygulama menüsüne eklendi"

# Dolphin sağ tık menüsü (KDE Plasma 6: ~/.local/share/kio/servicemenus, çalıştırılabilir olmalı)
SM="$DATA/kio/servicemenus"
mkdir -p "$SM"
sm() { # dosya mimetypes "Eylem1|id1|araç1" ...
  local file="$1" mimes="$2"; shift 2
  local ids=()
  for a in "$@"; do ids+=("${a#*|}"); done
  local list; list="$(IFS=';'; echo "${ids[*]%%|*}")"
  {
    echo "[Desktop Entry]"
    echo "Type=Service"
    echo "MimeType=$mimes"
    echo "Actions=$list;"
    echo "X-KDE-Submenu=Evrak ile"
    echo "Icon=evrak"
    for a in "$@"; do
      local name="${a%%|*}" rest="${a#*|}"
      local id="${rest%%|*}" tool="${rest#*|}"
      echo
      echo "[Desktop Action $id]"
      echo "Name=$name"
      echo "Icon=evrak"
      echo "Exec=\"$LAUNCHER\" --tool $tool %F"
    done
  } > "$SM/$file"
  chmod +x "$SM/$file"
}
sm evrak-pdf.desktop "application/pdf;" \
  "Birleştir|merge|merge" "Sıkıştır|compress|compress" "Sayfaları düzenle|editor|editor" \
  "Word'e dönüştür|pdf2word|pdf2word" "Görsele dönüştür|pdf2img|pdf2img" "OCR (metin tanıma)|ocr|ocr" \
  "Böl|split|split" "Parola koy|encrypt|encrypt"
sm evrak-image.desktop "image/jpeg;image/png;image/webp;image/heic;image/heif;image/avif;image/tiff;image/bmp;image/gif;" \
  "PDF'e dönüştür|img2pdf|img2pdf" "Biçim dönüştür / boyutlandır|imgconv|imgconv"
sm evrak-office.desktop "application/vnd.openxmlformats-officedocument.wordprocessingml.document;application/msword;application/vnd.oasis.opendocument.text;application/rtf;application/vnd.openxmlformats-officedocument.spreadsheetml.sheet;application/vnd.ms-excel;application/vnd.oasis.opendocument.spreadsheet;application/vnd.openxmlformats-officedocument.presentationml.presentation;application/vnd.ms-powerpoint;application/vnd.oasis.opendocument.presentation;text/markdown;text/csv;" \
  "PDF'e dönüştür|office2pdf|office2pdf" "Başka biçime dönüştür|docconv|docconv"
sm evrak-media.desktop "video/mp4;video/x-matroska;video/webm;video/quicktime;video/x-msvideo;video/mpeg;audio/mpeg;audio/flac;audio/x-wav;audio/ogg;audio/mp4;audio/aac;audio/opus;" \
  "Ses / video dönüştür|media|media"
ok "Dolphin sağ tık menüsü: 'Evrak ile' alt menüsü"

command -v update-desktop-database >/dev/null && update-desktop-database -q "$DATA/applications" || true
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t "$DATA/icons/hicolor" 2>/dev/null || true
command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 >/dev/null 2>&1 || true

# ------------------------------------------------------------------ 4. doğrulama
step "Doğrulama"
PYTHONPATH="$APP_DIR/app" "$PY" - <<'PYCHK'
from evrak.core import deps
for d in deps.status():
    mark = "\033[32m✔\033[0m" if d.available else "\033[33m✖\033[0m"
    extra = f"  ({d.detail})" if d.detail else ""
    print(f"  {mark} {d.label:12} {d.purpose}{extra}")
PYCHK

case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) warn "$BIN_DIR PATH'te değil. Terminalden 'evrak' yazmak için fish'te: fish_add_path ~/.local/bin" ;;
esac
echo
echo "${c_ok}${c_b}Kurulum tamam.${c_0} Uygulama menüsünden 'Evrak'ı aç ya da terminalde: evrak"

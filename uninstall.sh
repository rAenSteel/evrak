#!/usr/bin/env bash
# Evrak'ı kaldırır. Sistem paketlerine (pacman) dokunmaz.
# --purge: ayarları ve önbelleği de sil
set -euo pipefail
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
rm -rf "$DATA/evrak"
rm -f "$HOME/.local/bin/evrak" "$DATA/applications/evrak.desktop" "$DATA/icons/hicolor/scalable/apps/evrak.svg"
rm -f "$DATA/kio/servicemenus/evrak-"*.desktop
if [[ "${1:-}" == "--purge" ]]; then
  rm -rf "${XDG_CONFIG_HOME:-$HOME/.config}/Evrak" "${XDG_CACHE_HOME:-$HOME/.cache}/evrak"
fi
command -v update-desktop-database >/dev/null && update-desktop-database -q "$DATA/applications" || true
command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 >/dev/null 2>&1 || true
echo "Evrak kaldırıldı. (Sistem paketleri yerinde bırakıldı.)"

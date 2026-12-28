# Evrak

**100% offline PDF, document, image, and audio/video toolkit** for **Linux, Windows, macOS, and Android** — with **15 built-in languages** and **zero network access**.

Evrak gives you the full power of online PDF and file conversion suites (PDF24, iLovePDF, CloudConvert), except **your files never leave your device**. No accounts, no uploads, no ads, no telemetry.

[![Latest Release](https://img.shields.io/github/v/release/rAenSteel/evrak?label=Download&style=flat-square)](https://github.com/rAenSteel/evrak/releases/latest)
[![Platforms](https://img.shields.io/badge/platforms-Linux%20%7C%20Windows%20%7C%20macOS%20%7C%20Android-blue?style=flat-square)](#download)
[![Languages](https://img.shields.io/badge/languages-15%20(incl.%20RTL)-teal?style=flat-square)](#supported-languages)
[![License: MIT](https://img.shields.io/badge/license-MIT-green?style=flat-square)](pyproject.toml)

---

## Download

Grab the ready-to-run installer or package for your platform from the **[Latest Release](https://github.com/rAenSteel/evrak/releases/latest)**:

| Platform | Package | Direct Download |
|---|---|---|
| **Windows (x64)** | All-in-One Installer (`.exe`) | [Evrak-Setup-x64.exe](https://github.com/rAenSteel/evrak/releases/latest/download/Evrak-Setup-x64.exe) |
| **Windows (x64)** | Portable Archive (`.zip`) | [Evrak-Portable-x64.zip](https://github.com/rAenSteel/evrak/releases/latest/download/Evrak-Portable-x64.zip) |
| **Linux (Universal)** | AppImage (`x86_64`) | [Evrak-Linux-x86_64.AppImage](https://github.com/rAenSteel/evrak/releases/latest/download/Evrak-Linux-x86_64.AppImage) |
| **Linux (Debian / Ubuntu / Mint)** | Native `.deb` (`amd64`) | [evrak-linux-amd64.deb](https://github.com/rAenSteel/evrak/releases/latest/download/evrak-linux-amd64.deb) |
| **Linux (Fedora / RHEL / openSUSE)** | Native `.rpm` (`x86_64`) | [evrak-linux-x86_64.rpm](https://github.com/rAenSteel/evrak/releases/latest/download/evrak-linux-x86_64.rpm) |
| **Linux (Arch / CachyOS / Any)** | Portable `.tar.gz` (`x86_64`) | [evrak-linux-x86_64.tar.gz](https://github.com/rAenSteel/evrak/releases/latest/download/evrak-linux-x86_64.tar.gz) |
| **macOS (Apple Silicon)** | Disk Image (`.dmg`) | [Evrak-macOS-arm64.dmg](https://github.com/rAenSteel/evrak/releases/latest/download/Evrak-macOS-arm64.dmg) |
| **Android (All Devices)** | Universal APK | [Evrak-Android-universal.apk](https://github.com/rAenSteel/evrak/releases/latest/download/Evrak-Android-universal.apk) |
| **Android (Modern 64-bit Phones)** | ARM64 APK (smaller) | [Evrak-Android-arm64-v8a.apk](https://github.com/rAenSteel/evrak/releases/latest/download/Evrak-Android-arm64-v8a.apk) |
| **Android (Split APKs)** | ARMv7 / x86_64 | [armeabi-v7a.apk](https://github.com/rAenSteel/evrak/releases/latest/download/Evrak-Android-armeabi-v7a.apk) · [x86_64.apk](https://github.com/rAenSteel/evrak/releases/latest/download/Evrak-Android-x86_64.apk) |
| **Verification** | SHA-256 Checksums | [SHA256SUMS.txt](https://github.com/rAenSteel/evrak/releases/latest/download/SHA256SUMS.txt) |

---

## Installation

### Windows
- **Installer (recommended):** Download and run `Evrak-Setup-x64.exe`. It bundles Python, Qt 6, FFmpeg, Ghostscript, Tesseract OCR, Pandoc, and LibreOffice in one self-contained package, with optional Windows Explorer right-click menu integration.
- **Portable:** Extract `Evrak-Portable-x64.zip` anywhere and launch `Evrak.exe`.

### Linux
- **AppImage (any distro):**
  ```bash
  chmod +x Evrak-Linux-x86_64.AppImage
  ./Evrak-Linux-x86_64.AppImage
  ```
- **Debian / Ubuntu / Linux Mint / Pop!_OS:**
  ```bash
  sudo apt install ./evrak-linux-amd64.deb
  ```
- **Fedora / RHEL / openSUSE:**
  ```bash
  sudo dnf install ./evrak-linux-x86_64.rpm
  ```
- **Portable Archive (`.tar.gz`):**
  ```bash
  tar -xzf evrak-linux-x86_64.tar.gz
  ./evrak-*-linux-x86_64/evrak
  ```
- **Arch Linux / CachyOS (native script with KDE Dolphin right-click menu):**
  ```bash
  git clone https://github.com/rAenSteel/evrak.git && cd evrak
  ./install.sh            # use --no-office to skip LibreOffice, or --no-system to skip pacman
  ./uninstall.sh          # add --purge to remove saved settings
  ```

> **Optional CLI engines on Linux AppImage / `.tar.gz`:** Core PDF, image, Word/Excel export, encryption, redaction, and page editing work immediately with zero external dependencies. For Ghostscript compression, OCR, FFmpeg media transcoding, Pandoc, and Office ↔ PDF conversion, install your distro's native `ghostscript`, `tesseract`, `ffmpeg`, `pandoc`, and `libreoffice` packages (the `.deb` and `.rpm` packages pull these in automatically via `Recommends`).

### macOS
1. Open `Evrak-macOS-arm64.dmg` and drag **Evrak.app** to **Applications**.
2. Since the build is ad-hoc signed (not notarized with Apple), on first launch right-click **Evrak.app → Open**, or run:
   ```bash
   xattr -dr com.apple.quarantine /Applications/Evrak.app
   ```
3. Optional external engines via Homebrew (auto-detected by Evrak):
   ```bash
   brew install ghostscript tesseract tesseract-lang ffmpeg pandoc
   brew install --cask libreoffice
   ```

### Android
1. Download `Evrak-Android-universal.apk` (or the smaller `Evrak-Android-arm64-v8a.apk` for modern phones).
2. Open the APK on your device and allow installation from your browser/file manager.
3. Supports Android 7.0+ (API 24) and appears in the Android Share Sheet for PDFs and images.

---

## Security Warnings & Verification

Because Evrak is an independent open-source project built via public GitHub Actions without paid commercial EV certificates ($300+/year) or an Apple Developer notarization account ($99/year), operating systems may display an *"Unknown Publisher"* warning on first launch:

- **Windows SmartScreen:** Click **More info → Run anyway**. Some antivirus scanners also flag unsigned PyInstaller bundles as generic false positives.
- **Android Play Protect:** Release APKs are signed with Evrak's dedicated release key (SHA-256: `9B:20:F9:27:EE:79:B0:2F:64:29:BF:81:A4:CC:8C:EA:DA:3C:A9:41:59:B5:99:C9:0E:23:D7:84:73:DC:64:93`) and explicitly strip `INTERNET` / `ACCESS_NETWORK_STATE` permissions. Play Protect may still warn on sideloaded apps that are not distributed via Google Play.
- **macOS Gatekeeper:** Right-click **Evrak.app → Open**, or run `xattr -dr com.apple.quarantine /Applications/Evrak.app`.

### Verifying Release Checksums
Every release includes a [`SHA256SUMS.txt`](https://github.com/rAenSteel/evrak/releases/latest/download/SHA256SUMS.txt) generated directly inside GitHub Actions:

```bash
# Linux / macOS
sha256sum -c --ignore-missing SHA256SUMS.txt

# Windows (PowerShell)
Get-FileHash .\Evrak-Setup-x64.exe -Algorithm SHA256
```

You can also inspect the entire source code or build every binary locally from this repository.

---

## Privacy & Offline Architecture

Evrak is built from the ground up to guarantee your documents stay strictly local:

- **Zero networking code** — no update checks, no analytics, no remote API calls.
- **Linux kernel-level sandbox (`libseccomp`)** — external worker subprocesses (Ghostscript, FFmpeg, LibreOffice, OCRmyPDF, Pandoc) run with a `seccomp-bpf` filter blocking all non-`AF_UNIX` network sockets and `io_uring_setup`, with proxy environment variables stripped.
- **Android manifest enforcement** — `android.permission.INTERNET` and `ACCESS_NETWORK_STATE` are explicitly stripped via `tools:node="remove"`, and CI verifies zero network permissions on every release APK using `aapt2 dump permissions`.
- **Safe, atomic file writes** — existing files are never overwritten (`file (1).pdf` auto-naming) and temporary outputs are atomically renamed on success so crashes or cancellations never leave corrupted files behind.

---

## Features

### Desktop Suite (26+ Tools)

All tools support **batch processing** — drop 50 files at once and process them in one run. Heavy tasks run in isolated subprocesses so the UI stays responsive and cancellation is instant.

- **Organize**
  - **Visual Page Editor** — thumbnail grid with drag-and-drop reordering, rotate, delete, duplicate, and insert pages from other PDFs
  - **Merge** — combine PDFs and images together with automatic filename bookmarks
  - **Split** — split every page, every N pages, or custom page ranges (`1-3, 5, 8-`, `odd`, `even`, `last`)
  - **Extract Pages** · **Delete Pages** · **Rotate Pages** · **N-up / Handout** (2, 4, 6, or 9 pages per sheet)
- **Optimize**
  - **Compress** — 5 Ghostscript/MuPDF compression levels (automatically keeps the original if the output isn't smaller)
  - **OCR** — add searchable text layers to scanned PDFs via OCRmyPDF + Tesseract (deskew & auto-rotate)
  - **PDF/A-2b** — convert documents for long-term archiving
  - **Flatten PDF** — bake form fields and annotations into static page content
  - **Repair PDF** — recover structurally damaged PDF files via `pikepdf`
- **Convert PDF**
  - **PDF → Word (`.docx`)** · **PDF → Excel (`.xlsx`)** · **PDF → PowerPoint (`.pptx`)**
  - **Office → PDF** (`DOCX`, `XLSX`, `PPTX`, `ODT`, `ODS`, `ODP`, `RTF`, `TXT`, `MD`, `HTML`, `EPUB`)
  - **PDF → Images** (`PNG`, `JPG`, `WEBP`, `TIFF`; 72–600 DPI)
  - **Images → PDF** (including iPhone `HEIC`/`HEIF`, with EXIF auto-orientation and optional metadata stripping)
  - **PDF → Text (`.txt`)** · **Extract Embedded Images** at original resolution
- **Edit & Mark**
  - **Watermark** · **Page Numbers** · **Crop Margins** · **Visual Signature / Stamp** · **Metadata Editor & Privacy Scrubber**
- **Security**
  - **Permanent Redaction** — permanently scrub matching words/phrases from PDF content streams (not just black boxes)
  - **Encrypt PDF** — AES-256 encryption with print, copy, and modify permissions
  - **Decrypt PDF** — remove password protection when you know the password
- **General File & Media Converter**
  - **Documents:** `DOCX ⇄ ODT ⇄ RTF ⇄ TXT ⇄ HTML ⇄ EPUB ⇄ Markdown`, `XLSX ⇄ ODS ⇄ CSV` (auto-detects `;` delimiters), `PPTX ⇄ ODP`, and any → `PDF`
  - **Images:** `JPG`, `PNG`, `WEBP`, `AVIF`, `HEIC`, `TIFF`, `BMP`, `GIF`, `ICO`, `PDF` with resizing and EXIF/GPS removal
  - **Audio / Video (FFmpeg):** `MP4 (H.264 / H.265)`, `MKV (AV1)`, `WebM (VP9)`, lossless `MP4`/`MKV` remux, `GIF`, `MP3`, `M4A/AAC`, `Opus`, `FLAC`, `WAV`, `OGG` — with trimming, resolution scaling, and automatic VAAPI / NVENC hardware acceleration with CPU fallback

### Mobile App (Android / Flutter — 18 Offline Tools)
- Merge, Split, Extract, Delete, Rotate, Compress, On-device OCR (Google ML Kit), Camera Document Scanner, Images → PDF, PDF → Images, PDF → Text, Watermark, Page Numbers, Signature Stamp, Metadata, Encrypt, Decrypt, Image Converter, and FFmpeg Audio/Video Converter.
- Favorites pinning, live search, Share Sheet integration, light/dark themes, and all 15 shared languages.

---

## Supported Languages

Evrak ships with **15 built-in languages** across both Desktop and Mobile (switchable anytime inside the app, including full RTL layout for Arabic):

`English` · `Türkçe` · `العربية (RTL)` · `简体中文` · `Español` · `Français` · `Deutsch` · `हिन्दी` · `Bahasa Indonesia` · `Italiano` · `日本語` · `한국어` · `Português` · `Русский` · `Tiếng Việt`

---

## Usage Tips & CLI

- **Drag & drop on the home screen:** Drop any file onto the home view to see a context menu of every compatible tool.
- **Shortcuts:** `Ctrl+F` search tools · `Ctrl+O` add files · `Ctrl+Enter` start · `Esc` cancel · Page Editor: `Del` delete, `Ctrl+R` / `Ctrl+L` rotate, `Ctrl+S` save.
- **Command-line interface:**
  ```bash
  evrak --list-tools
  evrak --tool compress report.pdf
  evrak file1.pdf file2.pdf
  ```

---

## Development & Building from Source

### Project Layout
- `evrak/core/` — UI-independent PDF, document, image, media, i18n, and `seccomp` sandboxing logic
- `evrak/ui/` — Qt 6 (`PySide6`) desktop interface; tools are declaratively defined in `evrak/ui/specs.py`
- `evrak/workers/` — Isolated subprocess workers
- `resources/locales/` — 15 shared JSON locale packs (400 keys each)
- `mobile/` — Flutter mobile application (`evrak_mobile`)
- `packaging/` — Linux (`AppImage`, `.deb`, `.rpm`, Flatpak), Windows (`PyInstaller` + `Inno Setup`), and macOS (`.dmg`) build scripts

### Running Tests
```bash
# Desktop core tests
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt PySide6-Essentials PyMuPDF Pillow pikepdf pytest
QT_QPA_PLATFORM=offscreen pytest -q tests

# Mobile tests
python3 mobile/scripts/sync_locales.py
cd mobile && flutter pub get && flutter test
```

### Creating a New Release
Pushing a version tag (`v*`) triggers [`.github/workflows/release.yml`](.github/workflows/release.yml), which runs the test suite, builds all Linux (`.AppImage`, `.deb`, `.rpm`, `.tar.gz`), Windows (`.exe`, `.zip`), macOS (`.dmg`), and Android (`.apk`) packages, verifies zero network permissions on every APK, generates `SHA256SUMS.txt`, and publishes the GitHub Release automatically:

```bash
git tag v1.1.0
git push origin v1.1.0
```

---

## License

MIT License — see [`pyproject.toml`](pyproject.toml).

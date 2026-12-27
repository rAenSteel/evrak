# Fetches official Windows x64 binaries (FFmpeg, Ghostscript, Pandoc, Tesseract, LibreOffice Portable)
# into packaging/windows/bundled_bin for an All-in-One Windows build.
$ErrorActionPreference = "Stop"
$BinDir = Join-Path $PSScriptRoot "bundled_bin"
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null

Write-Host "==> Preparing Windows All-in-One binary bundle in $BinDir"
Write-Host "    Tip: On GitHub Actions (windows-latest), Chocolatey/Winget installs these cleanly:"
Write-Host "    choco install -y ffmpeg ghostscript pandoc tesseract libreoffice-fresh"

$ToolMap = @(
  @{ Name = "ffmpeg.exe";    Dirs = @("C:\ProgramData\chocolatey\bin", "C:\ffmpeg\bin") },
  @{ Name = "ffprobe.exe";   Dirs = @("C:\ProgramData\chocolatey\bin", "C:\ffmpeg\bin") },
  @{ Name = "gswin64c.exe";  Dirs = @(Get-ChildItem "C:\Program Files\gs\*\bin" -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName }) },
  @{ Name = "pandoc.exe";    Dirs = @("C:\Program Files\Pandoc", "C:\ProgramData\chocolatey\bin") },
  @{ Name = "tesseract.exe"; Dirs = @("C:\Program Files\Tesseract-OCR") }
)

foreach ($t in $ToolMap) {
  $found = $null
  foreach ($d in $t.Dirs) {
    if ($d -and (Test-Path (Join-Path $d $t.Name))) {
      $found = Join-Path $d $t.Name
      break
    }
  }
  if (-not $found) {
    $cmd = Get-Command $t.Name -ErrorAction SilentlyContinue
    if ($cmd) { $found = $cmd.Source }
  }
  if ($found) {
    Copy-Item -Force $found $BinDir
    Write-Host "  [OK] $($t.Name) <- $found"
  } else {
    Write-Warning "  [MISSING] $($t.Name)"
  }
}

# Copy Tesseract DLLs + tessdata (tur + eng)
if (Test-Path "C:\Program Files\Tesseract-OCR") {
  Copy-Item -Force "C:\Program Files\Tesseract-OCR\*.dll" $BinDir -ErrorAction SilentlyContinue
  if (Test-Path "C:\Program Files\Tesseract-OCR\tessdata") {
    Copy-Item -Recurse -Force "C:\Program Files\Tesseract-OCR\tessdata" (Join-Path $BinDir "tessdata")
  }
}

# Copy LibreOffice portable program tree for All-in-One Office conversion
if (Test-Path "C:\Program Files\LibreOffice") {
  Copy-Item -Recurse -Force "C:\Program Files\LibreOffice" (Join-Path $BinDir "LibreOffice")
  Write-Host "  [OK] LibreOffice bundled"
}

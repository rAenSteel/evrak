# Collects real Windows x64 binaries (FFmpeg, Ghostscript, Pandoc, Tesseract, LibreOffice)
# into packaging/windows/bundled_bin and generates evrak.ico for an All-in-One Windows build.
$ErrorActionPreference = "Stop"
$RootDir = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$BinDir = Join-Path $PSScriptRoot "bundled_bin"

if (Test-Path $BinDir) { Remove-Item -Recurse -Force $BinDir }
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null

Write-Host "==> Generating evrak.ico from resources/evrak.svg"
$IconOut = Join-Path $PSScriptRoot "evrak.ico"
$SvgPath = Join-Path $RootDir "resources\evrak.svg"
python -c @"
import io, sys
import pymupdf
from PIL import Image
doc = pymupdf.open(sys.argv[1])
pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(256 / doc[0].rect.width, 256 / doc[0].rect.height), alpha=True)
img = Image.open(io.BytesIO(pix.tobytes('png')))
img.save(sys.argv[2], format='ICO', sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
"@ $SvgPath $IconOut
if (Test-Path $IconOut) { Write-Host "  [OK] evrak.ico generated" }

Write-Host "==> Preparing Windows All-in-One binary bundle in $BinDir"

function Find-RealExe {
  param([string]$Name, [string[]]$SearchRoots)
  foreach ($root in $SearchRoots) {
    if (-not $root -or -not (Test-Path $root)) { continue }
    $hit = Get-ChildItem -Path $root -Filter $Name -Recurse -File -ErrorAction SilentlyContinue |
      Where-Object { $_.FullName -notmatch '\\chocolatey\\bin\\' } |
      Sort-Object Length -Descending |
      Select-Object -First 1
    if ($hit) { return $hit }
  }
  $cmd = Get-Command $Name -ErrorAction SilentlyContinue
  if ($cmd -and $cmd.Source -and ($cmd.Source -notmatch '\\chocolatey\\bin\\')) {
    return Get-Item $cmd.Source
  }
  return $null
}

# 1. FFmpeg & FFprobe (avoid Chocolatey shims!)
foreach ($exeName in @("ffmpeg.exe", "ffprobe.exe")) {
  $hit = Find-RealExe -Name $exeName -SearchRoots @(
    "C:\ProgramData\chocolatey\lib\ffmpeg",
    "C:\ProgramData\chocolatey\lib\ffmpeg-full",
    "C:\ffmpeg"
  )
  if ($hit) {
    Copy-Item -Force $hit.FullName $BinDir
    Copy-Item -Force (Join-Path $hit.DirectoryName "*.dll") $BinDir -ErrorAction SilentlyContinue
    Write-Host "  [OK] $exeName <- $($hit.FullName) ($([math]::Round($hit.Length/1MB, 1)) MB)"
  } else {
    Write-Warning "  [MISSING] $exeName"
  }
}

# 2. Ghostscript + gsdll64.dll
$gsHit = Find-RealExe -Name "gswin64c.exe" -SearchRoots @("C:\Program Files\gs")
if ($gsHit) {
  Copy-Item -Force $gsHit.FullName $BinDir
  Copy-Item -Force (Join-Path $gsHit.DirectoryName "*.dll") $BinDir -ErrorAction SilentlyContinue
  Write-Host "  [OK] gswin64c.exe + DLLs <- $($gsHit.DirectoryName)"
} else {
  Write-Warning "  [MISSING] gswin64c.exe"
}

# 3. Pandoc (avoid Chocolatey shims!)
$pandocHit = Find-RealExe -Name "pandoc.exe" -SearchRoots @(
  "C:\Program Files\Pandoc",
  "C:\ProgramData\chocolatey\lib\pandoc"
)
if ($pandocHit) {
  Copy-Item -Force $pandocHit.FullName $BinDir
  Write-Host "  [OK] pandoc.exe <- $($pandocHit.FullName)"
} else {
  Write-Warning "  [MISSING] pandoc.exe"
}

# 4. Tesseract + DLLs + tessdata (eng + tur)
$tessDir = "C:\Program Files\Tesseract-OCR"
if (Test-Path (Join-Path $tessDir "tesseract.exe")) {
  Copy-Item -Force (Join-Path $tessDir "tesseract.exe") $BinDir
  Copy-Item -Force (Join-Path $tessDir "*.dll") $BinDir -ErrorAction SilentlyContinue
  $dstTessData = Join-Path $BinDir "tessdata"
  New-Item -ItemType Directory -Force -Path $dstTessData | Out-Null
  if (Test-Path (Join-Path $tessDir "tessdata")) {
    Copy-Item -Recurse -Force (Join-Path $tessDir "tessdata\*") $dstTessData
  }
  foreach ($lang in @("eng", "tur", "osd")) {
    $tdFile = Join-Path $dstTessData "$lang.traineddata"
    if (-not (Test-Path $tdFile)) {
      Write-Host "  [DL] Fetching $lang.traineddata for offline OCR..."
      try {
        Invoke-WebRequest -UseBasicParsing -Uri "https://github.com/tesseract-ocr/tessdata_fast/raw/main/$lang.traineddata" -OutFile $tdFile
      } catch {
        Write-Warning "  [WARN] Could not fetch $lang.traineddata: $_"
      }
    }
  }
  Write-Host "  [OK] tesseract.exe + DLLs + tessdata"
} else {
  Write-Warning "  [MISSING] tesseract.exe"
}

# 5. LibreOffice (All-in-One Office <-> PDF conversion)
if (Test-Path "C:\Program Files\LibreOffice\program\soffice.exe") {
  Copy-Item -Recurse -Force "C:\Program Files\LibreOffice" (Join-Path $BinDir "LibreOffice")
  Write-Host "  [OK] LibreOffice bundled"
} else {
  Write-Warning "  [MISSING] LibreOffice"
}

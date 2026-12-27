"""Genel dosya dönüşümleri: görsel (Pillow), belge (LibreOffice/Pandoc), ses/video (FFmpeg)."""
from __future__ import annotations

import csv
import functools
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import deps
from .context import JobContext
from .errors import ToolError
from .naming import finalize, temp_sibling, unique_path
from .offline import child_sandbox_preexec
from .proc import IS_WIN, run

_NULL_CTX = JobContext()

_MAX_IMAGE_PIXELS = 90_000_000
# Yalnızca yerel dosya/boru: çalma listelerine gömülü ağ adresleri açılamaz.
_FF_PROTOCOLS = ["-protocol_whitelist", "file,pipe"]


def _preexec_kwargs() -> dict:
    """Windows preexec_fn desteklemez; diğer sistemlerde çevrimdışı kilidi uygular."""
    return {} if IS_WIN else {"preexec_fn": child_sandbox_preexec()}


# ================================================================ GÖRSEL

IMAGE_INPUTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".heic", ".heif",
                ".avif", ".ico", ".tga", ".ppm", ".pgm", ".pbm", ".jfif", ".jp2", ".psd", ".dds"}
IMAGE_OUTPUTS = ["jpg", "png", "webp", "avif", "heic", "tiff", "bmp", "gif", "ico", "pdf"]


def image_output_choices() -> list[str]:
    from PIL import features
    out = []
    for f in IMAGE_OUTPUTS:
        if f == "avif" and not (features.check("avif") or deps.has_module("pillow_heif")):
            continue
        if f == "heic" and not deps.has_module("pillow_heif"):
            continue
        out.append(f)
    return out


def _register_heif():
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
        try:
            pillow_heif.register_avif_opener()
        except Exception:
            pass
    except Exception:
        pass


def convert_image(inp: Path, outdir: Path, *, fmt: str, quality: int = 90, max_side: int = 0,
                  strip_meta: bool = False, ctx: JobContext = _NULL_CTX) -> list[Path]:
    from PIL import Image, ImageOps

    outdir.mkdir(parents=True, exist_ok=True)
    _register_heif()
    fmt = fmt.lower()
    ext = {"jpg": ".jpg", "tiff": ".tiff", "heic": ".heic"}.get(fmt, "." + fmt)
    out = unique_path(outdir, inp.stem, ext)
    Image.MAX_IMAGE_PIXELS = _MAX_IMAGE_PIXELS
    try:
        im = Image.open(inp)
        # Pillow yalnızca sınırın iki katında hata verir; çözmeden önce kesin denetle.
        if im.width * im.height > _MAX_IMAGE_PIXELS:
            im.close()
            raise Image.DecompressionBombError("piksel sınırı aşıldı")
        im.load()
    except Image.DecompressionBombError:
        # ImageMagick yedeğine düşme: aynı dosya orada da belleği tüketebilir.
        raise ToolError(f"'{inp.name}' güvenlik sınırını aşacak kadar büyük (çok fazla piksel).")
    except Exception as e:
        if deps.magick():
            return _magick_convert(inp, out, quality, max_side=max_side, strip_meta=strip_meta, ctx=ctx)
        raise ToolError(f"'{inp.name}' açılamadı: {e}")

    exif = im.info.get("exif") if not strip_meta else None
    icc = im.info.get("icc_profile")
    animated = getattr(im, "n_frames", 1) > 1 and fmt in ("gif", "webp")
    if not animated:
        im = ImageOps.exif_transpose(im)
        if exif:
            # Döndürmeyi uyguladık; yön etiketini sıfırla ki ikinci kez dönmesin.
            try:
                e = im.getexif()
                e[0x0112] = 1
                exif = e.tobytes()
            except Exception:
                exif = None
    if strip_meta:
        # pillow_heif (EXIF/XMP) ve JPEG yazıcısı (yorum) im.info içeriğini sessizce kopyalar.
        keep = {"transparency", "duration", "loop"} if animated else {"transparency"}
        im.info = {k: v for k, v in im.info.items() if k in keep}
        if not animated:
            im = im.copy()  # getexif() önbelleği kopyaya taşınmaz
    if max_side and max(im.size) > max_side and not animated:
        im.thumbnail((max_side, max_side), Image.LANCZOS)

    has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
    params: dict = {}
    if exif and fmt in ("jpg", "webp", "png", "tiff", "avif", "heic"):
        params["exif"] = exif
    if icc and not strip_meta:
        params["icc_profile"] = icc

    if fmt == "jpg":
        if has_alpha:
            bg = Image.new("RGB", im.size, (255, 255, 255))
            rgba = im.convert("RGBA")
            bg.paste(rgba, mask=rgba.split()[-1])
            im = bg
        elif im.mode not in ("RGB", "L"):
            im = im.convert("RGB")
        params.update(quality=quality, optimize=True, progressive=True, subsampling="4:2:0" if quality < 90 else "4:4:4")
        save_fmt = "JPEG"
    elif fmt == "png":
        if im.mode not in ("RGB", "RGBA", "L", "LA", "P", "I;16"):
            im = im.convert("RGBA" if has_alpha else "RGB")
        params.update(optimize=True)
        save_fmt = "PNG"
    elif fmt == "webp":
        params.update(quality=quality, method=5)
        if animated:
            params.update(save_all=True)
        save_fmt = "WEBP"
    elif fmt == "avif":
        params.update(quality=quality)
        save_fmt = "AVIF"
    elif fmt == "heic":
        params.update(quality=quality)
        save_fmt = "HEIF"
    elif fmt == "tiff":
        params.update(compression="tiff_deflate")
        save_fmt = "TIFF"
    elif fmt == "bmp":
        im = im.convert("RGB") if im.mode not in ("RGB", "L", "P", "1") else im
        save_fmt = "BMP"
    elif fmt == "gif":
        if animated:
            params.update(save_all=True)
            if strip_meta:
                # Kareler arasında gezinmek yorumu im.info'ya geri yükleyebilir; açıkça boşalt.
                params.update(comment=b"")
        save_fmt = "GIF"
    elif fmt == "ico":
        im = im.convert("RGBA")
        side = min(256, max(im.size))
        params.update(sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256) if s <= side])
        save_fmt = "ICO"
    elif fmt == "pdf":
        from .pdf import images_to_pdf
        return images_to_pdf([inp], unique_path(outdir, inp.stem, ".pdf"),
                             max_side=max_side, quality=quality, strip_meta=strip_meta, ctx=ctx)
    else:
        raise ToolError(f"Desteklenmeyen görsel biçimi: {fmt}")

    tmp = temp_sibling(out)
    try:
        try:
            im.save(tmp, save_fmt, **params)
        except (TypeError, ValueError, OSError):
            params.pop("exif", None)
            params.pop("icc_profile", None)
            if save_fmt in ("AVIF", "HEIF") and im.mode not in ("RGB", "RGBA"):
                im = im.convert("RGBA" if has_alpha else "RGB")
            im.save(tmp, save_fmt, **params)
    except Exception as e:
        tmp.unlink(missing_ok=True)
        raise ToolError(f"'{inp.name}' → {fmt.upper()} kaydedilemedi: {e}")
    finalize(tmp, out)
    return [out]


def _magick_convert(inp: Path, out: Path, quality: int, *, max_side: int = 0,
                    strip_meta: bool = False, ctx: JobContext = _NULL_CTX) -> list[Path]:
    # Sınırlar girdi okunmadan önce geçerli olsun diye dosya adından önce verilir.
    cmd = [deps.magick(), "-limit", "memory", "512MiB", "-limit", "disk", "1GiB", "-limit", "time", "60",
           str(inp) + "[0]", "-auto-orient"]
    if max_side:
        cmd += ["-resize", f"{max_side}x{max_side}>"]
    if strip_meta:
        cmd.append("-strip")
    cmd += ["-quality", str(quality), str(out)]
    run(cmd, ctx, error_label="ImageMagick")
    return [out]


# ================================================================ BELGE

WRITER = {".doc", ".docx", ".odt", ".rtf", ".txt", ".html", ".htm", ".wpd", ".pages", ".fodt", ".xml", ".docm", ".dotx"}
CALC = {".xls", ".xlsx", ".ods", ".csv", ".tsv", ".xlsm", ".fods", ".numbers"}
IMPRESS = {".ppt", ".pptx", ".odp", ".pps", ".ppsx", ".key", ".fodp"}
MARKUP = {".md", ".markdown", ".rst", ".tex", ".epub", ".org"}
DOC_INPUTS = WRITER | CALC | IMPRESS | MARKUP | {".pdf"}

_LO_FILTERS = {
    "pdf": "pdf",
    "docx": "docx:MS Word 2007 XML",
    "doc": "doc:MS Word 97",
    "odt": "odt",
    "rtf": "rtf",
    "txt": "txt:Text (encoded):UTF8",
    "html": "html",
    "epub": "epub",
    "xlsx": "xlsx:Calc MS Excel 2007 XML",
    "xls": "xls:MS Excel 97",
    "ods": "ods",
    "csv": "csv:Text - txt - csv (StarCalc):44,34,76,1",
    "pptx": "pptx:Impress MS PowerPoint 2007 XML",
    "ppt": "ppt:MS PowerPoint 97",
    "odp": "odp",
}


def doc_family(path: Path) -> str:
    s = path.suffix.lower()
    if s in WRITER:
        return "writer"
    if s in CALC:
        return "calc"
    if s in IMPRESS:
        return "impress"
    if s in MARKUP:
        return "markup"
    if s == ".pdf":
        return "pdf"
    return "unknown"


def doc_targets(path: Path) -> list[str]:
    fam = doc_family(path)
    t = {
        "writer": ["pdf", "docx", "odt", "rtf", "txt", "html", "epub", "doc", "md"],
        "calc": ["pdf", "xlsx", "ods", "csv", "html", "xls"],
        "impress": ["pdf", "pptx", "odp", "ppt"],
        "markup": ["pdf", "docx", "odt", "html", "epub", "txt", "md"],
        "pdf": ["docx", "txt", "png", "jpg"],
    }.get(fam, [])
    ext = path.suffix.lower().lstrip(".")
    if fam == "writer" and ext not in ("docx", "odt", "html", "htm", "rtf", "txt"):
        t = [x for x in t if x != "md"]
    if not deps.pandoc():
        t = [x for x in t if x not in ("md",)] if fam != "markup" else []
    return [x for x in t if x != ext and not (ext == "htm" and x == "html")]


def _lo_profile() -> str:
    base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "evrak" / "lo-profile"
    base.mkdir(parents=True, exist_ok=True)
    return base.as_uri()


def _csv_infilter(path: Path) -> list[str]:
    """CSV ayırıcısını (virgül / noktalı virgül / sekme) tespit edip LibreOffice'e bildirir."""
    try:
        sample = path.read_bytes()[:20000].decode("utf-8", errors="replace")
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        sep = ord(dialect.delimiter)
    except Exception:
        sep = 9 if path.suffix.lower() == ".tsv" else 44
    return [f"--infilter=CSV:{sep},34,76,1"]


def libreoffice_convert(inputs: list[Path], outdir: Path, fmt: str, ctx: JobContext = _NULL_CTX) -> list[Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    exe = deps.soffice()
    if not exe:
        raise ToolError("LibreOffice kurulu değil: sudo pacman -S libreoffice-fresh")
    if fmt not in _LO_FILTERS:
        raise ToolError(f"LibreOffice ile {fmt} üretilemiyor.")
    outputs = []
    with tempfile.TemporaryDirectory(prefix="evrak-lo-") as td:
        tdp = Path(td)
        n = len(inputs)
        for i, inp in enumerate(inputs):
            ctx.check()
            ctx.progress(i / n, f"Dönüştürülüyor: {inp.name}" + (" (ilk açılış biraz sürebilir)" if i == 0 else ""))
            infilter: list[str] = []
            suf = inp.suffix.lower()
            if suf in (".csv", ".tsv"):
                infilter = _csv_infilter(inp)
            elif suf == ".txt":
                infilter = ["--infilter=Text (encoded):UTF8,LF,,"]
            # Ayrı profil: kullanıcı LibreOffice'i açık tutsa bile dönüşüm çalışır.
            cmd = [exe, f"-env:UserInstallation={_lo_profile()}", "--headless", "--norestore",
                   "--nolockcheck", "--nodefault", *infilter, "--convert-to", _LO_FILTERS[fmt], "--outdir", str(tdp), str(inp)]
            run(cmd, ctx, error_label="LibreOffice")
            produced = [p for p in tdp.iterdir() if p.is_file()]
            if not produced:
                raise ToolError(f"LibreOffice '{inp.name}' dosyasını {fmt.upper()} biçimine çeviremedi "
                                f"(bu dönüşüm türü desteklenmiyor olabilir).")
            primaries = [p for p in produced if p.suffix.lower() == "." + fmt]
            extras = [p for p in produced if p not in primaries]
            if primaries and extras:
                # Örn. HTML çıktısında yanında üretilen görsellerin uzantılarını bozma
                from .naming import unique_dir
                bundle = unique_dir(outdir, inp.stem)
                for p in produced:
                    dest = bundle / (f"{inp.stem}.{fmt}" if p == primaries[0] else p.name)
                    shutil.move(str(p), dest)
                    if p in primaries:
                        outputs.append(dest)
            else:
                for p in (primaries or produced):
                    target = unique_path(outdir, inp.stem, "." + fmt)
                    shutil.move(str(p), target)
                    outputs.append(target)
    return outputs


def _run_pandoc(exe: str, inp: Path, out: Path, to: str, extra: list[str], ctx: JobContext) -> None:
    try:
        run([exe, "--sandbox", *extra, str(inp), "-t", to, "-o", str(out)], ctx, error_label="Pandoc")
    except ToolError as e:
        # Arch/dağıtım Pandoc paketleri DOCX/ODT/EPUB şablonlarını diskten okuduğu için
        # --sandbox altında kod 97 verebilir; boş resource-path + seccomp ile güvenli yedek uygula.
        if "Could not find data file" not in str(e):
            raise
        with tempfile.TemporaryDirectory(prefix="evrak-pd-empty-") as empty_dir:
            run([exe, f"--resource-path={empty_dir}", *extra, str(inp), "-t", to, "-o", str(out)],
                ctx, error_label="Pandoc")


def pandoc_convert(inp: Path, outdir: Path, fmt: str, ctx: JobContext = _NULL_CTX) -> list[Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    exe = deps.pandoc()
    if not exe:
        raise ToolError("Pandoc kurulu değil: sudo pacman -S pandoc-cli")
    if fmt == "pdf":
        # --sandbox ile HTML üretip LibreOffice üzerinden PDF'e çevir (tüm dağıtımlarda güvenli)
        with tempfile.TemporaryDirectory(prefix="evrak-pd-") as td:
            mid = Path(td) / (inp.stem + ".html")
            _run_pandoc(exe, inp, mid, "html", ["--standalone"], ctx)
            return libreoffice_convert([mid], outdir, "pdf", ctx)
    ext = {"md": ".md", "txt": ".txt"}.get(fmt, "." + fmt)
    out = unique_path(outdir, inp.stem, ext)
    to = {"md": "gfm", "txt": "plain"}.get(fmt, fmt)
    extra = ["--standalone"] if fmt == "html" else []
    _run_pandoc(exe, inp, out, to, extra, ctx)
    return [out]


def convert_document(inp: Path, outdir: Path, *, fmt: str, ctx: JobContext = _NULL_CTX) -> list[Path]:
    fam = doc_family(inp)
    if fmt not in doc_targets(inp):
        raise ToolError(f"'{inp.name}' → {fmt.upper()} dönüşümü desteklenmiyor.")
    if fam == "pdf":
        from . import pdf
        if fmt == "docx":
            return pdf.pdf_to_word(inp, unique_path(outdir, inp.stem, ".docx"), ctx=ctx)
        if fmt == "txt":
            return pdf.pdf_to_text(inp, unique_path(outdir, inp.stem, ".txt"), ctx=ctx)
        return pdf.pdf_to_images(inp, outdir, fmt=fmt, dpi=150, ctx=ctx)
    if fam == "markup" or fmt == "md":
        return pandoc_convert(inp, outdir, fmt, ctx)
    return libreoffice_convert([inp], outdir, fmt, ctx)


# ================================================================ SES / VİDEO

MEDIA_INPUTS = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".wmv", ".flv", ".mpg", ".mpeg", ".ts",
                ".mts", ".m2ts", ".3gp", ".ogv", ".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg", ".opus",
                ".wma", ".aiff", ".aif", ".alac", ".amr", ".ac3", ".dts", ".mka", ".gif"}


@dataclass(frozen=True)
class Preset:
    key: str
    label: str
    ext: str
    kind: str          # video | audio | gif
    note: str = ""


PRESETS = [
    Preset("mp4_h264", "MP4 · H.264 (her yerde açılır)", ".mp4", "video", "En uyumlu: telefon, TV, WhatsApp, web"),
    Preset("mp4_h265", "MP4 · H.265/HEVC (yarı boyut)", ".mp4", "video", "Aynı kalitede ~%40-50 daha küçük"),
    Preset("mkv_av1", "MKV · AV1 + Opus (en küçük)", ".mkv", "video", "En verimli codec; eski cihazlar açamayabilir"),
    Preset("webm_vp9", "WebM · VP9 + Opus (web)", ".webm", "video", "Tarayıcılar için ideal"),
    Preset("remux_mp4", "MP4'e taşı (yeniden kodlama yok)", ".mp4", "video", "Anında; kalite kaybı yok, codec uyumluysa"),
    Preset("remux_mkv", "MKV'ye taşı (yeniden kodlama yok)", ".mkv", "video", "Anında; her codec'i kabul eder"),
    Preset("gif", "GIF (animasyon)", ".gif", "gif", "Kısa klipler için; 480px, 12 fps"),
    Preset("mp3", "MP3", ".mp3", "audio", "Her cihazda çalar"),
    Preset("m4a", "M4A · AAC", ".m4a", "audio", "Apple cihazlar için ideal"),
    Preset("opus", "Opus", ".opus", "audio", "Aynı boyutta en iyi kalite"),
    Preset("flac", "FLAC (kayıpsız)", ".flac", "audio", "Kalite kaybı yok, WAV'ın yarısı"),
    Preset("wav", "WAV (sıkıştırılmamış)", ".wav", "audio", "Düzenleme yazılımları için"),
    Preset("ogg", "OGG · Vorbis", ".ogg", "audio", ""),
]
PRESET_MAP = {p.key: p for p in PRESETS}

_Q = {  # kalite: (yüksek, orta, düşük)
    "x264": (18, 23, 28), "x265": (20, 26, 30), "vp9": (24, 32, 38), "av1": (26, 33, 40),
    "nvenc": (19, 25, 31), "vaapi": (20, 25, 31),
    "aac": ("192k", "160k", "96k"), "opus": ("160k", "112k", "64k"), "mp3": ("0", "2", "5"),
    "vorbis": ("7", "5", "3"),
}
QUALITY_LEVELS = ["high", "medium", "low"]


def parse_time(s: str) -> float | None:
    s = (s or "").strip().replace(",", ".")
    if not s:
        return None
    try:
        parts = [float(x) for x in s.split(":")]
    except ValueError:
        raise ToolError(f"Geçersiz zaman: '{s}'. Örnek: 1:30 veya 00:01:30 veya 90")
    sec = 0.0
    for p in parts:
        sec = sec * 60 + p
    return sec


def probe(path: Path) -> dict:
    exe = deps.ffprobe()
    if not exe:
        raise ToolError("FFmpeg kurulu değil: sudo pacman -S ffmpeg")
    try:
        out = subprocess.run([exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                              *_FF_PROTOCOLS, "-i", str(path)],
                             capture_output=True, text=True, timeout=60, **_preexec_kwargs())
        data = json.loads(out.stdout or "{}")
    except Exception as e:
        raise ToolError(f"'{path.name}' okunamadı: {e}")
    if not data.get("streams"):
        raise ToolError(f"'{path.name}' ses/video dosyası değil ya da bozuk.")
    streams = data["streams"]
    video = [s for s in streams if s.get("codec_type") == "video"
             and not (s.get("disposition") or {}).get("attached_pic")]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    try:
        duration = float(data.get("format", {}).get("duration") or 0)
    except ValueError:
        duration = 0.0
    return {"video": video, "audio": audio, "duration": duration, "raw": data}


@functools.lru_cache(maxsize=None)
def _hw_available(kind: str) -> bool:
    """Kodlayıcı derlemede olsa bile GPU yoksa çalışmaz: tek karelik gerçek bir deneme yapar."""
    if kind == "vaapi" and not sys.platform.startswith("linux"):
        return False
    enc = deps.ffmpeg_encoders()
    if kind == "nvenc":
        if "h264_nvenc" not in enc:
            return False
        test = ["-c:v", "h264_nvenc"]
        pre: list[str] = []
        vf: list[str] = []
    elif kind == "vaapi":
        if "h264_vaapi" not in enc or not Path("/dev/dri/renderD128").exists():
            return False
        pre = ["-vaapi_device", "/dev/dri/renderD128"]
        vf = ["-vf", "format=nv12,hwupload"]
        test = ["-c:v", "h264_vaapi"]
    else:
        return False
    cmd = [deps.ffmpeg(), "-hide_banner", "-v", "error", *pre, "-f", "lavfi", "-i",
           "color=c=black:s=256x256:d=0.1", "-frames:v", "1", *vf, *test, "-f", "null", "-"]
    try:
        return subprocess.run(cmd, capture_output=True, timeout=3,
                              **_preexec_kwargs()).returncode == 0
    except Exception:
        return False


def warm_hw_async() -> None:
    """Donanım hızlandırma taramasını arayüzü dondurmadan arka planda önbelleğe alır."""
    import threading
    if not deps.ffmpeg():
        return
    threading.Thread(target=hw_choices, daemon=True, name="evrak-hw-probe").start()


def hw_choices() -> list[tuple[str, str]]:
    out = [("none", "Kapalı (işlemci)")]
    if _hw_available("vaapi"):
        out.append(("vaapi", "VAAPI (AMD / Intel GPU)"))
    if _hw_available("nvenc"):
        out.append(("nvenc", "NVENC (NVIDIA GPU)"))
    return out


def build_ffmpeg_cmd(inp: Path, out: Path, preset: Preset, *, quality: str = "medium", height: int = 0,
                     start: float | None = None, end: float | None = None, hw: str = "none",
                     info: dict | None = None) -> list[str]:
    qi = QUALITY_LEVELS.index(quality)
    cmd = [deps.ffmpeg(), "-hide_banner", "-nostdin", "-y", "-progress", "pipe:1", "-nostats"]
    if hw == "vaapi" and preset.key in ("mp4_h264", "mp4_h265", "mkv_av1"):
        cmd += ["-vaapi_device", "/dev/dri/renderD128"]
    if start:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += [*_FF_PROTOCOLS, "-i", str(inp)]
    if end is not None:
        cmd += ["-t", f"{max(0.01, end - (start or 0)):.3f}"]

    has_audio = bool(info and info["audio"])
    vf: list[str] = []
    if height and preset.kind == "video" and not preset.key.startswith("remux"):
        vf.append(f"scale=-2:'min({height},ih)'")
    if preset.kind == "video" and not preset.key.startswith("remux"):
        # Tek sayılı boyutlarda (ör. bazı GIF/ekran kayıtları) H.264/H.265 yuv420p çökmesini önler
        vf.append("pad=ceil(iw/2)*2:ceil(ih/2)*2")

    k = preset.key
    if k.startswith("remux"):
        cmd += ["-map", "0", "-c", "copy"]
        if k == "remux_mp4":
            cmd += ["-map", "-0:s", "-map", "-0:d", "-movflags", "+faststart"]
    elif preset.kind == "audio":
        cmd += ["-map", "0:a:0", "-vn", "-sn"]
        if k == "mp3":
            cmd += ["-c:a", "libmp3lame", "-q:a", _Q["mp3"][qi]]
        elif k == "m4a":
            cmd += ["-c:a", "aac", "-b:a", _Q["aac"][qi], "-movflags", "+faststart"]
        elif k == "opus":
            cmd += ["-c:a", "libopus", "-b:a", _Q["opus"][qi]]
        elif k == "flac":
            cmd += ["-c:a", "flac", "-compression_level", "8"]
        elif k == "wav":
            cmd += ["-c:a", "pcm_s16le"]
        elif k == "ogg":
            cmd += ["-c:a", "libvorbis", "-q:a", _Q["vorbis"][qi]]
    elif preset.kind == "gif":
        w = {0: 480, 1: 480, 2: 320}[qi] if not height else -1
        scale = f"scale={w}:-1:flags=lanczos" if w != -1 else f"scale=-1:{height}:flags=lanczos"
        fps = {0: 15, 1: 12, 2: 10}[qi]
        cmd += ["-an", "-filter_complex",
                f"[0:v:0]fps={fps},{scale},split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4",
                "-loop", "0"]
    else:  # video
        if k == "mkv_av1":
            sub_streams = [s for s in (info or {}).get("raw", {}).get("streams", [])
                           if s.get("codec_type") == "subtitle"]
            sub_codecs = {(s.get("codec_name") or "").lower() for s in sub_streams}
            cmd += ["-map", "0:v:0", "-map", "0:a?"]
            if sub_streams:
                cmd += ["-map", "0:s?"]
                # MP4 mov_text altyazıları MKV'ye kopyalanamaz; SRT'ye çevir
                cmd += ["-c:s", "srt" if "mov_text" in sub_codecs else "copy"]
        else:
            cmd += ["-map", "0:v:0", "-map", "0:a:0?", "-sn"]
        if hw == "vaapi" and k in ("mp4_h264", "mp4_h265", "mkv_av1"):
            vf.append("format=nv12")
            vf.append("hwupload")
            codec = {"mp4_h264": "h264_vaapi", "mp4_h265": "hevc_vaapi", "mkv_av1": "av1_vaapi"}[k]
            cmd += ["-c:v", codec, "-rc_mode", "CQP", "-qp", str(_Q["vaapi"][qi])]
        elif hw == "nvenc" and k in ("mp4_h264", "mp4_h265", "mkv_av1"):
            codec = {"mp4_h264": "h264_nvenc", "mp4_h265": "hevc_nvenc", "mkv_av1": "av1_nvenc"}[k]
            cmd += ["-c:v", codec, "-preset", "p5", "-rc", "vbr", "-cq", str(_Q["nvenc"][qi]), "-b:v", "0"]
            if k == "mp4_h264":
                cmd += ["-pix_fmt", "yuv420p"]
        elif k == "mp4_h264":
            cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", str(_Q["x264"][qi]), "-pix_fmt", "yuv420p"]
        elif k == "mp4_h265":
            cmd += ["-c:v", "libx265", "-preset", "medium", "-crf", str(_Q["x265"][qi]),
                    "-pix_fmt", "yuv420p", "-x265-params", "log-level=error"]
        elif k == "mkv_av1":
            cmd += ["-c:v", "libsvtav1", "-preset", "8", "-crf", str(_Q["av1"][qi]), "-pix_fmt", "yuv420p10le"]
        elif k == "webm_vp9":
            cmd += ["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", str(_Q["vp9"][qi]), "-row-mt", "1",
                    "-deadline", "good", "-cpu-used", "3", "-pix_fmt", "yuv420p"]
        if k == "mp4_h265":
            cmd += ["-tag:v", "hvc1"]
        if vf:
            cmd += ["-vf", ",".join(vf)]
        if has_audio:
            if k in ("mp4_h264", "mp4_h265"):
                cmd += ["-c:a", "aac", "-b:a", _Q["aac"][qi]]
            else:
                cmd += ["-c:a", "libopus", "-b:a", _Q["opus"][qi]]
        if out.suffix == ".mp4":
            cmd += ["-movflags", "+faststart"]
    cmd.append(str(out))
    return cmd


def convert_media(inp: Path, outdir: Path, *, preset: str, quality: str = "medium", height: int = 0,
                  start: str = "", end: str = "", hw: str = "none", ctx: JobContext = _NULL_CTX) -> list[Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    if not deps.ffmpeg():
        raise ToolError("FFmpeg kurulu değil: sudo pacman -S ffmpeg")
    p = PRESET_MAP[preset]
    info = probe(inp)
    if p.kind in ("video", "gif") and not info["video"] and not p.key.startswith("remux"):
        raise ToolError(f"'{inp.name}' içinde görüntü yok; ses biçimlerinden birini seç.")
    if p.kind == "audio" and not info["audio"]:
        raise ToolError(f"'{inp.name}' içinde ses yok.")
    t0, t1 = parse_time(start), parse_time(end)
    if t1 is not None and t1 <= (t0 or 0):
        raise ToolError("Bitiş zamanı başlangıçtan sonra olmalı.")
    total = (t1 if t1 is not None else info["duration"]) - (t0 or 0)

    stem = inp.stem
    if p.ext.lower() == inp.suffix.lower():
        stem += " (dönüştürülmüş)"
    out = unique_path(outdir, stem, p.ext)

    def on_out(line: str):
        if line.startswith(("out_time_us=", "out_time_ms=")) and total > 0:
            try:
                us = int(line.split("=", 1)[1])
            except ValueError:
                return
            done = us / 1e6
            ctx.progress(done / total, f"{_fmt_t(done)} / {_fmt_t(total)}")

    def attempt(hw_mode: str):
        tmp = temp_sibling(out, out.suffix)
        cmd = build_ffmpeg_cmd(inp, tmp, p, quality=quality, height=height, start=t0, end=t1,
                               hw=hw_mode, info=info)
        try:
            run(cmd, ctx, on_stdout=on_out, error_label="FFmpeg")
            finalize(tmp, out)
        finally:
            tmp.unlink(missing_ok=True)

    ctx.progress(0 if total > 0 else None, "Başlıyor…")
    if hw != "none" and p.kind == "video" and not p.key.startswith("remux"):
        try:
            attempt(hw)
        except ToolError as e:
            ctx.log(f"Donanım hızlandırma çalışmadı, işlemciyle devam ediliyor. ({str(e).splitlines()[-1][:120]})")
            attempt("none")
    else:
        attempt("none")
    a, b = inp.stat().st_size, out.stat().st_size
    from .naming import human_size
    ctx.log(f"{inp.name} → {out.name} ({human_size(a)} → {human_size(b)})")
    return [out]


def _fmt_t(sec: float) -> str:
    sec = max(0, int(sec))
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"

"""PDF işlemleri. Arayüzden bağımsızdır; her fonksiyon üretilen dosya yollarını döndürür."""
from __future__ import annotations

import base64
import io
import math
import os
import re
import secrets
import shutil
import sys
import tempfile
from pathlib import Path

import pymupdf

from . import deps, fonts
from .context import JobContext
from .errors import ToolError
from .naming import finalize, human_size, temp_sibling, unique_dir, unique_path
from .proc import run
from .ranges import parse_range_groups, parse_ranges

pymupdf.TOOLS.mupdf_display_errors(False)

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff",
              ".heic", ".heif", ".avif", ".jxl", ".ico"}

_NULL_CTX = JobContext()

_MAX_IMAGE_PIXELS = 90_000_000
_MAX_RASTER_PIXELS = 75_000_000


# ---------------------------------------------------------------- yardımcılar

def open_pdf(path: Path | str, password: str | None = None) -> pymupdf.Document:
    path = Path(path)
    try:
        doc = pymupdf.open(path)
    except Exception as e:
        raise ToolError(f"'{path.name}' açılamadı: bozuk ya da PDF değil ({e}).")
    if not doc.is_pdf:
        doc.close()
        raise ToolError(f"'{path.name}' bir PDF dosyası değil.")
    if doc.needs_pass:
        if password and doc.authenticate(password):
            return doc
        doc.close()
        raise ToolError(f"'{path.name}' parola korumalı. Önce 'Parola Kaldır' aracını kullan.")
    if doc.page_count == 0:
        doc.close()
        raise ToolError(f"'{path.name}' içinde hiç sayfa yok.")
    return doc


def save_pdf(doc: pymupdf.Document, out: Path, *, garbage: int = 3, extra: dict | None = None) -> Path:
    """Geçici dosyaya yazıp atomik olarak taşır: yarım kalmış çıktı bırakmaz."""
    out = Path(out)
    tmp = temp_sibling(out)
    kwargs = dict(garbage=garbage, deflate=True)
    if extra:
        kwargs.update(extra)
    try:
        try:
            doc.save(tmp, **kwargs)
        except TypeError:
            # Eski PyMuPDF bazı anahtarları tanımayabilir.
            doc.save(tmp, garbage=garbage, deflate=True)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    return finalize(tmp, out)


def _stem(p: Path | str) -> str:
    return Path(p).stem


def _register_heif() -> None:
    try:
        import pillow_heif  # type: ignore
        pillow_heif.register_heif_opener()
    except Exception:
        pass


def _check_pixels(im, name: str) -> None:
    """Pillow yalnızca sınırın iki katında hata verir; piksel verisi çözülmeden önce kesin denetle."""
    if im.width * im.height > _MAX_IMAGE_PIXELS:
        raise ToolError(f"'{name}' güvenlik sınırını aşacak kadar büyük (çok fazla piksel).")


def _safe_pixmap(page: pymupdf.Page, dpi: int, alpha: bool = False) -> pymupdf.Pixmap:
    """Sayfayı görsele çevirir; dev sayfa boyutlarının belleği tüketmesini engeller."""
    pixels = page.rect.get_area() * (dpi / 72.0) ** 2
    if not pixels <= _MAX_RASTER_PIXELS:
        raise ToolError(f"Sayfa {page.number + 1}: {dpi} DPI için çok büyük "
                        f"(~{pixels / 1e6:.0f} MP, sınır {_MAX_RASTER_PIXELS // 1_000_000} MP). Daha düşük DPI seç.")
    return page.get_pixmap(dpi=dpi, alpha=alpha)


def image_to_pdf_bytes(path: Path, *, max_side: int = 0, quality: int = 92,
                       strip_meta: bool = False) -> tuple[bytes, int, int, float]:
    """Görseli PDF'e gömülecek baytlara çevirir: (veri, genişlik, yükseklik, dpi).

    EXIF yönünü uygular (telefon fotoğrafları yan çıkmasın). JPEG ve yönü doğru
    olanlar, boyutlandırma veya EXIF silme istenmiyorsa yeniden sıkıştırılmadan gömülür.
    """
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = _MAX_IMAGE_PIXELS
    try:
        return _encode_image(path, max_side=max_side, quality=quality, strip_meta=strip_meta)
    except Image.DecompressionBombError:
        raise ToolError(f"'{path.name}' güvenlik sınırını aşacak kadar büyük (çok fazla piksel).")


def _encode_image(path: Path, *, max_side: int, quality: int,
                  strip_meta: bool) -> tuple[bytes, int, int, float]:
    from PIL import Image, ImageOps

    _register_heif()
    try:
        im = Image.open(path)
    except Image.DecompressionBombError:
        raise
    except Exception as e:
        raise ToolError(f"'{path.name}' görsel olarak açılamadı ({e}).")
    with im:
        _check_pixels(im, path.name)
        dpi = 96.0
        try:
            d = im.info.get("dpi")
            if d and d[0] and 30 <= float(d[0]) <= 1200:
                dpi = float(d[0])
        except Exception:
            pass
        orientation = 1
        try:
            orientation = im.getexif().get(0x0112, 1) or 1
        except Exception:
            pass
        fmt = (im.format or "").upper()
        needs_resize = bool(max_side and max(im.size) > max_side)
        if (fmt == "JPEG" and orientation == 1 and im.mode in ("RGB", "L", "CMYK")
                and not needs_resize and not strip_meta and quality >= 92):
            return path.read_bytes(), im.width, im.height, dpi
        if getattr(im, "n_frames", 1) > 1:
            im.seek(0)
        im = ImageOps.exif_transpose(im)
        if strip_meta:
            # JPEG/PNG yazıcıları yorum ve ICC verisini im.info'dan sessizce kopyalar.
            im.info = {k: v for k, v in im.info.items() if k == "transparency"}
        if max_side and max(im.size) > max_side:
            im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        lossy = fmt in ("JPEG", "HEIF", "AVIF", "WEBP", "MPO")
        buf = io.BytesIO()
        if lossy and im.mode not in ("RGBA", "LA", "P"):
            im.convert("RGB").save(buf, "JPEG", quality=max(10, min(100, int(quality))), optimize=True)
        else:
            if im.mode not in ("RGB", "RGBA", "L", "LA"):
                im = im.convert("RGBA" if "A" in im.getbands() or im.mode == "P" else "RGB")
            im.save(buf, "PNG", optimize=False, compress_level=6)
        return buf.getvalue(), im.width, im.height, dpi


def _image_as_pdf(path: Path) -> pymupdf.Document:
    data, w, h, dpi = image_to_pdf_bytes(path)
    doc = pymupdf.open()
    wpt, hpt = w * 72 / dpi, h * 72 / dpi
    page = doc.new_page(width=wpt, height=hpt)
    page.insert_image(page.rect, stream=data)
    return doc


# ---------------------------------------------------------------- birleştir

def merge(inputs: list[Path], out: Path, *, bookmarks: bool = True,
          ctx: JobContext = _NULL_CTX) -> list[Path]:
    if len(inputs) < 1:
        raise ToolError("Birleştirmek için en az bir dosya ekle.")
    result = pymupdf.open()
    toc: list[list] = []
    n = len(inputs)
    for i, p in enumerate(inputs):
        ctx.check()
        ctx.progress(i / n, f"Ekleniyor: {p.name}")
        src = _image_as_pdf(p) if p.suffix.lower() in IMAGE_EXTS else open_pdf(p)
        offset = result.page_count
        result.insert_pdf(src, links=True, annots=True)
        if bookmarks:
            toc.append([1, p.stem, offset + 1])
            try:
                for lvl, title, page, *_ in src.get_toc(simple=True):
                    if page >= 1:
                        toc.append([lvl + 1, title, page + offset])
            except Exception:
                pass
        src.close()
    if bookmarks and toc:
        try:
            result.set_toc(toc)
        except Exception:
            try:
                result.set_toc([t for t in toc if t[0] == 1])
            except Exception:
                pass
    ctx.progress(0.95, "Kaydediliyor…")
    save_pdf(result, out)
    result.close()
    ctx.log(f"{n} dosya birleştirildi → {out.name}")
    return [out]


# ---------------------------------------------------------------- böl / seç / sil

def _subset(src_path: Path, pages: list[int], out: Path) -> Path:
    doc = open_pdf(src_path)
    doc.select(pages)
    save_pdf(doc, out)
    doc.close()
    return out


def _save_group(src: pymupdf.Document, pages: list[int], out: Path) -> Path:
    part = pymupdf.open()
    try:
        # Ardışık aralıkları tek insert_pdf çağrısıyla ekle (çok daha hızlı)
        i = 0
        while i < len(pages):
            start = pages[i]
            end = start
            while i + 1 < len(pages) and pages[i + 1] == end + 1:
                i += 1
                end = pages[i]
            part.insert_pdf(src, from_page=start, to_page=end)
            i += 1
        save_pdf(part, out)
    finally:
        part.close()
    return out


def split(inp: Path, outdir: Path, *, mode: str = "each", spec: str = "", every: int = 1,
          ctx: JobContext = _NULL_CTX) -> list[Path]:
    src = open_pdf(inp)
    try:
        count = src.page_count
        if mode == "each":
            groups = [[i] for i in range(count)]
        elif mode == "every":
            every = max(1, int(every))
            groups = [list(range(i, min(i + every, count))) for i in range(0, count, every)]
        elif mode == "ranges":
            groups = parse_range_groups(spec, count)
        else:
            raise ToolError(f"Bilinmeyen bölme modu: {mode}")
        if len(groups) == 1 and len(groups[0]) == count:
            raise ToolError("Bu ayarlarla belge bölünmüyor (tek parça çıkar).")
        target = unique_dir(outdir, f"{inp.stem} - bölünmüş") if len(groups) > 3 else outdir
        target.mkdir(parents=True, exist_ok=True)
        width = len(str(count))
        outputs = []
        for gi, g in enumerate(groups):
            ctx.check()
            ctx.progress(gi / len(groups), f"Parça {gi + 1}/{len(groups)}")
            if len(g) == 1:
                label = f"s{g[0] + 1:0{width}d}"
            elif g == list(range(g[0], g[-1] + 1)):
                label = f"s{g[0] + 1:0{width}d}-{g[-1] + 1:0{width}d}"
            else:
                label = f"parça{gi + 1}"
            outputs.append(_save_group(src, g, unique_path(target, f"{inp.stem}_{label}", ".pdf")))
    finally:
        src.close()
    ctx.log(f"{inp.name}: {len(outputs)} parçaya bölündü.")
    return outputs


def extract_pages(inp: Path, out: Path, *, spec: str, ctx: JobContext = _NULL_CTX) -> list[Path]:
    doc = open_pdf(inp)
    pages = parse_ranges(spec, doc.page_count)
    doc.close()
    _subset(inp, pages, out)
    ctx.log(f"{inp.name}: {len(pages)} sayfa alındı.")
    return [out]


def delete_pages(inp: Path, out: Path, *, spec: str, ctx: JobContext = _NULL_CTX) -> list[Path]:
    if not spec.strip():
        raise ToolError("Silinecek sayfaları yaz. Örnek: 2, 5-7")
    doc = open_pdf(inp)
    remove = set(parse_ranges(spec, doc.page_count))
    keep = [i for i in range(doc.page_count) if i not in remove]
    doc.close()
    if not keep:
        raise ToolError("Tüm sayfalar silinemez.")
    _subset(inp, keep, out)
    ctx.log(f"{inp.name}: {len(remove)} sayfa silindi, {len(keep)} sayfa kaldı.")
    return [out]


def rotate(inp: Path, out: Path, *, angle: int, spec: str = "", ctx: JobContext = _NULL_CTX) -> list[Path]:
    doc = open_pdf(inp)
    pages = sorted(set(parse_ranges(spec, doc.page_count)))
    for i in pages:
        page = doc[i]
        page.set_rotation((page.rotation + angle) % 360)
    save_pdf(doc, out)
    doc.close()
    return [out]


# ---------------------------------------------------------------- sıkıştır

_GS_PRESETS = {
    # ad: (PDFSETTINGS, renkli/gri görsel dpi)
    "balanced": ("/ebook", 150),
    "strong": ("/screen", 96),
    "ultra": ("/screen", 72),
    "print": ("/printer", 300),
}


def _lossless(inp: Path, out: Path) -> None:
    doc = open_pdf(inp)
    save_pdf(doc, out, garbage=4, extra=dict(clean=True, deflate_images=True,
                                             deflate_fonts=True, use_objstms=1))
    doc.close()


def _gs_compress(inp: Path, out: Path, preset: str, ctx: JobContext) -> None:
    settings, dpi = _GS_PRESETS[preset]
    total = None
    try:
        with pymupdf.open(inp) as d:
            total = d.page_count
    except Exception:
        pass

    def on_out(line: str):
        m = re.match(r"Page (\d+)", line)
        if m and total:
            ctx.progress(int(m.group(1)) / total, f"Sayfa {m.group(1)}/{total}")

    # Ghostscript -sOutputFile içindeki '%' işaretini sayfa numarası kalıbı sayar ('50%off.pdf');
    # bu yüzden kullanıcı dosya adını içermeyen sabit bir yola yazılır.
    with tempfile.TemporaryDirectory(prefix="evrak-gs-") as td:
        tmp = Path(td) / "gs_out.pdf"
        cmd = [deps.ghostscript(), "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.6",
               f"-dPDFSETTINGS={settings}", "-dNOPAUSE", "-dBATCH", "-dSAFER",
               "-dDetectDuplicateImages=true", "-dCompressFonts=true", "-dSubsetFonts=true",
               "-dDownsampleColorImages=true", "-dDownsampleGrayImages=true",
               "-dColorImageDownsampleType=/Bicubic", "-dGrayImageDownsampleType=/Bicubic",
               f"-dColorImageResolution={dpi}", f"-dGrayImageResolution={dpi}",
               "-dColorImageDownsampleThreshold=1.1", "-dGrayImageDownsampleThreshold=1.1",
               f"-sOutputFile={tmp}", str(inp)]
        run(cmd, ctx, on_stdout=on_out, error_label="Ghostscript")
        # Ghostscript'in ürettiği dosyayı yeniden yazarak nesne akışlarıyla biraz daha küçült.
        doc = pymupdf.open(tmp)
        try:
            if doc.page_count == 0:
                raise ToolError("Ghostscript boş çıktı üretti.")
            save_pdf(doc, out, garbage=4, extra=dict(use_objstms=1))
        finally:
            doc.close()


def _pymupdf_images(inp: Path, out: Path, preset: str) -> None:
    _, dpi = _GS_PRESETS[preset]
    doc = open_pdf(inp)
    try:
        if hasattr(doc, "rewrite_images"):
            doc.rewrite_images(dpi_threshold=int(dpi * 1.1), dpi_target=dpi,
                               quality={"ultra": 50, "strong": 60, "balanced": 75, "print": 85}[preset])
        save_pdf(doc, out, garbage=4, extra=dict(clean=True, use_objstms=1))
    finally:
        doc.close()


def compress(inp: Path, out: Path, *, level: str = "balanced", skip_if_not_smaller: bool = False,
             ctx: JobContext = _NULL_CTX) -> list[Path]:
    """level: lossless | print | balanced | strong | ultra"""
    before = inp.stat().st_size
    open_pdf(inp).close()  # parola / bozukluk kontrolü
    ctx.progress(None, "Sıkıştırılıyor…")
    if level == "lossless":
        _lossless(inp, out)
    elif deps.ghostscript():
        try:
            _gs_compress(inp, out, level, ctx)
        except ToolError as e:
            ctx.log(f"Ghostscript hata verdi, yedek yöntem kullanıldı: {str(e).splitlines()[0]}")
            _pymupdf_images(inp, out, level)
    else:
        _pymupdf_images(inp, out, level)
    after = out.stat().st_size
    if after >= before and level != "lossless":
        # Kayıplı mod küçültmediyse kayıpsız optimizasyonu bir kez dene.
        _lossless(inp, out)
        after = out.stat().st_size
    if after >= before:
        if skip_if_not_smaller:
            out.unlink(missing_ok=True)
            ctx.log(f"{inp.name}: zaten iyi sıkıştırılmış ({human_size(before)}); gereksiz kopya oluşturulmadı.")
            return []
        shutil.copyfile(inp, out)
        ctx.log(f"{inp.name}: zaten iyi sıkıştırılmış; küçültülemedi ({human_size(before)}).")
        return [out]
    pct = (1 - after / before) * 100
    ctx.log(f"{inp.name}: {human_size(before)} → {human_size(after)} (%{pct:.0f} küçüldü)")
    return [out]


# ---------------------------------------------------------------- görsel dönüşümleri

def pdf_to_images(inp: Path, outdir: Path, *, fmt: str = "png", dpi: int = 150, quality: int = 90,
                  spec: str = "", ctx: JobContext = _NULL_CTX) -> list[Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    doc = open_pdf(inp)
    pages = parse_ranges(spec, doc.page_count)
    target = unique_dir(outdir, f"{inp.stem} - görseller") if len(pages) > 1 else outdir
    width = len(str(doc.page_count))
    outputs = []
    ext = {"jpg": ".jpg", "png": ".png", "webp": ".webp", "tiff": ".tiff"}[fmt]
    for n, i in enumerate(pages):
        ctx.check()
        ctx.progress(n / len(pages), f"Sayfa {i + 1} işleniyor")
        try:
            pix = _safe_pixmap(doc[i], dpi)
        except ToolError:
            doc.close()
            raise
        name = f"{inp.stem}_s{i + 1:0{width}d}" if len(pages) > 1 else f"{inp.stem}_s{i + 1}"
        path = unique_path(target, name, ext)
        if fmt == "jpg":
            pix.save(str(path), jpg_quality=quality)
        elif fmt == "png":
            pix.save(str(path))
        elif fmt == "webp":
            pix.pil_save(str(path), format="WEBP", quality=quality, method=4)
        else:
            pix.pil_save(str(path), format="TIFF", compression="tiff_deflate", dpi=(dpi, dpi))
        outputs.append(path)
    doc.close()
    ctx.log(f"{inp.name}: {len(outputs)} görsel üretildi ({dpi} DPI).")
    return outputs


_PAGE_SIZES = {"a4": (595.28, 841.89), "letter": (612, 792), "a5": (419.53, 595.28)}


def images_to_pdf(inputs: list[Path], out: Path, *, page_size: str = "fit", orientation: str = "auto",
                  margin_mm: float = 0, max_side: int = 0, quality: int = 92, strip_meta: bool = False,
                  ctx: JobContext = _NULL_CTX) -> list[Path]:
    if not inputs:
        raise ToolError("En az bir görsel ekle.")
    doc = pymupdf.open()
    margin = margin_mm * 72 / 25.4
    for i, p in enumerate(inputs):
        ctx.check()
        ctx.progress(i / len(inputs), f"Ekleniyor: {p.name}")
        if p.suffix.lower() == ".pdf":
            src = open_pdf(p)
            doc.insert_pdf(src)
            src.close()
            continue
        data, w, h, dpi = image_to_pdf_bytes(p, max_side=max_side, quality=quality, strip_meta=strip_meta)
        if page_size == "fit":
            pw, ph = w * 72 / dpi + 2 * margin, h * 72 / dpi + 2 * margin
        else:
            pw, ph = _PAGE_SIZES[page_size]
            landscape = (w > h) if orientation == "auto" else (orientation == "landscape")
            if landscape:
                pw, ph = ph, pw
        page = doc.new_page(width=pw, height=ph)
        rect = pymupdf.Rect(margin, margin, pw - margin, ph - margin)
        page.insert_image(rect, stream=data, keep_proportion=True)
    ctx.progress(0.95, "Kaydediliyor…")
    save_pdf(doc, out)
    doc.close()
    ctx.log(f"{len(inputs)} görsel → {out.name}")
    return [out]


def extract_images(inp: Path, outdir: Path, *, min_px: int = 64, ctx: JobContext = _NULL_CTX) -> list[Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    doc = open_pdf(inp)
    seen: set[int] = set()
    items = []
    for pno in range(doc.page_count):
        for img in doc.get_page_images(pno, full=True):
            xref, smask = img[0], img[1]
            if xref not in seen:
                seen.add(xref)
                items.append((pno, xref, smask))
    if not items:
        doc.close()
        raise ToolError(f"'{inp.name}' içinde gömülü görsel yok (taranmış sayfa da olabilir; o zaman 'PDF → Görsel' kullan).")
    target = unique_dir(outdir, f"{inp.stem} - görseller")
    outputs = []
    for n, (pno, xref, smask) in enumerate(items):
        ctx.check()
        ctx.progress(n / len(items), f"Görsel {n + 1}/{len(items)}")
        try:
            if smask:
                pix = pymupdf.Pixmap(doc, xref)
                mask = pymupdf.Pixmap(doc, smask)
                if pix.alpha:
                    pix = pymupdf.Pixmap(pix, 0)
                pix = pymupdf.Pixmap(pix, mask)
                if min(pix.width, pix.height) < min_px:
                    continue
                if pix.colorspace and pix.colorspace.n > 3:
                    pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                path = unique_path(target, f"s{pno + 1}_{xref}", ".png")
                pix.save(str(path))
            else:
                info = doc.extract_image(xref)
                if not info or min(info["width"], info["height"]) < min_px:
                    continue
                ext = info["ext"]
                data = info["image"]
                if ext not in ("png", "jpg", "jpeg", "jp2", "jpx", "tiff", "bmp", "gif"):
                    pix = pymupdf.Pixmap(doc, xref)
                    if pix.colorspace and pix.colorspace.n > 3:
                        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                    data, ext = pix.tobytes("png"), "png"
                path = unique_path(target, f"s{pno + 1}_{xref}", "." + ext)
                path.write_bytes(data)
            outputs.append(path)
        except Exception:
            continue
    doc.close()
    if not outputs:
        try:
            target.rmdir()
        except OSError:
            pass
        raise ToolError(f"{min_px} pikselden büyük görsel bulunamadı.")
    ctx.log(f"{inp.name}: {len(outputs)} görsel çıkarıldı.")
    return outputs


# ---------------------------------------------------------------- metin / word

def pdf_to_text(inp: Path, out: Path, *, page_markers: bool = True, ctx: JobContext = _NULL_CTX) -> list[Path]:
    doc = open_pdf(inp)
    parts = []
    empty = 0
    for i, page in enumerate(doc):
        ctx.check()
        ctx.progress(i / doc.page_count)
        text = page.get_text("text", sort=True).strip()
        if not text:
            empty += 1
        parts.append((f"──── Sayfa {i + 1} ────\n" if page_markers else "") + text)
    tmp = temp_sibling(out)
    tmp.write_text("\n\n".join(parts) + "\n", encoding="utf-8")
    finalize(tmp, out)
    if empty == doc.page_count:
        ctx.log(f"{inp.name}: hiç metin yok, taranmış bir belge olabilir. Önce OCR uygula.")
    elif empty:
        ctx.log(f"{inp.name}: {empty} sayfada metin bulunamadı (taranmış olabilir).")
    doc.close()
    return [out]


def text_ratio(inp: Path, sample: int = 8) -> float:
    """İlk sayfalarda metin bulunan sayfa oranı (taranmış belge tespiti)."""
    doc = open_pdf(inp)
    n = min(sample, doc.page_count)
    with_text = sum(1 for i in range(n) if len(doc[i].get_text("text").strip()) > 20)
    doc.close()
    return with_text / n if n else 0.0


def pdf_to_word(inp: Path, out: Path, *, ctx: JobContext = _NULL_CTX) -> list[Path]:
    if not deps.has_module("pdf2docx"):
        raise ToolError("PDF → Word için 'pdf2docx' kurulu değil (install.sh bunu kurar).")
    if text_ratio(inp) < 0.3:
        ctx.log(f"{inp.name}: Belge taranmış görünüyor. Word'de düzenlenebilir metin için önce OCR uygula.")
    tmp = temp_sibling(out, "docx")

    def on_out(line: str):
        m = re.match(r"PROGRESS (\d+) (\d+)", line)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            ctx.progress(a / max(b, 1), f"Sayfa {a}/{b}")

    try:
        if getattr(sys, "frozen", False):
            worker_cmd = [sys.executable, "--internal-worker", "pdf2docx", str(inp), str(tmp)]
            worker_env = None
        else:
            worker_cmd = [sys.executable, "-P", "-m", "evrak.workers.pdf2docx_run", str(inp), str(tmp)]
            worker_env = {"PYTHONPATH": str(Path(__file__).resolve().parents[2]), "PYTHONSAFEPATH": "1"}
        run(worker_cmd, ctx, on_stdout=on_out, error_label="PDF → Word", env=worker_env)
        finalize(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
    ctx.log(f"{inp.name} → {out.name}")
    return [out]


# ---------------------------------------------------------------- OCR / PDF-A

def _check_langs(langs: str) -> None:
    have = set(deps.tesseract_langs())
    missing = [l for l in langs.split("+") if l and l not in have]
    if missing:
        pk = " ".join(f"tesseract-data-{m}" for m in missing)
        raise ToolError(f"Tesseract dil verisi eksik: {', '.join(missing)}\nKurulum: sudo pacman -S {pk}")


def ocr(inp: Path, out: Path, *, langs: str = "tur+eng", mode: str = "skip", deskew: bool = False,
        rotate_pages: bool = True, ctx: JobContext = _NULL_CTX) -> list[Path]:
    cmd = deps.ocrmypdf_cmd()
    if not cmd:
        raise ToolError("OCRmyPDF kurulu değil (install.sh bunu kurar).")
    if not deps.tesseract():
        raise ToolError("Tesseract kurulu değil: sudo pacman -S tesseract tesseract-data-tur tesseract-data-eng")
    _check_langs(langs)
    open_pdf(inp).close()
    flag = {"skip": "--skip-text", "force": "--force-ocr", "redo": "--redo-ocr"}[mode]
    args = cmd + ["-l", langs, flag, "--output-type", "pdf", "--optimize", "1",
                  "--jobs", str(os.cpu_count() or 2)]
    if rotate_pages and "osd" in deps.tesseract_langs():
        args.append("--rotate-pages")
    if deskew and mode != "redo":
        args.append("--deskew")
    tmp = temp_sibling(out, "ext.pdf")
    ctx.progress(None, "Metin tanınıyor (OCR)… büyük belgelerde birkaç dakika sürebilir")
    try:
        code, _ = run(args + [str(inp), str(tmp)], ctx, error_label="OCR", ok_codes=(0, 6, 10))
        if code == 6:
            raise ToolError(f"'{inp.name}' zaten metin içeriyor. 'Mod' olarak 'Zorla' veya 'Yeniden' seç.")
        finalize(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
    ctx.log(f"{inp.name}: OCR tamamlandı ({langs}).")
    return [out]


def to_pdfa(inp: Path, out: Path, *, ctx: JobContext = _NULL_CTX) -> list[Path]:
    cmd = deps.ocrmypdf_cmd()
    if not cmd or not deps.ghostscript():
        raise ToolError("PDF/A için OCRmyPDF ve Ghostscript gerekli.")
    open_pdf(inp).close()
    tmp = temp_sibling(out, "ext.pdf")
    ctx.progress(None, "PDF/A-2b'ye dönüştürülüyor…")
    try:
        run(cmd + ["--skip-text", "--tesseract-timeout", "0", "--output-type", "pdfa-2",
                   "--jobs", str(os.cpu_count() or 2), str(inp), str(tmp)],
            ctx, error_label="PDF/A dönüşümü", ok_codes=(0, 6, 10))
        finalize(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
    ctx.log(f"{inp.name} → PDF/A-2b")
    return [out]


# ---------------------------------------------------------------- güvenlik

def encrypt(inp: Path, out: Path, *, user_password: str, confirm_password: str | None = None,
            owner_password: str = "", allow_print: bool = True, allow_copy: bool = False,
            allow_modify: bool = False, ctx: JobContext = _NULL_CTX) -> list[Path]:
    import pikepdf

    if not user_password:
        raise ToolError("Bir açılış parolası gir.")
    if confirm_password is not None and user_password != confirm_password:
        raise ToolError("Açılış parolaları eşleşmiyor. İki alanı da aynı gir.")
    owner = owner_password or secrets.token_urlsafe(24)
    perms = pikepdf.Permissions(
        accessibility=True, extract=allow_copy,
        modify_annotation=allow_modify, modify_assembly=allow_modify,
        modify_form=allow_modify, modify_other=allow_modify,
        print_lowres=allow_print, print_highres=allow_print,
    )
    tmp = temp_sibling(out)
    try:
        with pikepdf.open(inp) as pdf:
            pdf.save(tmp, encryption=pikepdf.Encryption(user=user_password, owner=owner, R=6, allow=perms))
    except pikepdf.PasswordError:
        tmp.unlink(missing_ok=True)
        raise ToolError(f"'{inp.name}' zaten parola korumalı. Önce parolayı kaldır.")
    except Exception as e:
        tmp.unlink(missing_ok=True)
        raise ToolError(f"Şifreleme başarısız: {e}")
    finalize(tmp, out)
    ctx.log(f"{inp.name}: AES-256 ile şifrelendi.")
    return [out]


def decrypt(inp: Path, out: Path, *, password: str = "", ctx: JobContext = _NULL_CTX) -> list[Path]:
    import pikepdf

    tmp = temp_sibling(out)
    try:
        with pikepdf.open(inp, password=password) as pdf:
            if not pdf.is_encrypted:
                ctx.log(f"{inp.name}: zaten şifresiz.")
            pdf.save(tmp)
    except pikepdf.PasswordError:
        tmp.unlink(missing_ok=True)
        raise ToolError(f"'{inp.name}': parola yanlış." if password else f"'{inp.name}' için parola gerekli.")
    except Exception as e:
        tmp.unlink(missing_ok=True)
        raise ToolError(f"Parola kaldırılamadı: {e}")
    finalize(tmp, out)
    ctx.log(f"{inp.name}: parola ve kısıtlamalar kaldırıldı.")
    return [out]


# ---------------------------------------------------------------- filigran / sayfa no

def _hex_color(s: str) -> tuple[float, float, float]:
    s = s.lstrip("#")
    if len(s) != 6:
        return (0.5, 0.5, 0.5)
    return tuple(int(s[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore


class _Writer:
    """Sayfa döndürmesinden bağımsız olarak 'görünen' koordinatlarda metin yazar."""

    def __init__(self, bold: bool = False):
        self.path = fonts.find_font(bold=bold)
        self.font = pymupdf.Font(fontfile=self.path) if self.path else pymupdf.Font("helv")
        self.name = "EvrakB" if bold else "EvrakR"

    def width(self, text: str, size: float) -> float:
        return self.font.text_length(text, fontsize=size)

    def write(self, page: pymupdf.Page, text: str, *, center: pymupdf.Point | None = None,
              start: pymupdf.Point | None = None, size: float, color, opacity: float = 1.0,
              angle: float = 0.0) -> None:
        """center: metnin görünen merkezi; start: görünen taban çizgisi başlangıcı."""
        w = self.width(text, size)
        if center is not None:
            # Görünen sistemde taban çizgisinin başlangıcı, açıyla birlikte merkez etrafında
            origin = pymupdf.Point(center.x - w / 2, center.y + size * 0.35)
            pivot = center
        else:
            origin = start
            pivot = start
        derot = page.derotation_matrix
        o = origin * derot
        pv = pivot * derot
        kwargs = dict(fontsize=size, color=color, fill_opacity=opacity, rotate=page.rotation)
        if self.path:
            kwargs.update(fontname=self.name, fontfile=self.path)
        else:
            kwargs.update(fontname="helv")
        if angle:
            kwargs["morph"] = (pv, pymupdf.Matrix(angle))
        page.insert_text(o, text, **kwargs)


def watermark(inp: Path, out: Path, *, text: str, size: int = 60, opacity: float = 0.25,
              angle: int = 45, color: str = "#808080", spec: str = "",
              ctx: JobContext = _NULL_CTX) -> list[Path]:
    if not text.strip():
        raise ToolError("Filigran metni boş olamaz.")
    doc = open_pdf(inp)
    writer = _Writer(bold=True)
    rgb = _hex_color(color)
    pages = sorted(set(parse_ranges(spec, doc.page_count)))
    for n, i in enumerate(pages):
        ctx.check()
        ctx.progress(n / len(pages))
        page = doc[i]
        r = page.rect
        # Uzun metin sayfaya sığmazsa küçült
        fs = float(size)
        diag = math.hypot(r.width, r.height) if angle else r.width
        while writer.width(text, fs) > diag * 0.85 and fs > 8:
            fs -= 2
        writer.write(page, text, center=pymupdf.Point(r.width / 2, r.height / 2), size=fs,
                     color=rgb, opacity=opacity, angle=angle)
    save_pdf(doc, out)
    doc.close()
    ctx.log(f"{inp.name}: {len(pages)} sayfaya filigran eklendi.")
    return [out]


def page_numbers(inp: Path, out: Path, *, position: str = "bottom-center", fmt: str = "{n}",
                 start: int = 1, size: int = 11, margin_mm: float = 10, skip_first: bool = False,
                 ctx: JobContext = _NULL_CTX) -> list[Path]:
    doc = open_pdf(inp)
    writer = _Writer()
    margin = margin_mm * 72 / 25.4
    total = doc.page_count
    numbered = total - (1 if skip_first else 0)
    vpos, hpos = position.split("-")
    for i, page in enumerate(doc):
        ctx.check()
        if skip_first and i == 0:
            continue
        n = start + i - (1 if skip_first else 0)
        label = fmt.replace("{n}", str(n)).replace("{toplam}", str(numbered + start - 1)).replace(
            "{total}", str(numbered + start - 1))
        r = page.rect
        w = writer.width(label, size)
        y = margin + size * 0.8 if vpos == "top" else r.height - margin
        if hpos == "left":
            x = margin
        elif hpos == "right":
            x = r.width - margin - w
        else:
            x = (r.width - w) / 2
        writer.write(page, label, start=pymupdf.Point(x, y), size=size, color=(0, 0, 0))
    save_pdf(doc, out)
    doc.close()
    ctx.log(f"{inp.name}: sayfa numaraları eklendi.")
    return [out]


# ---------------------------------------------------------------- meta veri

_INFO_KEYS = ("title", "author", "subject", "keywords", "creator",
              "producer", "creationDate", "modDate", "trapped")


def read_metadata(inp: Path) -> dict:
    doc = open_pdf(inp)
    md = dict(doc.metadata or {})
    doc.close()
    return md


def set_metadata(inp: Path, out: Path, *, title: str = "", author: str = "", subject: str = "",
                 keywords: str = "", clear_others: bool = False, keep_blank: bool = False,
                 ctx: JobContext = _NULL_CTX) -> list[Path]:
    doc = open_pdf(inp)
    md = {} if clear_others else dict(doc.metadata or {})
    updates = {"title": title, "author": author, "subject": subject, "keywords": keywords}
    for k, v in updates.items():
        if keep_blank and not clear_others and not v:
            continue
        md[k] = v
    if clear_others:
        md.update({"creator": "", "producer": "", "creationDate": "", "modDate": ""})
    # Eski XMP, güncellenen Info alanlarıyla çelişmesin.
    doc.del_xml_metadata()
    doc.set_metadata({k: v for k, v in md.items() if k in _INFO_KEYS})
    save_pdf(doc, out)
    doc.close()
    return [out]


# ---------------------------------------------------------------- kırp / imza / karart

def crop_pages(inp: Path, out: Path, *, left_mm: float = 0, top_mm: float = 0,
               right_mm: float = 0, bottom_mm: float = 0, spec: str = "",
               ctx: JobContext = _NULL_CTX) -> list[Path]:
    """Dört kenarı milimetre cinsinden kırpar (döndürülmüş sayfalarda görsel yönü korur)."""
    if left_mm == top_mm == right_mm == bottom_mm == 0:
        raise ToolError("En az bir kenar için 0'dan büyük bir kırpma değeri gir.")
    doc = open_pdf(inp)
    try:
        pages = sorted(set(parse_ranges(spec, doc.page_count)))
        pt = 72.0 / 25.4
        dl, dt, dr, db = left_mm * pt, top_mm * pt, right_mm * pt, bottom_mm * pt
        for n, i in enumerate(pages):
            ctx.check()
            ctx.progress(n / len(pages))
            page = doc[i]
            if page.rotation:
                page.remove_rotation()
            r = pymupdf.Rect(page.cropbox)
            nr = pymupdf.Rect(r.x0 + dl, r.y0 + dt, r.x1 - dr, r.y1 - db)
            if nr.width < 10 or nr.height < 10:
                raise ToolError(f"Sayfa {i + 1}: kırpma değerleri sayfadan büyük, değerleri azalt.")
            page.set_cropbox(nr)
        save_pdf(doc, out)
    finally:
        doc.close()
    ctx.log(f"{inp.name}: {len(pages)} sayfanın kenarları kırpıldı.")
    return [out]


def _place_rect(page: pymupdf.Page, w: float, h: float, position: str, margin: float) -> pymupdf.Rect:
    r = page.rect
    x = (r.width - w) / 2
    y = (r.height - h) / 2
    if "bottom" in position:
        y = r.height - h - margin
    elif "top" in position:
        y = margin
    if "left" in position:
        x = margin
    elif "right" in position:
        x = r.width - w - margin
    if x < 0 or y < 0 or x + w > r.width or y + h > r.height:
        raise ToolError("İmza boyutu bu sayfaya sığmıyor; genişliği küçült.")
    return pymupdf.Rect(x, y, x + w, y + h)


def sign_pdf(inp: Path, out: Path, *, stamp: Path | str, position: str = "bottom-right",
             width_mm: float = 44, margin_mm: float = 12, spec: str = "",
             ctx: JobContext = _NULL_CTX) -> list[Path]:
    """PNG/JPG imza görselini seçili sayfalara yerleştirir (boş = yalnızca son sayfa)."""
    from PIL import Image, ImageOps

    stamp_path = Path(stamp) if stamp else None
    if not stamp_path or not stamp_path.is_file():
        raise ToolError("Geçerli bir imza görseli seç (PNG veya JPG).")
    _register_heif()
    Image.MAX_IMAGE_PIXELS = _MAX_IMAGE_PIXELS
    try:
        with Image.open(stamp_path) as im:
            _check_pixels(im, stamp_path.name)
            im = ImageOps.exif_transpose(im)
            if im.mode not in ("RGB", "RGBA"):
                im = im.convert("RGBA" if "A" in im.getbands() or im.mode == "P" else "RGB")
            iw, ih = im.size
            buf = io.BytesIO()
            im.save(buf, format="PNG")
            img_bytes = buf.getvalue()
    except ToolError:
        raise
    except Image.DecompressionBombError:
        raise ToolError("İmza görseli güvenlik sınırını aşacak kadar büyük (çok fazla piksel).")
    except Exception as e:
        raise ToolError(f"İmza görseli okunamadı: {e}")

    doc = open_pdf(inp)
    try:
        if spec.strip():
            pages = sorted(set(parse_ranges(spec, doc.page_count)))
        else:
            pages = [doc.page_count - 1]
        w_pt = max(5.0, float(width_mm) * 72.0 / 25.4)
        h_pt = w_pt * ih / max(iw, 1)
        margin_pt = max(0.0, float(margin_mm) * 72.0 / 25.4)
        for n, i in enumerate(pages):
            ctx.check()
            ctx.progress(n / len(pages))
            page = doc[i]
            if page.rotation:
                page.remove_rotation()
            rect = _place_rect(page, w_pt, h_pt, position, margin_pt)
            page.insert_image(rect, stream=img_bytes)
        save_pdf(doc, out)
    finally:
        doc.close()
    ctx.log(f"{inp.name}: {len(pages)} sayfaya imza eklendi.")
    return [out]


def _term_regex(term: str, *, whole_word: bool, case_sensitive: bool) -> re.Pattern[str]:
    pattern = r"\s+".join(re.escape(part) for part in term.split())
    if whole_word:
        pattern = rf"(?<!\w)(?:{pattern})(?!\w)"
    return re.compile(pattern, 0 if case_sensitive else re.IGNORECASE)


_REDACTED = "███"


def _scrub_document_info(doc: pymupdf.Document, regex: re.Pattern[str], ctx: JobContext) -> None:
    """Karartılan terimi Info alanlarından ve yer imlerinden siler; XMP'yi tümüyle kaldırır."""
    md = {k: v or "" for k, v in (doc.metadata or {}).items() if k in _INFO_KEYS}
    for k, v in md.items():
        if regex.search(v):
            # Kısmen değiştirilen tarih geçersiz olur; tamamen boşalt.
            md[k] = "" if k in ("creationDate", "modDate") else regex.sub(_REDACTED, v)
    doc.del_xml_metadata()
    doc.set_metadata(md)

    toc = doc.get_toc(simple=False)
    changed = False
    for item in toc:
        title = regex.sub(_REDACTED, item[1])
        if title != item[1]:
            item[1] = title
            changed = True
    if changed:
        try:
            doc.set_toc(toc)
        except Exception:
            # Yeniden yazılamayan ağaçta terim kalmasın: yer imlerini tümüyle kaldır.
            doc.set_toc([])
            ctx.log("Yer imleri yeniden yazılamadı; karartılan metin sızmasın diye tümü kaldırıldı.")


def _match_term(page: pymupdf.Page, term: str, *, whole_word: bool,
                case_sensitive: bool) -> list[list[pymupdf.Rect]]:
    """Terimin her geçişi için karartılacak dikdörtgenleri (satır başına bir tane) döndürür.

    Eşleştirme karakter akışı üzerinde yapılır: kelime sınırı her geçiş için ayrı denetlenir
    ve satır sonunda bölünen ifadeler de bulunur.
    """
    lines = []
    flags = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP
    for block in page.get_text("rawdict", flags=flags)["blocks"]:
        for line in block.get("lines", []):
            chars = [(ch["c"], ch["bbox"]) for span in line["spans"] for ch in span["chars"]]
            if chars:
                lines.append(chars)

    regex = _term_regex(term, whole_word=whole_word, case_sensitive=case_sensitive)

    found: dict[tuple, None] = {}  # sıralı küme: her eşleşmenin (satır, karakter) anahtarları
    for dehyphenate in (False, True):
        text: list[str] = []
        keys: list[tuple[int, int] | None] = []
        for ln, chars in enumerate(lines):
            joined = dehyphenate and len(chars) > 1 and chars[-1][0] in "-\u00ad\u2010"
            for k in range(len(chars) - int(joined)):
                text.append(chars[k][0])
                keys.append((ln, k))
            if not joined:
                text.append("\n")
                keys.append(None)
        for m in regex.finditer("".join(text)):
            found[tuple(key for key in keys[m.start():m.end()] if key is not None)] = None

    matches = []
    for match in found:
        by_line: dict[int, pymupdf.Rect] = {}
        for ln, k in match:
            char, bbox = lines[ln][k]
            if not char.isspace():
                by_line[ln] = by_line[ln] | bbox if ln in by_line else pymupdf.Rect(bbox)
        # Kenarı değen komşu karakterler de silinmesin diye yatayda çok hafif daralt.
        matches.append([r + (0.1, 0, -0.1, 0) if r.width > 0.4 else r for r in by_line.values()])
    return matches


def redact(inp: Path, out: Path, *, text: str, whole_word: bool = False,
           case_sensitive: bool = False, spec: str = "",
           ctx: JobContext = _NULL_CTX) -> list[Path]:
    """Eşleşen seçilebilir metni kalıcı olarak karartır ve alttaki metni siler."""
    term = text.strip()
    if not term:
        raise ToolError("Karartılacak metni yaz.")
    doc = open_pdf(inp)
    hits = 0
    try:
        pages = sorted(set(parse_ranges(spec, doc.page_count)))
        for n, i in enumerate(pages):
            ctx.check()
            ctx.progress(n / len(pages))
            page = doc[i]
            if whole_word or case_sensitive:
                matches = _match_term(page, term, whole_word=whole_word, case_sensitive=case_sensitive)
            else:
                matches = [[r] for r in page.search_for(term)]
            if not matches:
                continue
            for rects in matches:
                for r in rects:
                    page.add_redact_annot(r, fill=(0, 0, 0))
            page.apply_redactions(graphics=0)
            hits += len(matches)
        if hits == 0:
            raise ToolError("Seçilebilir metinde eşleşme bulunamadı. Taranmış belgeler için önce OCR uygula.")
        _scrub_document_info(
            doc, _term_regex(term, whole_word=whole_word, case_sensitive=case_sensitive), ctx)
        save_pdf(doc, out)
    finally:
        doc.close()
    ctx.log(f"{inp.name}: {hits} eşleşme kalıcı olarak karartıldı.")
    return [out]


# ---------------------------------------------------------------- çoklu sayfa / sabitle / onar

def nup(inp: Path, out: Path, *, per_sheet: int = 4, spec: str = "",
        ctx: JobContext = _NULL_CTX) -> list[Path]:
    """Bir A4 yaprağa 2, 4, 6 veya 9 sayfa sığdırır."""
    grid = {2: (2, 1), 4: (2, 2), 6: (3, 2), 9: (3, 3)}
    if per_sheet not in grid:
        raise ToolError(f"Desteklenmeyen sayfa düzeni: {per_sheet}")
    cols, rows = grid[per_sheet]
    w, h = (841.89, 595.28) if cols > rows else (595.28, 841.89)
    doc = open_pdf(inp)
    sheets = pymupdf.open()
    try:
        pages = parse_ranges(spec, doc.page_count)
        # Yalnızca bellekteki kopyada: form alanı ve açıklamalar sayfa içeriğine işlenir.
        doc.bake(annots=True, widgets=True)
        sheet = None
        for j, idx in enumerate(pages):
            ctx.check()
            ctx.progress(j / max(len(pages), 1))
            cell = j % per_sheet
            if cell == 0:
                sheet = sheets.new_page(width=w, height=h)
            x, y = cell % cols, cell // cols
            r = pymupdf.Rect(x * w / cols + 9, y * h / rows + 9,
                             (x + 1) * w / cols - 9, (y + 1) * h / rows - 9)
            try:
                sheet.show_pdf_page(r, doc, idx)
            except ValueError:
                if doc[idx].get_contents():
                    raise
                # tamamen boş sayfa: hücre boş kalır
        save_pdf(sheets, out)
        sheet_count = sheets.page_count
    finally:
        sheets.close()
        doc.close()
    ctx.log(f"{inp.name}: {len(pages)} sayfa → {sheet_count} yaprak ({per_sheet}'li).")
    return [out]


def flatten_pdf(inp: Path, out: Path, *, ctx: JobContext = _NULL_CTX) -> list[Path]:
    """Form alanlarını ve açıklamaları kalıcı sayfa içeriğine dönüştürür."""
    doc = open_pdf(inp)
    try:
        ctx.progress(0.3, "Formlar ve açıklamalar sabitleniyor…")
        doc.bake(annots=True, widgets=True)
        save_pdf(doc, out)
    finally:
        doc.close()
    ctx.log(f"{inp.name}: form alanları ve açıklamalar sabitlendi.")
    return [out]


def repair_pdf(inp: Path, out: Path, *, ctx: JobContext = _NULL_CTX) -> list[Path]:
    """Bozuk PDF yapısını pikepdf kurtarma moduyla yeniden yazar ve doğrular."""
    import pikepdf

    tmp = temp_sibling(out)
    ctx.progress(None, "PDF yapısı onarılıyor…")
    try:
        with pikepdf.open(inp, attempt_recovery=True) as damaged:
            if len(damaged.pages) == 0:
                raise ToolError("Belgede kurtarılabilir sayfa bulunamadı.")
            if damaged.is_encrypted:
                raise ToolError("Şifreli PDF onarılamadı. Önce parolayı kaldır.")
            damaged.save(tmp, object_stream_mode=pikepdf.ObjectStreamMode.generate)
        with pikepdf.open(tmp, attempt_recovery=False) as fixed:
            if len(fixed.pages) == 0:
                raise ToolError("Onarılan çıktıda okunabilir sayfa bulunamadı.")
            pages = len(fixed.pages)
        finalize(tmp, out)
    except ToolError:
        tmp.unlink(missing_ok=True)
        raise
    except Exception as e:
        tmp.unlink(missing_ok=True)
        raise ToolError(f"PDF kurtarılamadı: {e}")
    ctx.log(f"{inp.name}: onarıldı ({pages} sayfa).")
    return [out]


# ---------------------------------------------------------------- PDF -> Excel / PowerPoint

def _clean_xml(s: str) -> str:
    return re.sub(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]", "", s)


def pdf_to_excel(inp: Path, out: Path, *, spec: str = "", ctx: JobContext = _NULL_CTX) -> list[Path]:
    """PDF içindeki seçilebilir tabloları XLSX çalışma sayfalarına aktarır."""
    if not deps.has_module("openpyxl"):
        raise ToolError("PDF → Excel için 'openpyxl' kurulu değil (python-openpyxl).")
    from openpyxl import Workbook

    doc = open_pdf(inp)
    book = Workbook()
    book.remove(book.active)
    try:
        pages = parse_ranges(spec, doc.page_count)
        for j, i in enumerate(pages):
            ctx.check()
            ctx.progress(j / max(len(pages), 1), f"Tablolar aranıyor ({j + 1}/{len(pages)})")
            page = doc[i]
            for k, table in enumerate(page.find_tables().tables, 1):
                sheet = book.create_sheet(f"S{i + 1} Tablo {k}"[:31])
                rows = [[_clean_xml(val or "") for val in row] for row in table.extract()]
                ncols = max(map(len, rows), default=0)
                if ncols > 1:
                    # Bitişik hücre çizgilerinden doğan tamamen boş sütunları at.
                    keep = [c for c in range(ncols) if any(c < len(row) and row[c] for row in rows)]
                    if keep:
                        rows = [[row[c] if c < len(row) else "" for c in keep] for row in rows]
                for r_idx, row in enumerate(rows, 1):
                    for c_idx, text in enumerate(row, 1):
                        cell = sheet.cell(r_idx, c_idx)
                        cell.value = text
                        cell.data_type = "s"
                        col = sheet.column_dimensions[cell.column_letter]
                        col.width = min(65, max(col.width or 0, len(text) + 3))
        if not book.sheetnames:
            raise ToolError("Tablo bulunamadı. Çizgili ve seçilebilir metin içeren tabloları dene.")
        tmp = temp_sibling(out, "xlsx")
        try:
            book.save(tmp)
            finalize(tmp, out)
        finally:
            tmp.unlink(missing_ok=True)
        sheet_count = len(book.sheetnames)
    finally:
        doc.close()
    ctx.log(f"{inp.name}: {sheet_count} tablo → {out.name}")
    return [out]


def pdf_to_pptx(inp: Path, out: Path, *, dpi: int = 150, spec: str = "",
                ctx: JobContext = _NULL_CTX) -> list[Path]:
    """Her PDF sayfasını slayt görseli olarak PowerPoint (PPTX) sunumuna dönüştürür."""
    from .convert import libreoffice_convert

    if not deps.soffice():
        raise ToolError("PDF → PowerPoint için LibreOffice gerekli: sudo pacman -S libreoffice-fresh")
    doc = open_pdf(inp)
    try:
        pages = parse_ranges(spec, doc.page_count)
        with tempfile.TemporaryDirectory(prefix="evrak-pptx-") as td:
            tdp = Path(td)
            fodp = tdp / f"{inp.stem}.fodp"
            with fodp.open("w", encoding="utf-8") as f:
                f.write(
                    '<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<office:document xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
                    'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
                    'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
                    'xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" '
                    'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
                    'office:version="1.2" office:mimetype="application/vnd.oasis.opendocument.presentation">\n'
                    '<office:automatic-styles><style:page-layout style:name="PL">'
                    '<style:page-layout-properties fo:page-width="28cm" fo:page-height="21cm" '
                    'style:print-orientation="landscape"/></style:page-layout></office:automatic-styles>\n'
                    '<office:master-styles><style:master-page style:name="Default" '
                    'style:page-layout-name="PL"/></office:master-styles>\n'
                    '<office:body><office:presentation>\n'
                )
                for j, num in enumerate(pages):
                    ctx.check()
                    ctx.progress(j / max(len(pages), 1) * 0.7, f"Slayt {j + 1}/{len(pages)}")
                    p = doc[num]
                    scale = min(28.0 / p.rect.width, 21.0 / p.rect.height)
                    w_cm, h_cm = p.rect.width * scale, p.rect.height * scale
                    pix = _safe_pixmap(p, int(dpi))
                    b64 = base64.b64encode(pix.tobytes("jpeg", jpg_quality=91)).decode("ascii")
                    f.write(
                        f'<draw:page draw:name="S{j + 1}" draw:master-page-name="Default">'
                        f'<draw:frame svg:x="{14 - w_cm / 2:.4f}cm" svg:y="{10.5 - h_cm / 2:.4f}cm" '
                        f'svg:width="{w_cm:.4f}cm" svg:height="{h_cm:.4f}cm">'
                        f'<draw:image><office:binary-data>{b64}</office:binary-data></draw:image>'
                        f'</draw:frame></draw:page>\n'
                    )
                f.write("</office:presentation></office:body></office:document>\n")
            ctx.progress(0.8, "PowerPoint dosyası oluşturuluyor…")
            built = libreoffice_convert([fodp], tdp, "pptx", ctx=ctx)[0]
            tmp = temp_sibling(out, "pptx")
            shutil.move(str(built), str(tmp))
            finalize(tmp, out)
    finally:
        doc.close()
    ctx.log(f"{inp.name}: {len(pages)} slayt → {out.name}")
    return [out]

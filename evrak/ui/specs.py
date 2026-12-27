"""Tüm araçların bildirimsel tanımları. Arayüz bu listeden otomatik oluşturulur."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from ..core import convert, deps, pdf
from ..core.context import JobContext
from ..core.i18n import t
from ..core.naming import unique_path

PDF = {".pdf"}
IMAGES = pdf.IMAGE_EXTS
OFFICE = convert.WRITER | convert.CALC | convert.IMPRESS | convert.MARKUP


@dataclass
class Opt:
    key: str
    label: str
    kind: str                      # choice | int | text | password | bool | file
    default: Any = None
    choices: list[tuple[Any, str]] | None = None
    choices_fn: Callable[[list[Path]], list[tuple[Any, str]]] | None = None
    min: int = 0
    max: int = 100000
    suffix: str = ""
    placeholder: str = ""
    help: str = ""
    visible_if: tuple[str, tuple] | None = None
    file_filter: str = ""


@dataclass
class ToolSpec:
    id: str
    title: str
    subtitle: str
    group: str
    glyph: str
    accepts: set[str]
    options: list[Opt] = field(default_factory=list)
    # 'each': her dosya için run_each(inp, outdir, opts, ctx); 'all': run_all(inputs, outdir, opts, ctx)
    mode: str = "each"
    run_each: Callable[[Path, Path, dict, JobContext], list[Path]] | None = None
    run_all: Callable[[list[Path], Path, dict, JobContext], list[Path]] | None = None
    needs: list[str] = field(default_factory=list)
    min_files: int = 1
    reorderable: bool = False
    prefill: Callable[[list[Path]], dict] | None = None
    keywords: str = ""


GROUP_COLORS = {
    "organize": "#d9534f",
    "optimize": "#2e9d5b",
    "convert": "#2f7ed8",
    "edit": "#16a2a2",
    "security": "#7b55c7",
    "files": "#e08a1e",
}

# Metinler etkin dile bağlıdır; bu nesneleri rebuild_specs() yerinde doldurur ve günceller.
GROUPS: list[tuple[str, str, str]] = []
TOOLS: list[ToolSpec] = []
TOOL_MAP: dict[str, ToolSpec] = {}


def _out(outdir: Path, inp: Path, suffix: str, ext: str = ".pdf") -> Path:
    return unique_path(outdir, f"{inp.stem}{suffix}", ext)


def _keywords(terms: str, title: str) -> str:
    """Sabit arama terimleri + çevrilmiş başlık sözcükleri (aksanlı ve aksansız)."""
    decomposed = unicodedata.normalize("NFKD", title.replace("ı", "i"))
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    words = re.sub(r"[()/→&'’]", " ", f"{title} {plain}")
    return " ".join(dict.fromkeys(f"{terms} {words}".split()))


def _tool(tool_id: str, group: str, glyph: str, accepts: set[str], *, keywords: str = "", **kwargs) -> ToolSpec:
    """Başlığı ve açıklamayı etkin dildeki tool.<id>.* anahtarlarından alan ToolSpec."""
    title = t(f"tool.{tool_id}.title")
    return ToolSpec(tool_id, title, t(f"tool.{tool_id}.subtitle"), group, glyph, accepts,
                    keywords=_keywords(keywords, title), **kwargs)


def _pages_opt(label: str = "opt.pages", placeholder: str | None = None) -> Opt:
    """Sayfa aralığı alanı. label: çeviri anahtarı; placeholder: hazır metin."""
    return Opt("spec", t(label), "text", "", help=t("opt.pages_help"),
               placeholder=t("opt.pages_placeholder") if placeholder is None else placeholder)


def _ocr_langs(_files) -> list[tuple[str, str]]:
    have = [l for l in deps.tesseract_langs() if l != "osd"]
    out = []
    if "tur" in have and "eng" in have:
        out.append(("tur+eng", t("opt.ocr.lang.tur_eng")))
    for l in have:
        out.append((l, t(f"opt.ocr.lang.{l}", l)))
    return out or [("tur+eng", t("opt.ocr.lang.missing"))]


def _doc_targets(files: list[Path]) -> list[tuple[str, str]]:
    labels = {"pdf": "PDF", "docx": "Word (DOCX)", "doc": "Word 97 (DOC)", "odt": t("opt.doc.odt"),
              "rtf": "RTF", "txt": t("opt.doc.txt"), "html": t("opt.doc.html"), "epub": t("opt.doc.epub"),
              "md": "Markdown (MD)", "xlsx": "Excel (XLSX)", "xls": "Excel 97 (XLS)", "ods": t("opt.doc.ods"),
              "csv": "CSV", "pptx": "PowerPoint (PPTX)", "ppt": "PowerPoint 97 (PPT)",
              "odp": t("opt.doc.odp"), "png": t("opt.doc.png"), "jpg": t("opt.doc.jpg")}
    if not files:
        keys = ["pdf", "docx", "odt", "xlsx", "pptx", "txt", "html", "epub", "md"]
    else:
        sets = [convert.doc_targets(f) for f in files]
        common = [k for k in sets[0] if all(k in s for s in sets[1:])]
        keys = common or list(dict.fromkeys(k for s in sets for k in s))
    return [(k, labels.get(k, k.upper())) for k in keys]


def _meta_prefill(files: list[Path]) -> dict:
    empty = {"title": "", "author": "", "subject": "", "keywords": ""}
    if len(files) != 1:
        return empty
    try:
        md = pdf.read_metadata(files[0])
    except Exception:
        return empty
    return {k: md.get(k, "") or "" for k in empty}


def _media_presets(_files):
    return [(p.key, p.label) for p in convert.PRESETS]


VIDEO_KEYS = tuple(p.key for p in convert.PRESETS if p.kind == "video" and not p.key.startswith("remux"))
QUALITY_KEYS = tuple(p.key for p in convert.PRESETS if not p.key.startswith("remux") and p.key not in ("flac", "wav"))


def _build_tools() -> list[ToolSpec]: return [
    # ------------------------------------------------------------ Düzenle
    _tool(
        "merge", "organize", "⊕", PDF | IMAGES, mode="all", min_files=2, reorderable=True,
        options=[Opt("bookmarks", t("opt.merge.bookmarks"), "bool", True)],
        run_all=lambda files, outdir, o, ctx: pdf.merge(
            files, unique_path(outdir, "birleştirilmiş", ".pdf"), bookmarks=o["bookmarks"], ctx=ctx),
        keywords="merge combine birlestir",
    ),
    _tool(
        "split", "organize", "✂", PDF,
        options=[
            Opt("mode", t("opt.split.mode"), "choice", "each", choices=[
                ("each", t("opt.split.each")), ("every", t("opt.split.every")), ("ranges", t("opt.split.ranges"))]),
            Opt("every", t("opt.split.every_label"), "int", 2, min=1, max=10000,
                suffix=t("opt.split.every_suffix"), visible_if=("mode", ("every",))),
            Opt("spec", t("opt.split.ranges_label"), "text", "", placeholder="1-3, 4-10, 11-",
                help=t("opt.split.ranges_help"), visible_if=("mode", ("ranges",))),
        ],
        run_each=lambda inp, outdir, o, ctx: pdf.split(inp, outdir, mode=o["mode"], spec=o["spec"],
                                                       every=o["every"], ctx=ctx),
        keywords="split ayir parcala",
    ),
    _tool(
        "extract", "organize", "⇱", PDF,
        options=[_pages_opt(placeholder=t("opt.extract.placeholder"))],
        run_each=lambda inp, outdir, o, ctx: pdf.extract_pages(inp, _out(outdir, inp, "_seçilen"), spec=o["spec"], ctx=ctx),
        keywords="extract cikar sec",
    ),
    _tool(
        "delete", "organize", "✕", PDF,
        options=[_pages_opt("opt.delete.pages", placeholder="2, 5-7")],
        run_each=lambda inp, outdir, o, ctx: pdf.delete_pages(inp, _out(outdir, inp, "_düzenlendi"), spec=o["spec"], ctx=ctx),
        keywords="delete remove sil",
    ),
    _tool(
        "rotate", "organize", "↻", PDF,
        options=[
            Opt("angle", t("opt.direction"), "choice", 90, choices=[
                (90, t("opt.rotate.right")), (270, t("opt.rotate.left")), (180, "180°")]),
            _pages_opt(),
        ],
        run_each=lambda inp, outdir, o, ctx: pdf.rotate(inp, _out(outdir, inp, "_döndürülmüş"), angle=o["angle"],
                                                        spec=o["spec"], ctx=ctx),
        keywords="rotate cevir dondur",
    ),
    _tool(
        "nup", "organize", "⊞", PDF,
        options=[
            Opt("per_sheet", t("opt.nup.per_sheet"), "choice", 4, choices=[
                (2, t("opt.nup.two")), (4, t("opt.nup.grid", n=4, cols=2, rows=2)),
                (6, t("opt.nup.grid", n=6, cols=3, rows=2)), (9, t("opt.nup.grid", n=9, cols=3, rows=3))]),
            _pages_opt(),
        ],
        run_each=lambda inp, outdir, o, ctx: pdf.nup(
            inp, _out(outdir, inp, f"_{o['per_sheet']}li"), per_sheet=o["per_sheet"], spec=o["spec"], ctx=ctx),
        keywords="nup coklu sayfa baski handout multi page",
    ),
    # ------------------------------------------------------------ Optimize
    _tool(
        "compress", "optimize", "⇲", PDF, needs=["gs"],
        options=[
            Opt("level", t("opt.compress.level"), "choice", "balanced", choices=[
                ("balanced", t("opt.compress.balanced")),
                ("strong", t("opt.compress.strong")),
                ("ultra", t("opt.compress.ultra")),
                ("print", t("opt.compress.print")),
                ("lossless", t("opt.compress.lossless"))]),
            Opt("skip_unchanged", t("opt.compress.skip_unchanged"), "bool", True),
        ],
        run_each=lambda inp, outdir, o, ctx: pdf.compress(
            inp, _out(outdir, inp, "_sıkıştırılmış"),
            level=o["level"], skip_if_not_smaller=o["skip_unchanged"], ctx=ctx),
        keywords="compress kucult sikistir boyut",
    ),
    _tool(
        "ocr", "optimize", "Aa", PDF, needs=["ocrmypdf", "tesseract"],
        options=[
            Opt("langs", t("opt.ocr.lang"), "choice", "tur+eng", choices_fn=_ocr_langs),
            Opt("mode", t("opt.ocr.mode"), "choice", "skip", choices=[
                ("skip", t("opt.ocr.skip")), ("redo", t("opt.ocr.redo")), ("force", t("opt.ocr.force"))]),
            Opt("deskew", t("opt.ocr.deskew"), "bool", True),
            Opt("rotate_pages", t("opt.ocr.rotate_pages"), "bool", True),
        ],
        run_each=lambda inp, outdir, o, ctx: pdf.ocr(inp, _out(outdir, inp, "_ocr"), langs=o["langs"], mode=o["mode"],
                                                     deskew=o["deskew"], rotate_pages=o["rotate_pages"], ctx=ctx),
        keywords="ocr tara metin tanima scan",
    ),
    _tool(
        "pdfa", "optimize", "A", PDF, needs=["ocrmypdf", "gs"],
        run_each=lambda inp, outdir, o, ctx: pdf.to_pdfa(inp, _out(outdir, inp, "_pdfa"), ctx=ctx),
        keywords="pdfa arsiv archive",
    ),
    _tool(
        "flatten", "optimize", "⊠", PDF,
        run_each=lambda inp, outdir, o, ctx: pdf.flatten_pdf(inp, _out(outdir, inp, "_sabitlenmiş"), ctx=ctx),
        keywords="flatten bake form sabitle yorum annot",
    ),
    _tool(
        "repair", "optimize", "⚙", PDF, needs=["pikepdf"],
        run_each=lambda inp, outdir, o, ctx: pdf.repair_pdf(inp, _out(outdir, inp, "_onarıldı"), ctx=ctx),
        keywords="repair fix onar bozuk kurtar",
    ),
    # ------------------------------------------------------------ Dönüştür
    _tool(
        "pdf2word", "convert", "W", PDF, needs=["pdf2docx"],
        run_each=lambda inp, outdir, o, ctx: pdf.pdf_to_word(inp, _out(outdir, inp, "", ".docx"), ctx=ctx),
        keywords="word docx",
    ),
    _tool(
        "pdf2xlsx", "convert", "X", PDF, needs=["openpyxl"],
        options=[_pages_opt()],
        run_each=lambda inp, outdir, o, ctx: pdf.pdf_to_excel(
            inp, _out(outdir, inp, "", ".xlsx"), spec=o["spec"], ctx=ctx),
        keywords="excel xlsx tablo table",
    ),
    _tool(
        "pdf2pptx", "convert", "P", PDF, needs=["soffice"],
        options=[
            Opt("dpi", t("opt.resolution"), "choice", 150, choices=[
                (96, t("opt.dpi.small", n=96)), (150, t("opt.dpi.recommended", n=150)),
                (200, "200 DPI"), (300, t("opt.dpi.high", n=300))]),
            _pages_opt(),
        ],
        run_each=lambda inp, outdir, o, ctx: pdf.pdf_to_pptx(
            inp, _out(outdir, inp, "", ".pptx"), dpi=o["dpi"], spec=o["spec"], ctx=ctx),
        keywords="powerpoint pptx sunum slayt slides",
    ),
    _tool(
        "office2pdf", "convert", "⎙", OFFICE, needs=["soffice"],
        run_each=lambda inp, outdir, o, ctx: convert.convert_document(inp, outdir, fmt="pdf", ctx=ctx),
        keywords="word excel powerpoint docx xlsx pptx office",
    ),
    _tool(
        "pdf2img", "convert", "▣", PDF,
        options=[
            Opt("fmt", t("opt.format"), "choice", "png", choices=[
                ("png", t("opt.pdf2img.png")), ("jpg", "JPG"), ("webp", "WEBP"), ("tiff", "TIFF")]),
            Opt("dpi", t("opt.resolution"), "choice", 150, choices=[
                (72, t("opt.dpi.screen", n=72)), (150, t("opt.dpi.recommended", n=150)), (200, "200 DPI"),
                (300, t("opt.dpi.print", n=300)), (600, "600 DPI")]),
            Opt("quality", t("opt.quality"), "int", 90, min=10, max=100, suffix=" %", visible_if=("fmt", ("jpg", "webp"))),
            _pages_opt(),
        ],
        run_each=lambda inp, outdir, o, ctx: pdf.pdf_to_images(inp, outdir, fmt=o["fmt"], dpi=o["dpi"],
                                                               quality=o["quality"], spec=o["spec"], ctx=ctx),
        keywords="jpg png image resim gorsel",
    ),
    _tool(
        "img2pdf", "convert", "⧉", IMAGES, mode="all", reorderable=True,
        options=[
            Opt("page_size", t("opt.img2pdf.page_size"), "choice", "a4", choices=[
                ("a4", "A4"), ("fit", t("opt.img2pdf.fit")), ("letter", "Letter"), ("a5", "A5")]),
            Opt("orientation", t("opt.direction"), "choice", "auto", choices=[
                ("auto", t("opt.img2pdf.auto")), ("portrait", t("opt.vertical")), ("landscape", t("opt.horizontal"))],
                visible_if=("page_size", ("a4", "letter", "a5"))),
            Opt("margin", t("opt.margin"), "int", 0, min=0, max=50, suffix=" mm"),
            Opt("strip", t("opt.strip_exif"), "bool", True),
        ],
        run_all=lambda files, outdir, o, ctx: pdf.images_to_pdf(
            files, unique_path(outdir, files[0].stem if len(files) == 1 else "görseller", ".pdf"),
            page_size=o["page_size"], orientation=o["orientation"], margin_mm=o["margin"],
            strip_meta=o["strip"], ctx=ctx),
        keywords="jpg png heic image resim foto",
    ),
    _tool(
        "pdf2txt", "convert", "T", PDF,
        options=[Opt("markers", t("opt.pdf2txt.markers"), "bool", True)],
        run_each=lambda inp, outdir, o, ctx: pdf.pdf_to_text(inp, _out(outdir, inp, "", ".txt"),
                                                             page_markers=o["markers"], ctx=ctx),
        keywords="txt text metin",
    ),
    _tool(
        "extractimg", "convert", "◫", PDF,
        options=[Opt("min_px", t("opt.extractimg.min_px"), "int", 64, min=1, max=5000, suffix=" px",
                     help=t("opt.extractimg.min_px_help"))],
        run_each=lambda inp, outdir, o, ctx: pdf.extract_images(inp, outdir, min_px=o["min_px"], ctx=ctx),
        keywords="image extract resim cikar",
    ),
    # ------------------------------------------------------------ Düzenle & İşaretle
    _tool(
        "watermark", "edit", "≋", PDF,
        options=[
            Opt("text", t("opt.watermark.text"), "text", t("opt.watermark.default"),
                placeholder=t("opt.watermark.placeholder")),
            Opt("size", t("opt.font_size"), "int", 60, min=8, max=300, suffix=" pt"),
            Opt("opacity", t("opt.watermark.opacity"), "int", 25, min=5, max=100, suffix=" %"),
            Opt("angle", t("opt.watermark.angle"), "choice", 45, choices=[
                (45, t("opt.watermark.diagonal")), (0, t("opt.horizontal")), (90, t("opt.vertical"))]),
            Opt("color", t("opt.watermark.color"), "choice", "#808080", choices=[
                ("#808080", t("opt.color.gray")), ("#d32f2f", t("opt.color.red")),
                ("#1565c0", t("opt.color.blue")), ("#000000", t("opt.color.black"))]),
            _pages_opt(),
        ],
        run_each=lambda inp, outdir, o, ctx: pdf.watermark(
            inp, _out(outdir, inp, "_filigranlı"), text=o["text"], size=o["size"], opacity=o["opacity"] / 100,
            angle=o["angle"], color=o["color"], spec=o["spec"], ctx=ctx),
        keywords="watermark damga filigran",
    ),
    _tool(
        "pagenum", "edit", "#", PDF,
        options=[
            Opt("position", t("opt.position"), "choice", "bottom-center", choices=[
                ("bottom-center", t("opt.position.bottom_center")), ("bottom-right", t("opt.position.bottom_right")),
                ("bottom-left", t("opt.position.bottom_left")), ("top-center", t("opt.position.top_center")),
                ("top-right", t("opt.position.top_right")), ("top-left", t("opt.position.top_left"))]),
            # Değerler pdf.page_numbers şablonlarıdır ({n}, {toplam}); yalnızca etiketler çevrilir.
            Opt("fmt", t("opt.format"), "choice", "{n}", choices=[
                ("{n}", "1"), ("{n} / {toplam}", "1 / 10"), ("Sayfa {n}", t("opt.pagenum.page_n", n=1)),
                ("Sayfa {n} / {toplam}", t("opt.pagenum.page_n_total", n=1, total=10)), ("- {n} -", "- 1 -")]),
            Opt("start", t("opt.pagenum.start"), "int", 1, min=0, max=100000),
            Opt("size", t("opt.font_size"), "int", 11, min=6, max=48, suffix=" pt"),
            Opt("skip_first", t("opt.pagenum.skip_first"), "bool", False),
        ],
        run_each=lambda inp, outdir, o, ctx: pdf.page_numbers(
            inp, _out(outdir, inp, "_numaralı"), position=o["position"], fmt=o["fmt"], start=o["start"],
            size=o["size"], skip_first=o["skip_first"], ctx=ctx),
        keywords="page number numara",
    ),
    _tool(
        "crop", "edit", "⌌", PDF,
        options=[
            Opt("left", t("opt.crop.left"), "int", 5, min=0, max=250, suffix=" mm"),
            Opt("top", t("opt.crop.top"), "int", 5, min=0, max=250, suffix=" mm"),
            Opt("right", t("opt.crop.right"), "int", 5, min=0, max=250, suffix=" mm"),
            Opt("bottom", t("opt.crop.bottom"), "int", 5, min=0, max=250, suffix=" mm"),
            _pages_opt(),
        ],
        run_each=lambda inp, outdir, o, ctx: pdf.crop_pages(
            inp, _out(outdir, inp, "_kırpılmış"), left_mm=o["left"], top_mm=o["top"],
            right_mm=o["right"], bottom_mm=o["bottom"], spec=o["spec"], ctx=ctx),
        keywords="crop kirp kenar margin",
    ),
    _tool(
        "sign", "edit", "✎", PDF,
        options=[
            Opt("stamp", t("opt.sign.stamp"), "file", "", placeholder=t("opt.sign.stamp_placeholder"),
                file_filter=f"{t('files.filter_images')} (*.png *.jpg *.jpeg *.webp);;{t('files.filter_all')} (*)"),
            Opt("position", t("opt.position"), "choice", "bottom-right", choices=[
                ("bottom-right", t("opt.position.bottom_right")), ("bottom-left", t("opt.position.bottom_left")),
                ("bottom-center", t("opt.position.bottom_center")), ("top-right", t("opt.position.top_right")),
                ("top-left", t("opt.position.top_left")), ("top-center", t("opt.position.top_center")),
                ("center", t("opt.position.center"))]),
            Opt("width", t("opt.sign.width"), "int", 44, min=10, max=180, suffix=" mm"),
            Opt("margin", t("opt.margin"), "int", 12, min=0, max=80, suffix=" mm"),
            _pages_opt(placeholder=t("opt.sign.pages_placeholder")),
        ],
        run_each=lambda inp, outdir, o, ctx: pdf.sign_pdf(
            inp, _out(outdir, inp, "_imzalı"), stamp=o["stamp"], position=o["position"],
            width_mm=o["width"], margin_mm=o["margin"], spec=o["spec"], ctx=ctx),
        keywords="sign signature imza damga stamp",
    ),
    _tool(
        "metadata", "edit", "i", PDF,
        options=[
            Opt("title", t("opt.metadata.title"), "text", ""), Opt("author", t("opt.metadata.author"), "text", ""),
            Opt("subject", t("opt.metadata.subject"), "text", ""),
            Opt("keywords", t("opt.metadata.keywords"), "text", ""),
            Opt("keep_blank", t("opt.metadata.keep_blank"), "bool", True,
                visible_if=("clear", (False,))),
            Opt("clear", t("opt.metadata.clear"), "bool", False),
        ],
        prefill=_meta_prefill,
        run_each=lambda inp, outdir, o, ctx: pdf.set_metadata(
            inp, _out(outdir, inp, "_bilgi"), title=o["title"], author=o["author"], subject=o["subject"],
            keywords=o["keywords"], clear_others=o["clear"], keep_blank=o["keep_blank"], ctx=ctx),
        keywords="metadata author yazar bilgi xmp temizle",
    ),
    # ------------------------------------------------------------ Güvenlik
    _tool(
        "redact", "security", "■", PDF,
        options=[
            Opt("text", t("opt.redact.text"), "text", "", placeholder=t("opt.redact.placeholder")),
            Opt("whole_word", t("opt.redact.whole_word"), "bool", False),
            Opt("case_sensitive", t("opt.redact.case_sensitive"), "bool", False),
            _pages_opt(),
        ],
        run_each=lambda inp, outdir, o, ctx: pdf.redact(
            inp, _out(outdir, inp, "_karartılmış"), text=o["text"], whole_word=o["whole_word"],
            case_sensitive=o["case_sensitive"], spec=o["spec"], ctx=ctx),
        keywords="redact karart sansur gizle sil maskele",
    ),
    _tool(
        "encrypt", "security", "⚿", PDF, needs=["pikepdf"],
        options=[
            Opt("user_pw", t("opt.encrypt.user_pw"), "password", ""),
            Opt("confirm_pw", t("opt.encrypt.confirm_pw"), "password", ""),
            Opt("owner_pw", t("opt.encrypt.owner_pw"), "password", "", help=t("opt.encrypt.owner_pw_help")),
            Opt("print", t("opt.encrypt.print"), "bool", True),
            Opt("copy", t("opt.encrypt.copy"), "bool", True),
            Opt("modify", t("opt.encrypt.modify"), "bool", False),
        ],
        run_each=lambda inp, outdir, o, ctx: pdf.encrypt(
            inp, _out(outdir, inp, "_şifreli"), user_password=o["user_pw"],
            confirm_password=o["confirm_pw"], owner_password=o["owner_pw"],
            allow_print=o["print"], allow_copy=o["copy"], allow_modify=o["modify"], ctx=ctx),
        keywords="password sifre parola encrypt kilit",
    ),
    _tool(
        "decrypt", "security", "⚷", PDF, needs=["pikepdf"],
        options=[Opt("password", t("opt.decrypt.password"), "password", "", help=t("opt.decrypt.password_help"))],
        run_each=lambda inp, outdir, o, ctx: pdf.decrypt(inp, _out(outdir, inp, "_şifresiz"),
                                                         password=o["password"], ctx=ctx),
        keywords="unlock decrypt sifre kaldir",
    ),
    # ------------------------------------------------------------ Genel dönüştürücü
    _tool(
        "docconv", "files", "⇄", convert.DOC_INPUTS, needs=["soffice"],
        options=[Opt("fmt", t("opt.target_format"), "choice", "pdf", choices_fn=_doc_targets)],
        run_each=lambda inp, outdir, o, ctx: convert.convert_document(inp, outdir, fmt=o["fmt"], ctx=ctx),
        keywords="docx xlsx csv odt markdown epub belge document convert",
    ),
    _tool(
        "imgconv", "files", "◩", convert.IMAGE_INPUTS,
        options=[
            Opt("fmt", t("opt.target_format"), "choice", "jpg",
                choices_fn=lambda _f: [(f, f.upper()) for f in convert.image_output_choices()]),
            Opt("quality", t("opt.quality"), "int", 88, min=10, max=100, suffix=" %",
                visible_if=("fmt", ("jpg", "webp", "avif", "heic"))),
            Opt("max_side", t("opt.imgconv.max_side"), "choice", 0, choices=[
                (0, t("opt.imgconv.original")), (3840, "3840 px (4K)"), (2560, "2560 px"), (1920, "1920 px (Full HD)"),
                (1280, "1280 px"), (800, "800 px"), (512, "512 px")]),
            Opt("strip", t("opt.strip_exif"), "bool", False),
        ],
        run_each=lambda inp, outdir, o, ctx: convert.convert_image(
            inp, outdir, fmt=o["fmt"], quality=o["quality"], max_side=o["max_side"], strip_meta=o["strip"], ctx=ctx),
        keywords="jpg png webp heic avif resim foto image convert resize",
    ),
    _tool(
        "media", "files", "▶", convert.MEDIA_INPUTS, needs=["ffmpeg"],
        options=[
            Opt("preset", t("opt.media.preset"), "choice", "mp4_h264", choices_fn=_media_presets),
            Opt("quality", t("opt.quality"), "choice", "medium", choices=[
                ("high", t("opt.media.high")), ("medium", t("opt.media.medium")), ("low", t("opt.media.low"))],
                visible_if=("preset", QUALITY_KEYS)),
            Opt("height", t("opt.resolution"), "choice", 0, choices=[
                (0, t("opt.media.original")), (2160, "2160p (4K)"), (1440, "1440p"), (1080, "1080p"), (720, "720p"),
                (480, "480p"), (360, "360p")], visible_if=("preset", VIDEO_KEYS + ("gif",))),
            Opt("hw", t("opt.media.hw"), "choice", "none",
                choices_fn=lambda _f: convert.hw_choices(),
                visible_if=("preset", ("mp4_h264", "mp4_h265", "mkv_av1"))),
            Opt("start", t("opt.media.start"), "text", "", placeholder="0:30"),
            Opt("end", t("opt.media.end"), "text", "", placeholder="1:45"),
        ],
        run_each=lambda inp, outdir, o, ctx: convert.convert_media(
            inp, outdir, preset=o["preset"], quality=o["quality"], height=o["height"], start=o["start"],
            end=o["end"], hw=o["hw"], ctx=ctx),
        keywords="video ses audio mp4 mp3 mkv gif ffmpeg codec",
    ),
]


def _build_editor() -> ToolSpec:
    return _tool("editor", "organize", "▦", PDF, keywords="organize reorder page editor sirala duzenle")


# Sayfa düzenleyici özel bir sayfa; kartlarda yine de görünsün diye kayıt:
EDITOR = _build_editor()


def rebuild_specs() -> None:
    """Tüm tanımları etkin dilde yeniden oluşturur.

    Listeler, sözlük ve var olan ToolSpec nesneleri yerinde güncellenir; böylece bunları önceden
    içe aktaran modüllerin elindeki başvurular da (ör. main_window.ALL) yeni dile geçer.
    """
    GROUPS[:] = [(gid, t(f"group.{gid}"), color) for gid, color in GROUP_COLORS.items()]
    tools = []
    for new in _build_tools():
        spec = TOOL_MAP.get(new.id, new)
        if spec is not new:
            vars(spec).update(vars(new))
        tools.append(spec)
    TOOLS[:] = tools
    TOOL_MAP.clear()
    TOOL_MAP.update((spec.id, spec) for spec in tools)
    vars(EDITOR).update(vars(_build_editor()))


rebuild_specs()


def tools_for_files(files: list[Path]) -> list[ToolSpec]:
    exts = {f.suffix.lower() for f in files}
    return [spec for spec in [EDITOR] + TOOLS if exts and exts <= spec.accepts]

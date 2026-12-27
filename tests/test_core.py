"""Çekirdek işlemlerin testleri.  Çalıştırma:  python -m pytest -q tests"""
import shutil
import subprocess
from pathlib import Path

import pymupdf
import pytest
from PIL import Image

from evrak.core import convert, deps, pdf
from evrak.core.context import JobContext
from evrak.core.errors import Cancelled, ToolError
from evrak.core.ranges import parse_range_groups, parse_ranges


@pytest.fixture()
def sample(tmp_path) -> Path:
    d = pymupdf.open()
    for i in range(10):
        p = d.new_page()
        p.insert_text((72, 100), f"Sayfa {i + 1}", fontsize=20)
    d[3].set_rotation(90)
    path = tmp_path / "ornek.pdf"
    d.save(path)
    return path


@pytest.fixture()
def photo(tmp_path) -> Path:
    path = tmp_path / "foto.jpg"
    Image.new("RGB", (640, 480), (200, 50, 50)).save(path, quality=90)
    return path


def texts(path):
    return [p.get_text().strip() for p in pymupdf.open(path)]


# ---------------------------------------------------------------- aralıklar
def test_ranges():
    assert parse_ranges("1-3, 5, son", 10) == [0, 1, 2, 4, 9]
    assert parse_ranges("", 3) == [0, 1, 2]
    assert parse_ranges("8-", 10) == [7, 8, 9]
    assert parse_ranges("tek", 5) == [0, 2, 4]
    assert parse_ranges("çift", 5) == [1, 3]
    assert parse_ranges("3-1", 5) == [2, 1, 0]
    assert parse_range_groups("1-2, 3-", 5) == [[0, 1], [2, 3, 4]]
    with pytest.raises(ToolError):
        parse_ranges("11", 10)
    with pytest.raises(ToolError):
        parse_ranges("abc", 10)


# ---------------------------------------------------------------- PDF
def test_merge_with_image_and_bookmarks(sample, photo, tmp_path):
    out = tmp_path / "m.pdf"
    pdf.merge([sample, photo, sample], out)
    d = pymupdf.open(out)
    assert d.page_count == 21
    assert [t[1] for t in d.get_toc()] == ["ornek", "foto", "ornek"]


def test_split_modes(sample, tmp_path):
    assert len(pdf.split(sample, tmp_path, mode="each")) == 10
    parts = pdf.split(sample, tmp_path, mode="every", every=4)
    assert [pymupdf.open(p).page_count for p in parts] == [4, 4, 2]
    parts = pdf.split(sample, tmp_path, mode="ranges", spec="1-2, 3-")
    assert [pymupdf.open(p).page_count for p in parts] == [2, 8]


def test_split_creates_missing_outdir(sample, tmp_path):
    outdir = tmp_path / "yeni" / "alt"
    parts = pdf.split(sample, outdir, mode="ranges", spec="1-2, 3-")
    assert len(parts) == 2 and all(p.parent == outdir and p.exists() for p in parts)


def test_extract_delete_rotate(sample, tmp_path):
    pdf.extract_pages(sample, tmp_path / "e.pdf", spec="3,1")
    assert texts(tmp_path / "e.pdf") == ["Sayfa 3", "Sayfa 1"]
    pdf.delete_pages(sample, tmp_path / "d.pdf", spec="1-9")
    assert texts(tmp_path / "d.pdf") == ["Sayfa 10"]
    with pytest.raises(ToolError):
        pdf.delete_pages(sample, tmp_path / "x.pdf", spec="1-10")
    pdf.rotate(sample, tmp_path / "r.pdf", angle=90, spec="4")
    assert pymupdf.open(tmp_path / "r.pdf")[3].rotation == 180


@pytest.mark.parametrize("level", ["lossless", "balanced", "strong", "print"])
def test_compress_never_grows(sample, photo, tmp_path, level):
    src = tmp_path / "big.pdf"
    pdf.merge([sample, photo, photo], src)
    out = tmp_path / f"c_{level}.pdf"
    pdf.compress(src, out, level=level)
    assert out.stat().st_size <= src.stat().st_size
    assert pymupdf.open(out).page_count == 12
    assert not list(tmp_path.glob(".*"))  # yarım kalan geçici dosya yok


def test_images_roundtrip(sample, photo, tmp_path):
    imgs = pdf.pdf_to_images(sample, tmp_path, fmt="jpg", dpi=50, spec="1-3")
    assert len(imgs) == 3 and all(p.suffix == ".jpg" for p in imgs)
    out = tmp_path / "i.pdf"
    pdf.images_to_pdf([photo, photo], out, page_size="a4", margin_mm=10)
    d = pymupdf.open(out)
    assert d.page_count == 2 and d[0].rect.width > d[0].rect.height  # yatay fotoğraf → yatay A4


def test_exif_orientation_applied(tmp_path):
    im = Image.new("RGB", (400, 200), "blue")
    exif = im.getexif()
    exif[0x0112] = 6  # 90° döndürülmüş telefon fotoğrafı
    path = tmp_path / "tel.jpg"
    im.save(path, exif=exif.tobytes())
    out = tmp_path / "tel.pdf"
    pdf.images_to_pdf([path], out, page_size="fit")
    r = pymupdf.open(out)[0].rect
    assert r.height > r.width


def test_encrypt_decrypt(sample, tmp_path):
    enc = tmp_path / "enc.pdf"
    pdf.encrypt(sample, enc, user_password="gizli")
    with pytest.raises(ToolError):
        pdf.open_pdf(enc)
    with pytest.raises(ToolError):
        pdf.decrypt(enc, tmp_path / "x.pdf", password="yanlış")
    pdf.decrypt(enc, tmp_path / "dec.pdf", password="gizli")
    assert texts(tmp_path / "dec.pdf")[0] == "Sayfa 1"


def test_watermark_and_numbers_turkish(sample, tmp_path):
    pdf.watermark(sample, tmp_path / "w.pdf", text="GİZLİ Şirket")
    assert "GİZLİ Şirket" in pymupdf.open(tmp_path / "w.pdf")[0].get_text()
    pdf.page_numbers(sample, tmp_path / "n.pdf", fmt="Sayfa {n} / {toplam}", skip_first=True)
    d = pymupdf.open(tmp_path / "n.pdf")
    assert "Sayfa 1 / 9" in d[1].get_text() and "/ 9" not in d[0].get_text()


def test_text_and_metadata(sample, tmp_path):
    pdf.pdf_to_text(sample, tmp_path / "t.txt")
    assert "Sayfa 10" in (tmp_path / "t.txt").read_text(encoding="utf-8")
    pdf.set_metadata(sample, tmp_path / "md.pdf", title="Başlık", author="Ben")
    assert pdf.read_metadata(tmp_path / "md.pdf")["title"] == "Başlık"


def test_not_a_pdf(tmp_path):
    bad = tmp_path / "bozuk.pdf"
    bad.write_bytes(b"bu bir pdf degil")
    with pytest.raises(ToolError):
        pdf.compress(bad, tmp_path / "x.pdf")


@pytest.mark.skipif(not deps.has_module("pdf2docx"), reason="pdf2docx yok")
def test_pdf_to_word(sample, tmp_path):
    out = tmp_path / "w.docx"
    pdf.pdf_to_word(sample, out)
    assert out.stat().st_size > 1000


@pytest.mark.skipif(not (deps.ocrmypdf_cmd() and "tur" in deps.tesseract_langs()), reason="OCR yok")
def test_ocr_turkish(tmp_path):
    from evrak.core import fonts
    d = pymupdf.open()
    p = d.new_page()
    p.insert_text((60, 120), "Çağrı Işık İstanbul'da öğrenci", fontsize=22,
                  fontfile=fonts.find_font(), fontname="F0")
    pix = p.get_pixmap(dpi=200)
    img = tmp_path / "scan.png"
    pix.save(str(img))
    scan = tmp_path / "scan.pdf"
    pdf.images_to_pdf([img], scan, page_size="a4")
    pdf.ocr(scan, tmp_path / "o.pdf")
    assert "İstanbul" in pymupdf.open(tmp_path / "o.pdf")[0].get_text()


# ---------------------------------------------------------------- dönüştürücü
@pytest.mark.parametrize("fmt", convert.image_output_choices())
def test_image_formats(photo, tmp_path, fmt):
    out = convert.convert_image(photo, tmp_path, fmt=fmt, max_side=320)
    assert out[0].exists() and out[0].stat().st_size > 0


def test_jpg_from_transparent_png(tmp_path):
    src = tmp_path / "t.png"
    Image.new("RGBA", (100, 100), (0, 0, 0, 0)).save(src)
    out = convert.convert_image(src, tmp_path, fmt="jpg")[0]
    assert Image.open(out).getpixel((5, 5)) == (255, 255, 255)


@pytest.mark.skipif(not deps.soffice(), reason="LibreOffice yok")
def test_csv_semicolon_to_xlsx_to_pdf(tmp_path):
    src = tmp_path / "tablo.csv"
    src.write_text("Ad;Şehir\nAyşe;İstanbul\n", encoding="utf-8")
    xlsx = convert.convert_document(src, tmp_path, fmt="xlsx")[0]
    out = convert.convert_document(xlsx, tmp_path, fmt="pdf")[0]
    t = pymupdf.open(out)[0].get_text()
    assert "İstanbul" in t and "Ayşe;" not in t  # noktalı virgül sütun ayırıcı olarak tanındı


@pytest.mark.skipif(not deps.ffmpeg(), reason="FFmpeg yok")
def test_media(tmp_path):
    src = tmp_path / "v.mp4"
    subprocess.run([deps.ffmpeg(), "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=15",
                    "-f", "lavfi", "-i", "sine", "-t", "2", "-c:v", "libx264", "-c:a", "aac", "-shortest", str(src)],
                   check=True)
    for preset in ("mp4_h264", "mp3", "gif", "remux_mkv"):
        out = convert.convert_media(src, tmp_path, preset=preset)[0]
        assert out.exists() and out.stat().st_size > 0
    cut = convert.convert_media(src, tmp_path, preset="opus", start="0:00.5", end="1.5")[0]
    assert abs(convert.probe(cut)["duration"] - 1.0) < 0.15
    with pytest.raises(ToolError):
        convert.convert_media(cut, tmp_path, preset="mp4_h264")  # görüntüsüz dosyadan video olmaz


@pytest.mark.skipif(not deps.ffmpeg(), reason="FFmpeg yok")
def test_cancel_leaves_no_partial_file(tmp_path):
    import threading
    src = tmp_path / "v.mp4"
    subprocess.run([deps.ffmpeg(), "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30",
                    "-t", "20", "-c:v", "libx264", "-preset", "ultrafast", str(src)], check=True)
    ctx = JobContext()
    threading.Timer(0.4, ctx.cancel).start()
    with pytest.raises(Cancelled):
        convert.convert_media(src, tmp_path, preset="mkv_av1", quality="high", ctx=ctx)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["v.mp4"]


# ---------------------------------------------------------------- yeni PDF araçları ve hata düzeltmeleri

def test_crop_rotated_and_normal(sample, tmp_path):
    out = tmp_path / "cropped.pdf"
    orig_rot_rect = pymupdf.open(sample)[3].rect
    pdf.crop_pages(sample, out, left_mm=20, top_mm=10, right_mm=5, bottom_mm=5, spec="1, 4")
    d = pymupdf.open(out)
    # Sayfa 4 (90° dönük) yatay genişlikten 25mm (~70.9pt), yükseklikten 15mm (~42.5pt) kısalmalı
    assert abs((orig_rot_rect.width - d[3].rect.width) - 25 * 72 / 25.4) < 1.5
    assert abs((orig_rot_rect.height - d[3].rect.height) - 15 * 72 / 25.4) < 1.5


def test_sign_pdf_defaults_to_last_page(sample, tmp_path):
    sig = tmp_path / "imza.png"
    Image.new("RGBA", (200, 80), (10, 30, 120, 220)).save(sig)
    out = tmp_path / "signed.pdf"
    pdf.sign_pdf(sample, out, stamp=sig, position="bottom-right", width_mm=40)
    d = pymupdf.open(out)
    assert len(d[0].get_images()) == 0
    assert len(d[-1].get_images()) == 1


def test_redact_exact_word_and_case(tmp_path):
    src = tmp_path / "r.pdf"
    d = pymupdf.open()
    p = d.new_page()
    p.insert_text((72, 100), "secret SECRET SECRET_TOKEN keep", fontsize=14)
    d.save(src)
    d.close()

    out = tmp_path / "red.pdf"
    pdf.redact(src, out, text="SECRET", whole_word=True, case_sensitive=True)
    txt = pymupdf.open(out)[0].get_text()
    assert "SECRET_TOKEN" in txt
    assert "secret" in txt
    assert "keep" in txt
    assert "SECRET" not in txt.split()


def test_redact_whole_word_next_to_punctuation(tmp_path):
    src = tmp_path / "r.pdf"
    d = pymupdf.open()
    d.new_page().insert_text((72, 100), "TC:12345 9123456 Ahmet'in Ahmetler", fontsize=14)
    d.save(src)
    d.close()

    s1, s2 = tmp_path / "r1.pdf", tmp_path / "r2.pdf"
    pdf.redact(src, s1, text="12345", whole_word=True)
    pdf.redact(s1, s2, text="Ahmet", whole_word=True)
    txt = pymupdf.open(s2)[0].get_text()
    assert "TC:" in txt and "TC:12345" not in txt
    assert "'in" in txt and "Ahmet'in" not in txt
    assert "9123456" in txt and "Ahmetler" in txt  # kelime içindeki geçişler korunur


def test_nup_flatten_repair(sample, tmp_path):
    # Form alanı ekleyip sabitle
    with_form = tmp_path / "form.pdf"
    d = pymupdf.open(sample)
    w = pymupdf.Widget()
    w.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
    w.field_name = "ad"
    w.field_value = "Deneme"
    w.rect = pymupdf.Rect(72, 150, 260, 180)
    d[0].add_widget(w)
    d[0].add_freetext_annot(pymupdf.Rect(72, 220, 260, 250), "Notum", fontsize=12)
    d.save(with_form)
    d.close()

    baked = tmp_path / "baked.pdf"
    pdf.flatten_pdf(with_form, baked)
    assert len(list(pymupdf.open(baked)[0].widgets())) == 0

    nup_out = tmp_path / "nup.pdf"
    pdf.nup(sample, nup_out, per_sheet=4)
    assert pymupdf.open(nup_out).page_count == 3  # 10 sayfa -> 3 yaprak

    nup_form = tmp_path / "nup_form.pdf"
    pdf.nup(with_form, nup_form, per_sheet=4)
    sheet_text = pymupdf.open(nup_form)[0].get_text()
    assert "Deneme" in sheet_text and "Notum" in sheet_text  # form alanı ve açıklama yaprağa işlendi

    rep_out = tmp_path / "repaired.pdf"
    pdf.repair_pdf(sample, rep_out)
    assert pymupdf.open(rep_out).page_count == 10


def test_compress_ultra_and_skip_unchanged(sample, tmp_path):
    out = tmp_path / "u.pdf"
    res = pdf.compress(sample, out, level="ultra", skip_if_not_smaller=True)
    # Metin ağırlıklı küçük PDF zaten küçükse gereksiz kopya oluşturulmamalı
    if not res:
        assert not out.exists()
    else:
        assert out.stat().st_size < sample.stat().st_size


def test_encrypt_confirm_mismatch(sample, tmp_path):
    with pytest.raises(ToolError):
        pdf.encrypt(sample, tmp_path / "e.pdf", user_password="abc", confirm_password="xyz")


def test_metadata_keep_blank_preserves_existing(sample, tmp_path):
    s1 = tmp_path / "m1.pdf"
    pdf.set_metadata(sample, s1, title="Orijinal", author="Yazar1")
    s2 = tmp_path / "m2.pdf"
    pdf.set_metadata(s1, s2, title="", author="Yazar2", keep_blank=True)
    md = pdf.read_metadata(s2)
    assert md["title"] == "Orijinal" and md["author"] == "Yazar2"


def test_image_to_pdf_honors_resize_and_strip_meta(tmp_path):
    im = Image.new("RGB", (800, 600), (10, 120, 200))
    exif = im.getexif()
    exif[0x010F] = "SecretCamera"
    src = tmp_path / "big.jpg"
    im.save(src, "JPEG", quality=95, exif=exif.tobytes())
    out = convert.convert_image(src, tmp_path, fmt="pdf", max_side=200, strip_meta=True)[0]
    d = pymupdf.open(out)
    img_info = d.extract_image(d[0].get_images()[0][0])
    assert max(img_info["width"], img_info["height"]) <= 200
    assert b"SecretCamera" not in img_info["image"]


@pytest.mark.skipif(not deps.has_module("openpyxl"), reason="openpyxl yok")
def test_pdf_to_excel(tmp_path):
    src = tmp_path / "tab.pdf"
    d = pymupdf.open()
    p = d.new_page()
    for r, row in enumerate([["Ad", "Adet"], ["Elma", "3"], ["Armut", "5"]]):
        for c, val in enumerate(row):
            rect = pymupdf.Rect(60 + c * 120, 80 + r * 28, 180 + c * 120, 108 + r * 28)
            p.draw_rect(rect, color=(0, 0, 0), width=1)
            p.insert_text((rect.x0 + 6, rect.y0 + 18), val, fontsize=11)
    d.save(src)
    d.close()
    out = tmp_path / "tab.xlsx"
    pdf.pdf_to_excel(src, out)
    import openpyxl
    wb = openpyxl.load_workbook(out)
    assert wb.active["A1"].value == "Ad" and wb.active["B3"].value == "5"


@pytest.mark.skipif(not deps.has_module("openpyxl"), reason="openpyxl yok")
def test_pdf_to_excel_drops_empty_columns(tmp_path):
    src = tmp_path / "tab.pdf"
    d = pymupdf.open()
    p = d.new_page()
    xs = [60, 180, 220, 340]  # ortadaki dar sütun tamamen boş
    for r, row in enumerate([["Ad", "", "Adet"], ["Elma", "", "3"], ["Armut", "", "5"]]):
        for c, val in enumerate(row):
            rect = pymupdf.Rect(xs[c], 80 + r * 28, xs[c + 1], 108 + r * 28)
            p.draw_rect(rect, color=(0, 0, 0), width=1)
            if val:
                p.insert_text((rect.x0 + 6, rect.y0 + 18), val, fontsize=11)
    d.save(src)
    d.close()
    out = tmp_path / "tab.xlsx"
    pdf.pdf_to_excel(src, out)
    import openpyxl
    rows = list(openpyxl.load_workbook(out).active.iter_rows(values_only=True))
    assert rows == [("Ad", "Adet"), ("Elma", "3"), ("Armut", "5")]


@pytest.mark.skipif(not deps.soffice(), reason="LibreOffice yok")
def test_pdf_to_pptx(sample, tmp_path):
    out = tmp_path / "slides.pptx"
    pdf.pdf_to_pptx(sample, out, dpi=96, spec="1-2")
    assert out.exists() and out.stat().st_size > 1000


@pytest.mark.skipif(not deps.ffmpeg(), reason="FFmpeg yok")
def test_odd_dimension_video_succeeds(tmp_path):
    odd = tmp_path / "odd.gif"
    Image.new("RGB", (161, 121), "red").save(odd)
    out = convert.convert_media(odd, tmp_path, preset="mp4_h264")[0]
    assert out.exists() and out.stat().st_size > 0

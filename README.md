# Evrak

CachyOS / Arch için **çevrimdışı** PDF ve dosya dönüştürme uygulaması. PDF24 ve iLovePDF'in yaptıklarının
çoğunu yapar, ama **dosyaların bilgisayarından hiç çıkmaz**. Uygulamada ağ kodu yok, tüm işlemler yerel
araçlarla yapılır.

## Kurulum

```bash
cd evrak
./install.sh
```

- Eksik sistem paketlerini `pacman` ile kurar (sudo şifresi sorar). Zaten kurulu olanlara dokunmaz.
- Uygulamayı `~/.local/share/evrak` altına kendi Python ortamıyla (venv) kurar. Sistemin Python'u kirlenmez.
- Uygulama menüsüne **Evrak** ekler.
- Dolphin'de sağ tık menüsüne **Evrak ile** alt menüsünü ekler (Birleştir, Sıkıştır, Word'e çevir, OCR…).
- Sonunda hangi bileşenin çalıştığını listeler.

| Seçenek | Ne yapar |
|---|---|
| `./install.sh --no-office` | LibreOffice'i kurmaz (~400 MB tasarruf; Office ↔ PDF araçları çalışmaz) |
| `./install.sh --no-system` | pacman'e hiç dokunmaz |

Güncellemek için yeni sürümü indirip `./install.sh`'ı tekrar çalıştırman yeterli.
Kaldırmak için: `./uninstall.sh` (ayarları da silmek için `--purge`). Sistem paketleri yerinde kalır.

> Terminalden `evrak` yazabilmek için `~/.local/bin` PATH'te olmalı. CachyOS'un varsayılan kabuğu fish'te
> bunu bir kez `fish_add_path ~/.local/bin` ile ayarlarsın. Menü ve Dolphin bundan etkilenmez.

## Araçlar

**PDF düzenleme:** Sayfa Düzenleyici (küçük resimler, sürükle-bırak sıralama, döndür, sil, çoğalt,
başka PDF ekle) · Birleştir (PDF ve görselleri karışık birleştirir, dosya adlarıyla yer imi ekler) ·
Böl (her sayfa / her N sayfa / özel aralıklar) · Sayfa Seç · Sayfa Sil · Döndür

**Optimize:** Sıkıştır (Ghostscript; 4 seviye. Çıktı orijinalden büyük olursa orijinali korur) ·
OCR (Türkçe + İngilizce; eğik taramayı düzeltir, ters sayfayı çevirir) · PDF/A-2b

**PDF dönüştür:** PDF → Word · Office → PDF (DOCX, XLSX, PPTX, ODT, RTF, TXT, MD…) · PDF → Görsel
(PNG, JPG, WEBP, TIFF; 72–600 DPI) · Görsel → PDF (HEIC dahil; telefon fotoğraflarının yönünü düzeltir) ·
PDF → Metin · Gömülü görselleri orijinal kalitede çıkar

**İşaretle:** Filigran · Sayfa numarası · Belge bilgileri (başlık, yazar; iz bilgilerini temizleme)

**Güvenlik:** Parola koy (AES-256; yazdırma, kopyalama ve düzenleme izinleri) · Parola kaldır

**Genel dönüştürücü:**
- **Belge:** DOCX ⇄ ODT ⇄ RTF ⇄ TXT ⇄ HTML ⇄ EPUB ⇄ Markdown, XLSX ⇄ ODS ⇄ CSV, PPTX ⇄ ODP, hepsi → PDF.
  CSV'de `;` ayırıcısını kendisi tanır (Türkçe Excel çıktıları için).
- **Görsel:** JPG, PNG, WEBP, AVIF, HEIC, TIFF, BMP, GIF, ICO, PDF. Boyutlandırma ve EXIF/konum silme seçenekleri var.
- **Ses/Video (FFmpeg):** MP4 H.264 · MP4 H.265 · MKV AV1 · WebM VP9 · yeniden kodlamadan MP4/MKV'ye taşıma ·
  GIF · MP3 · M4A/AAC · Opus · FLAC · WAV · OGG. Kalite ve çözünürlük ayarlanabilir, kırpma (başlangıç/bitiş)
  yapılabilir. VAAPI (AMD/Intel) ve NVENC (NVIDIA) desteği var: listede yalnızca bilgisayarında gerçekten
  çalışan seçenekler görünür. GPU başarısız olursa işlem otomatik olarak işlemciyle devam eder.

Hepsi **toplu** çalışır: 50 dosyayı birden sürükleyip tek seferde sıkıştırabilirsin. Bir dosya hata verirse
diğerleri yine işlenir.

## Kullanım ipuçları

- Ana sayfaya dosya **bırakırsan**, o dosyayla yapılabilecek işlemler menü olarak çıkar.
- Dolphin'de dosyaya sağ tıklayıp **Evrak ile → …** dersen araç dosya yüklü halde açılır.
- `Ctrl+F` araç arar, `Ctrl+O` dosya ekler, `Ctrl+Enter` başlatır, `Esc` iptal eder.
- Sayfa düzenleyicide: `Del` siler, `Ctrl+R`/`Ctrl+L` döndürür, `Ctrl+S` kaydeder.
- Sayfa aralıkları: `1-3, 5, 8-` · `son` · `tek` · `çift`
- Çıktılar varsayılan olarak kaynak dosyanın yanına kaydedilir. **Hiçbir dosyanın üzerine yazılmaz**:
  aynı ad varsa `ad (1).pdf` olur. Kaydetme atomiktir, iptal ya da çökme yarım dosya bırakmaz.
- Komut satırı: `evrak --list-tools`, `evrak --tool compress dosya.pdf`

## Sınırlar

- **PDF → Word hiçbir araçta kusursuz değildir.** PDF'te "paragraf" kavramı yok, sadece konumlandırılmış
  harfler var. Düz metinli belgelerde iyi sonuç verir. Karmaşık tablo, çok sütunlu dergi düzeni ve formlarda
  düzen bozulabilir, bazı satır sonları birleşebilir. Taranmış PDF'te önce **OCR** uygula (uygulama bunu
  zaten uyarır).
- **Office → PDF** LibreOffice ile yapılır. Word'ün kendi yazı tipleri (Calibri, Cambria) sistemde yoksa
  benzerleri kullanılır. Bu yüzden `install.sh`, Calibri, Cambria, Arial ve Times ile metrik olarak uyumlu
  yazı tiplerini de kurar (`ttf-carlito`, `ttf-caladea`, `ttf-liberation`). Yine de karmaşık belgelerde
  küçük kaymalar olabilir. İlk dönüşüm, LibreOffice ilk kez açıldığı için birkaç saniye sürer.
- **Sıkıştırma** zaten optimize edilmiş, metin ağırlıklı PDF'lerde az kazandırır. Asıl kazanç taranmış ve
  fotoğraflı belgelerde olur.
- **Parola kaldırma** yalnızca parolayı bildiğin dosyalar içindir. Uygulama parola kırmaz.
- AV1 kodlaması işlemcide H.264'ten yavaştır. Uzun videolarda H.265 iyi bir orta yoldur.

## Teknik

Python 3 + Qt 6 (PySide6). Sistem PySide6'sı kullanıldığı için KDE/Breeze temasına (koyu tema dahil) uyar.

| Bileşen | Görev | Kaynak |
|---|---|---|
| PyMuPDF | Temel PDF işlemleri, görüntüleme | pacman `python-pymupdf` |
| pikepdf | AES-256 şifreleme | pacman `python-pikepdf` |
| Ghostscript | Sıkıştırma | pacman `ghostscript` |
| OCRmyPDF + Tesseract | OCR, PDF/A | pip `ocrmypdf` (Arch'ta sadece AUR'da var), pacman `tesseract-data-tur` |
| pdf2docx | PDF → Word | pip |
| LibreOffice | Office dönüşümleri | pacman `libreoffice-fresh` |
| Pandoc | Markdown/EPUB | pacman `pandoc-cli` |
| FFmpeg | Ses/video | pacman `ffmpeg` |
| pillow-heif | HEIC/AVIF | pip |

Ağır işler (OCR, PDF→Word, FFmpeg, LibreOffice) ayrı süreçte çalışır. Böylece arayüz donmaz ve iptal anında
gerçekleşir.

Testler:

```bash
~/.local/share/evrak/venv/bin/python -m pip install pytest
cd evrak && ~/.local/share/evrak/venv/bin/python -m pytest -q tests
```

Proje yapısı: `evrak/core/` (arayüzden bağımsız işlemler), `evrak/ui/` (Qt arayüzü;
araçlar `ui/specs.py` içinde bildirimsel olarak tanımlı, yeni araç eklemek tek bir kayıt eklemektir).

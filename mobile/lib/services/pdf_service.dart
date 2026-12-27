// Offline PDF operations for Evrak Mobile (Syncfusion PDF + pdfx + image).
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:isolate';
import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:image/image.dart' as img;
import 'package:path_provider/path_provider.dart';
import 'package:pdfx/pdfx.dart' as pdfx;
import 'package:syncfusion_flutter_pdf/pdf.dart';

import 'image_service.dart';

class EvrakPdfService {
  const EvrakPdfService._();

  static const double _a4Short = 595;
  static const double _a4Long = 842;
  static const double _margin = 28;

  /// Upper bound for one rendered page, to avoid exhausting device memory.
  static const double _maxRenderPixels = 40000000;

  // ---------------------------------------------------------------- Ranges

  /// Parses a 1-based page [spec] into unique **zero-based** page indices.
  ///
  /// Supports `1-3, 5, 8-`, `-4`, `odd`/`tek`, `even`/`çift` and
  /// `last`/`son`. An empty spec selects every page. The written order is
  /// kept, so `3,1` and `5-3` yield pages in that order. A range may run past
  /// the end of the document; a page or range start outside it is an error.
  static List<int> parseRanges(String spec, int pageCount) {
    if (pageCount < 1) {
      throw ArgumentError.value(pageCount, 'pageCount', 'Must be positive');
    }
    // Lower-casing "İ" leaves a combining dot, which would break "ÇİFT".
    final normalized = spec
        .toLowerCase()
        .replaceAll('\u0307', '')
        .replaceAll(RegExp('[\u2013\u2014]'), '-')
        .trim();
    if (normalized.isEmpty) return List<int>.generate(pageCount, (i) => i);

    final result = <int>{};
    for (final raw in normalized.split(RegExp('[,;]'))) {
      final token = raw.trim();
      if (token.isEmpty) continue;
      switch (token) {
        case 'odd' || 'tek':
          for (var i = 0; i < pageCount; i += 2) {
            result.add(i);
          }
        case 'even' || 'çift' || 'cift':
          for (var i = 1; i < pageCount; i += 2) {
            result.add(i);
          }
        default:
          result.addAll(_parseToken(token, pageCount));
      }
    }
    if (result.isEmpty) {
      throw FormatException('No pages match the selection', spec);
    }
    return result.toList();
  }

  static Iterable<int> _parseToken(String token, int pageCount) sync* {
    int parsePage(String value) {
      if (value == 'last' || value == 'son') return pageCount;
      final page = int.tryParse(value);
      if (page == null || page < 1) {
        throw FormatException('Invalid page', value);
      }
      return page;
    }

    final match = RegExp(r'^(\d+|last|son)?\s*(-)?\s*(\d+|last|son)?$')
        .firstMatch(token);
    final first = match?.group(1);
    final second = match?.group(3);
    final isRange = match?.group(2) != null;
    if (match == null ||
        (first == null && second == null) ||
        (!isRange && (first == null || second != null))) {
      throw FormatException('Invalid page range', token);
    }

    final start = first == null ? 1 : parsePage(first);
    if (start > pageCount) {
      throw FormatException('Page $start exceeds page count $pageCount', token);
    }
    if (!isRange) {
      yield start - 1;
      return;
    }
    final end =
        second == null ? pageCount : math.min(parsePage(second), pageCount);
    final step = end >= start ? 1 : -1;
    for (var page = start; page != end + step; page += step) {
      yield page - 1;
    }
  }

  // ------------------------------------------------------- Page operations

  /// Combines PDFs and images, in order.
  ///
  /// Page content is copied as templates, so interactive elements such as
  /// links, form fields and bookmarks are not carried over.
  static Future<File> mergePdfs(List<File> inputs) async {
    if (inputs.isEmpty) {
      throw ArgumentError.value(inputs, 'inputs', 'Must not be empty');
    }
    final target = PdfDocument();
    // Templates refer to their source, which must stay open until saving.
    final sources = <PdfDocument>[];
    try {
      for (final input in inputs) {
        final bytes = await input.readAsBytes();
        if (_looksLikePdf(bytes)) {
          final source = PdfDocument(inputBytes: bytes);
          sources.add(source);
          for (var i = 0; i < source.pages.count; i++) {
            _copyPage(source.pages[i], target);
          }
        } else {
          await _addImagePage(target, bytes, stripExif: true);
        }
      }
      return await _writeUnique(
        '${_stem(inputs.first)}_merged',
        'pdf',
        await _save(target),
      );
    } finally {
      target.dispose();
      for (final source in sources) {
        source.dispose();
      }
    }
  }

  /// Splits [input] by [mode]: `each` page, `every` [every] pages, or
  /// `ranges`, where each comma-separated part of [spec] becomes one file.
  static Future<List<File>> splitPdf(
    File input, {
    required String mode,
    int every = 2,
    String spec = '',
  }) async {
    final bytes = await input.readAsBytes();
    final count = await _withDocument(bytes, (doc) => doc.pages.count);

    final List<List<int>> groups;
    switch (mode) {
      case 'each':
        groups = _chunks(count, 1);
      case 'every':
        if (every < 1) {
          throw ArgumentError.value(every, 'every', 'Must be at least 1');
        }
        groups = _chunks(count, every);
      case 'ranges':
        groups = [
          for (final part in spec.split(RegExp('[,;]')))
            if (part.trim().isNotEmpty) parseRanges(part, count),
        ];
        if (groups.isEmpty) {
          throw ArgumentError.value(spec, 'spec', 'Must not be empty');
        }
      default:
        throw ArgumentError.value(mode, 'mode', 'Unknown split mode');
    }

    final digits = groups.length.toString().length;
    final outputs = <File>[];
    try {
      for (var i = 0; i < groups.length; i++) {
        final part = (i + 1).toString().padLeft(digits, '0');
        outputs.add(await _writeUnique(
          '${_stem(input)}_part$part',
          'pdf',
          await _selectPages(bytes, groups[i]),
        ));
      }
    } catch (_) {
      await _deleteAll(outputs);
      rethrow;
    }
    return outputs;
  }

  static Future<File> extractPages(File input, String spec) async {
    final bytes = await input.readAsBytes();
    final pages = await _withDocument(
      bytes,
      (doc) => parseRanges(spec, doc.pages.count),
    );
    return _writeUnique(
      '${_stem(input)}_extracted',
      'pdf',
      await _selectPages(bytes, pages),
    );
  }

  static Future<File> deletePages(File input, String spec) async {
    if (spec.trim().isEmpty) {
      throw ArgumentError.value(spec, 'spec', 'Select the pages to delete');
    }
    final bytes = await input.readAsBytes();
    final kept = await _withDocument(bytes, (doc) {
      final removed = parseRanges(spec, doc.pages.count).toSet();
      return [
        for (var i = 0; i < doc.pages.count; i++)
          if (!removed.contains(i)) i,
      ];
    });
    if (kept.isEmpty) {
      throw ArgumentError.value(spec, 'spec', 'Cannot delete every page');
    }
    return _writeUnique(
      '${_stem(input)}_deleted',
      'pdf',
      await _selectPages(bytes, kept),
    );
  }

  /// Rotates pages clockwise by [angle], relative to their current rotation.
  static Future<File> rotatePdf(
    File input,
    int angle, {
    String spec = '',
  }) {
    if (angle != 90 && angle != 180 && angle != 270) {
      throw ArgumentError.value(angle, 'angle', 'Must be 90, 180 or 270');
    }
    return _edit(input, 'rotated', (doc) {
      for (final index in parseRanges(spec, doc.pages.count)) {
        final page = doc.pages[index];
        final turns = _quarterTurns(page.rotation) + angle ~/ 90;
        page.rotation = _rotationFromTurns(turns);
      }
    });
  }

  // ----------------------------------------------------------- Compression

  /// Rewrites [input] with maximum stream compression and cleared document
  /// information.
  ///
  /// `strong` also tries replacing pages with JPEG renderings, which makes
  /// text unselectable, and uses that version only if it is smaller. If
  /// nothing beats the original, an unmodified copy of it is returned.
  static Future<File> compressPdf(
    File input, {
    String level = 'balanced',
  }) async {
    final original = await input.readAsBytes();
    List<int> best = original;

    final rewritten = await _withDocument(original, (doc) {
      _clearInformation(doc);
      return _save(doc);
    });
    if (rewritten.length < best.length) best = rewritten;

    if (level == 'strong') {
      final rasterized = await _rasterize(input);
      if (rasterized.length < best.length) best = rasterized;
    }
    return _writeUnique('${_stem(input)}_compressed', 'pdf', best);
  }

  static Future<List<int>> _rasterize(File input) async {
    final target = PdfDocument();
    try {
      await _renderPages(
        input,
        format: pdfx.PdfPageImageFormat.jpeg,
        dpi: 120,
        quality: 60,
        onPage: (_, size, bytes) async {
          _addPage(target, size).graphics.drawImage(
                PdfBitmap(bytes),
                ui.Offset.zero & size,
              );
        },
      );
      return await _save(target);
    } finally {
      target.dispose();
    }
  }

  // ------------------------------------------------------------ Conversion

  /// Places each image on its own page, sized to fit within A4.
  static Future<File> imagesToPdf(
    List<File> images, {
    bool stripExif = true,
  }) async {
    if (images.isEmpty) {
      throw ArgumentError.value(images, 'images', 'Must not be empty');
    }
    final doc = PdfDocument();
    try {
      for (final image in images) {
        await _addImagePage(
          doc,
          await image.readAsBytes(),
          stripExif: stripExif,
        );
      }
      return await _writeUnique(_stem(images.first), 'pdf', await _save(doc));
    } finally {
      doc.dispose();
    }
  }

  /// Exports pages as `png` or `jpg`. Very large pages are rendered below
  /// [dpi] when needed to stay within the memory limit.
  static Future<List<File>> pdfToImages(
    File input, {
    String fmt = 'png',
    int dpi = 150,
    String spec = '',
  }) async {
    final ext = switch (fmt.trim().toLowerCase()) {
      'png' => 'png',
      'jpg' || 'jpeg' => 'jpg',
      _ => throw ArgumentError.value(fmt, 'fmt', 'Must be png or jpg'),
    };
    if (dpi < 1) {
      throw ArgumentError.value(dpi, 'dpi', 'Must be positive');
    }

    final outputs = <File>[];
    try {
      await _renderPages(
        input,
        format: ext == 'png'
            ? pdfx.PdfPageImageFormat.png
            : pdfx.PdfPageImageFormat.jpeg,
        dpi: dpi,
        quality: 90,
        spec: spec,
        onPage: (index, _, bytes) async {
          final number = (index + 1).toString().padLeft(3, '0');
          outputs.add(
            await _writeUnique('${_stem(input)}_page$number', ext, bytes),
          );
        },
      );
    } catch (_) {
      await _deleteAll(outputs);
      rethrow;
    }
    return outputs;
  }

  /// Extracts embedded text as UTF-8. Scanned pages have none and need OCR.
  static Future<File> pdfToText(File input) async {
    final text = await _withDocument(await input.readAsBytes(), (doc) {
      final extractor = PdfTextExtractor(doc);
      return [
        for (var i = 0; i < doc.pages.count; i++)
          extractor.extractText(startPageIndex: i, endPageIndex: i).trimRight(),
      ].join('\n\n');
    });
    return _writeUnique(_stem(input), 'txt', utf8.encode(text));
  }

  // -------------------------------------------------------------- Stamping

  /// Draws [text] across the centre of the selected pages. A positive [angle]
  /// tilts it counter-clockwise.
  static Future<File> addWatermark(
    File input, {
    required String text,
    double opacity = 0.25,
    double angle = 45,
    double fontSize = 48,
    String spec = '',
  }) async {
    final content = text.trim();
    if (content.isEmpty) {
      throw ArgumentError.value(text, 'text', 'Must not be empty');
    }
    if (!(opacity >= 0 && opacity <= 1)) {
      throw ArgumentError.value(opacity, 'opacity', 'Must be from 0 to 1');
    }
    if (!(fontSize > 0 && fontSize.isFinite)) {
      throw ArgumentError.value(fontSize, 'fontSize', 'Must be positive');
    }

    // Built-in PDF fonts lack characters such as "ş" and "ğ", so any text
    // beyond ASCII is drawn by the platform's text engine as an image.
    final isAscii = content.codeUnits.every(
      (c) => c == 0x0A || (c >= 0x20 && c <= 0x7E),
    );
    final raster = isAscii ? null : await _rasterizeText(content, fontSize);

    return _edit(input, 'watermarked', (doc) {
      final font = PdfStandardFont(PdfFontFamily.helvetica, fontSize);
      final brush = PdfSolidBrush(PdfColor(128, 128, 128));
      final bitmap = raster == null ? null : PdfBitmap(raster.png);
      final size = raster?.size ?? font.measureString(content);
      final bounds = ui.Rect.fromCenter(
        center: ui.Offset.zero,
        // Slack keeps rounding from wrapping the last word.
        width: size.width + (bitmap == null ? 2 : 0),
        height: size.height + (bitmap == null ? 2 : 0),
      );

      for (final index in parseRanges(spec, doc.pages.count)) {
        final page = doc.pages[index];
        final area = _visibleSize(page);
        final graphics = page.graphics;
        final state = graphics.save();
        graphics.setTransparency(opacity);
        graphics.translateTransform(area.width / 2, area.height / 2);
        graphics.rotateTransform(-angle);
        if (bitmap != null) {
          graphics.drawImage(bitmap, bounds);
        } else {
          graphics.drawString(content, font, brush: brush, bounds: bounds);
        }
        graphics.restore(state);
      }
    });
  }

  /// Numbers the pages from [start]. With [skipFirst], the first page is left
  /// blank but still counted, so the second page shows `start + 1`.
  static Future<File> addPageNumbers(
    File input, {
    String position = 'bottom-center',
    int start = 1,
    bool skipFirst = false,
  }) {
    _checkPosition(position);
    return _edit(input, 'numbered', (doc) {
      final font = PdfStandardFont(PdfFontFamily.helvetica, 11);
      final brush = PdfSolidBrush(PdfColor(64, 64, 64));
      for (var i = skipFirst ? 1 : 0; i < doc.pages.count; i++) {
        final page = doc.pages[i];
        final label = '${start + i}';
        final size = font.measureString(label);
        page.graphics.drawString(
          label,
          font,
          brush: brush,
          bounds: _place(
            _visibleSize(page),
            ui.Size(size.width + 2, size.height + 2),
            position,
          ),
        );
      }
    });
  }

  /// Stamps a signature image, [widthFraction] of the page wide. Only the
  /// last page is signed when [spec] is empty.
  ///
  /// This is a visual signature, not a cryptographic one.
  static Future<File> addSignature(
    File input,
    Uint8List pngBytes, {
    String position = 'bottom-right',
    double widthFraction = 0.28,
    String spec = '',
  }) {
    _checkPosition(position);
    if (!(widthFraction > 0 && widthFraction <= 1)) {
      throw ArgumentError.value(
        widthFraction,
        'widthFraction',
        'Must be above 0 and at most 1',
      );
    }
    return _edit(input, 'signed', (doc) {
      final bitmap = PdfBitmap(pngBytes);
      final aspect = bitmap.height / bitmap.width;
      final pages = parseRanges(
        spec.trim().isEmpty ? 'last' : spec,
        doc.pages.count,
      );
      for (final index in pages) {
        final page = doc.pages[index];
        final area = _visibleSize(page);
        var width = area.width * widthFraction;
        var height = width * aspect;
        if (height > area.height * 0.9) {
          height = area.height * 0.9;
          width = height / aspect;
        }
        page.graphics.drawImage(
          bitmap,
          _place(area, ui.Size(width, height), position),
        );
      }
    });
  }

  // -------------------------------------------------- Security and metadata

  /// Encrypts [input] with AES-256.
  ///
  /// Restrictions need an owner password that differs from the user password.
  /// If one is required but [ownerPassword] is empty, a random one is used and
  /// not disclosed. Note that restrictions rely on the PDF reader's goodwill.
  static Future<File> encryptPdf(
    File input, {
    required String userPassword,
    String ownerPassword = '',
    bool allowPrint = true,
    bool allowCopy = true,
  }) {
    if (userPassword.isEmpty) {
      throw ArgumentError('userPassword must not be empty');
    }
    final restricted = !allowPrint || !allowCopy;
    if (restricted && ownerPassword == userPassword) {
      throw ArgumentError('ownerPassword must differ from userPassword');
    }
    final owner = ownerPassword.isEmpty && restricted
        ? _randomPassword()
        : ownerPassword;

    return _edit(input, 'encrypted', (doc) {
      final security = doc.security;
      security.algorithm = PdfEncryptionAlgorithm.aesx256Bit;
      security.userPassword = userPassword;
      if (owner.isNotEmpty) security.ownerPassword = owner;
      security.permissions.clear();
      security.permissions.addAll([
        PdfPermissionsFlags.accessibilityCopyContent,
        PdfPermissionsFlags.fillFields,
        if (allowPrint) ...[
          PdfPermissionsFlags.print,
          PdfPermissionsFlags.fullQualityPrint,
        ],
        if (allowCopy) PdfPermissionsFlags.copyContent,
      ]);
    });
  }

  /// Removes password protection using a known [password].
  static Future<File> decryptPdf(
    File input, {
    required String password,
  }) async {
    final output = await _withDocument(
      await input.readAsBytes(),
      (doc) {
        doc.security.userPassword = '';
        doc.security.ownerPassword = '';
        return _save(doc);
      },
      password: password,
    );
    // Never report success for a file that still needs a password.
    await _withDocument(output, (doc) => doc.pages.count);
    return _writeUnique('${_stem(input)}_decrypted', 'pdf', output);
  }

  /// Updates document information. Empty values leave a field unchanged; with
  /// [clearAll], existing fields are cleared before the others are applied.
  static Future<File> updateMetadata(
    File input, {
    String title = '',
    String author = '',
    String subject = '',
    String keywords = '',
    bool clearAll = false,
  }) {
    return _edit(input, 'metadata', (doc) {
      if (clearAll) _clearInformation(doc);
      final info = doc.documentInformation;
      if (title.isNotEmpty) info.title = title;
      if (author.isNotEmpty) info.author = author;
      if (subject.isNotEmpty) info.subject = subject;
      if (keywords.isNotEmpty) info.keywords = keywords;
    });
  }

  // ------------------------------------------------------ Document helpers

  static Future<T> _withDocument<T>(
    List<int> bytes,
    FutureOr<T> Function(PdfDocument doc) action, {
    String? password,
  }) async {
    final doc = PdfDocument(inputBytes: bytes, password: password);
    try {
      return await action(doc);
    } finally {
      doc.dispose();
    }
  }

  static Future<File> _edit(
    File input,
    String suffix,
    void Function(PdfDocument doc) action,
  ) async {
    final bytes = await _withDocument(await input.readAsBytes(), (doc) {
      action(doc);
      return _save(doc);
    });
    return _writeUnique('${_stem(input)}_$suffix', 'pdf', bytes);
  }

  /// Saves as a full rewrite; an incremental update would leave deleted pages
  /// and old metadata recoverable in the file.
  static Future<List<int>> _save(PdfDocument doc) {
    doc.fileStructure.incrementalUpdate = false;
    doc.compressionLevel = PdfCompressionLevel.best;
    return doc.save();
  }

  static void _clearInformation(PdfDocument doc) {
    final epoch = DateTime(1970);
    doc.documentInformation
      ..title = ''
      ..author = ''
      ..subject = ''
      ..keywords = ''
      ..creator = ''
      ..producer = ''
      ..creationDate = epoch
      ..modificationDate = epoch;
  }

  /// Returns a PDF holding only [pages] (unique, zero-based), in that order.
  static Future<List<int>> _selectPages(List<int> bytes, List<int> pages) {
    return _withDocument(bytes, (doc) async {
      var ascending = true;
      for (var i = 1; i < pages.length; i++) {
        if (pages[i] < pages[i - 1]) ascending = false;
      }
      if (ascending) {
        // Removing the rest preserves links and forms on the kept pages.
        final kept = pages.toSet();
        for (var i = doc.pages.count - 1; i >= 0; i--) {
          if (!kept.contains(i)) doc.pages.removeAt(i);
        }
        return _save(doc);
      }

      final target = PdfDocument();
      try {
        for (final index in pages) {
          _copyPage(doc.pages[index], target);
        }
        return await _save(target);
      } finally {
        target.dispose();
      }
    });
  }

  static void _copyPage(PdfPage source, PdfDocument target) {
    final template = source.createTemplate();
    _addPage(target, template.size, rotation: source.rotation)
        .graphics
        .drawPdfTemplate(template, ui.Offset.zero);
  }

  static PdfPage _addPage(
    PdfDocument doc,
    ui.Size size, {
    PdfPageRotateAngle rotation = PdfPageRotateAngle.rotateAngle0,
  }) {
    final section = doc.sections!.add();
    // Orientation comes first: the size is normalised to match it.
    section.pageSettings.orientation = size.width > size.height
        ? PdfPageOrientation.landscape
        : PdfPageOrientation.portrait;
    section.pageSettings.size = size;
    section.pageSettings.margins.all = 0;
    section.pageSettings.rotate = rotation;
    return section.pages.add();
  }

  static Future<void> _addImagePage(
    PdfDocument doc,
    Uint8List source, {
    required bool stripExif,
  }) async {
    final image = await Isolate.run(() => _prepareImage(source, stripExif));
    final landscape = image.width > image.height;
    final scale = math.min(
      (landscape ? _a4Long : _a4Short) / image.width,
      (landscape ? _a4Short : _a4Long) / image.height,
    );
    final size = ui.Size(image.width * scale, image.height * scale);
    _addPage(doc, size).graphics.drawImage(
          PdfBitmap(image.bytes),
          ui.Offset.zero & size,
        );
  }

  /// Re-encodes an image as 8-bit JPEG, or PNG when it has transparency; the
  /// PDF library embeds only these two formats.
  static ({Uint8List bytes, int width, int height}) _prepareImage(
    Uint8List source,
    bool stripExif,
  ) {
    final decoded = EvrakImageService.decodeUpright(source);
    final alpha = EvrakImageService.hasAlpha(decoded);
    final image = decoded.convert(
      format: img.Format.uint8,
      numChannels: alpha ? 4 : 3,
    );
    image.exif = stripExif ? img.ExifData() : decoded.exif;
    if (stripExif) image.textData = null;
    return (
      bytes: alpha ? img.encodePng(image) : img.encodeJpg(image, quality: 92),
      width: image.width,
      height: image.height,
    );
  }

  /// Renders the selected pages one at a time, passing the zero-based index,
  /// the page size in points and the encoded image to [onPage].
  static Future<void> _renderPages(
    File input, {
    required pdfx.PdfPageImageFormat format,
    required int dpi,
    required int quality,
    required Future<void> Function(int index, ui.Size size, Uint8List bytes)
        onPage,
    String spec = '',
  }) async {
    final doc = await pdfx.PdfDocument.openFile(input.path);
    try {
      for (final index in parseRanges(spec, doc.pagesCount)) {
        final page = await doc.getPage(index + 1);
        try {
          final size = ui.Size(page.width, page.height);
          final scale = math.min(
            dpi / 72,
            math.sqrt(_maxRenderPixels / (size.width * size.height)),
          );
          final rendered = await page.render(
            width: math.max(1.0, (size.width * scale).roundToDouble()),
            height: math.max(1.0, (size.height * scale).roundToDouble()),
            format: format,
            backgroundColor: '#FFFFFF',
            quality: quality,
          );
          if (rendered == null) {
            throw StateError('Could not render page ${index + 1}');
          }
          await onPage(index, size, rendered.bytes);
        } finally {
          await page.close();
        }
      }
    } finally {
      await doc.close();
    }
  }

  static Future<({Uint8List png, ui.Size size})> _rasterizeText(
    String text,
    double fontSize,
  ) async {
    final builder = ui.ParagraphBuilder(ui.ParagraphStyle(fontSize: fontSize))
      ..pushStyle(ui.TextStyle(
        color: const ui.Color(0xFF808080),
        fontSize: fontSize,
      ))
      ..addText(text);
    final paragraph = builder.build()
      ..layout(const ui.ParagraphConstraints(width: double.infinity));
    // Lay out again at the natural width so right-to-left text starts there.
    final width = paragraph.maxIntrinsicWidth.ceilToDouble() + 1;
    paragraph.layout(ui.ParagraphConstraints(width: width));
    final size = ui.Size(width, paragraph.height);

    final scale = math.min(3.0, 4096 / math.max(size.width, size.height));
    final recorder = ui.PictureRecorder();
    ui.Canvas(recorder)
      ..scale(scale)
      ..drawParagraph(paragraph, ui.Offset.zero);
    final picture = recorder.endRecording();
    try {
      final image = await picture.toImage(
        math.max(1, (size.width * scale).ceil()),
        math.max(1, (size.height * scale).ceil()),
      );
      try {
        final data = await image.toByteData(format: ui.ImageByteFormat.png);
        if (data == null) throw StateError('Could not render watermark text');
        return (
          png: data.buffer.asUint8List(data.offsetInBytes, data.lengthInBytes),
          size: size,
        );
      } finally {
        image.dispose();
      }
    } finally {
      picture.dispose();
      paragraph.dispose();
    }
  }

  // -------------------------------------------------------- Layout helpers

  static int _quarterTurns(PdfPageRotateAngle angle) => switch (angle) {
        PdfPageRotateAngle.rotateAngle0 => 0,
        PdfPageRotateAngle.rotateAngle90 => 1,
        PdfPageRotateAngle.rotateAngle180 => 2,
        PdfPageRotateAngle.rotateAngle270 => 3,
      };

  static PdfPageRotateAngle _rotationFromTurns(int turns) =>
      switch (turns % 4) {
        1 => PdfPageRotateAngle.rotateAngle90,
        2 => PdfPageRotateAngle.rotateAngle180,
        3 => PdfPageRotateAngle.rotateAngle270,
        _ => PdfPageRotateAngle.rotateAngle0,
      };

  /// Page size as displayed. Graphics of a loaded page already follow its
  /// rotation, so coordinates are relative to this size.
  static ui.Size _visibleSize(PdfPage page) =>
      _quarterTurns(page.rotation).isOdd ? page.size.flipped : page.size;

  static const _positions = {
    'top-left',
    'top-center',
    'top-right',
    'center-left',
    'center',
    'center-right',
    'bottom-left',
    'bottom-center',
    'bottom-right',
  };

  static void _checkPosition(String position) {
    if (!_positions.contains(position)) {
      throw ArgumentError.value(position, 'position', 'Unknown position');
    }
  }

  static ui.Rect _place(ui.Size area, ui.Size item, String position) {
    final centerX = (area.width - item.width) / 2;
    final centerY = (area.height - item.height) / 2;
    // On small pages the margin shrinks so the item stays inside.
    final marginX = math.max(0.0, math.min(_margin, centerX));
    final marginY = math.max(0.0, math.min(_margin, centerY));
    final left = position.endsWith('left')
        ? marginX
        : position.endsWith('right')
            ? area.width - item.width - marginX
            : centerX;
    final top = position.startsWith('top')
        ? marginY
        : position.startsWith('bottom')
            ? area.height - item.height - marginY
            : centerY;
    return ui.Rect.fromLTWH(left, top, item.width, item.height);
  }

  // ---------------------------------------------------------- File helpers

  static List<List<int>> _chunks(int count, int size) => [
        for (var start = 0; start < count; start += size)
          [for (var i = start; i < math.min(start + size, count); i++) i],
      ];

  /// The `%PDF-` marker may be preceded by junk within the first 1024 bytes.
  static bool _looksLikePdf(Uint8List bytes) {
    final head = bytes.sublist(0, math.min(bytes.length, 1024));
    return latin1.decode(head).contains('%PDF-');
  }

  static String _randomPassword() {
    final random = math.Random.secure();
    return base64Url.encode(List.generate(24, (_) => random.nextInt(256)));
  }

  static String _stem(File file) {
    final name = file.uri.pathSegments.last;
    final dot = name.lastIndexOf('.');
    return dot > 0 ? name.substring(0, dot) : name;
  }

  static Future<Directory> _outputDir() async {
    final base = await getApplicationDocumentsDirectory();
    final dir = Directory('${base.path}${Platform.pathSeparator}evrak');
    return dir.create(recursive: true);
  }

  static Future<File> _writeUnique(
    String stem,
    String ext,
    List<int> bytes,
  ) async {
    final dir = await _outputDir();
    for (var n = 0;; n++) {
      final suffix = n == 0 ? '' : '_$n';
      final file =
          File('${dir.path}${Platform.pathSeparator}$stem$suffix.$ext');
      if (await FileSystemEntity.type(file.path) !=
          FileSystemEntityType.notFound) {
        continue;
      }
      try {
        await file.create(exclusive: true);
      } on FileSystemException {
        // Another operation claimed this name first.
        if (await file.exists()) continue;
        rethrow;
      }
      try {
        return await file.writeAsBytes(bytes, flush: true);
      } catch (_) {
        await file.delete();
        rethrow;
      }
    }
  }

  static Future<void> _deleteAll(List<File> files) async {
    for (final file in files) {
      try {
        await file.delete();
      } on FileSystemException {
        // Best effort: the original error matters more.
      }
    }
  }
}

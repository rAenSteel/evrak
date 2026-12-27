// Offline on-device OCR for scanned PDFs using pdfx + Google ML Kit.
import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;

import 'package:google_mlkit_text_recognition/google_mlkit_text_recognition.dart';
import 'package:path_provider/path_provider.dart';
import 'package:pdfx/pdfx.dart';

class EvrakOcrService {
  static const double _renderScale = 200 / 72; // PDF points -> 200 DPI
  static const double _maxSidePx = 3500; // Bounds memory use on very large pages.

  /// Recognizes Latin-script text on every page of [input] and returns a UTF-8
  /// `.txt` file with a `--- page / total ---` marker before each page.
  Future<File> ocrPdf(File input, {void Function(int current, int total)? onProgress}) async {
    if (!await input.exists()) {
      throw FileSystemException('File not found', input.path);
    }

    final cache = await getTemporaryDirectory();
    final workDir = await cache.createTemp('evrak_ocr_');
    final recognizer = TextRecognizer(script: TextRecognitionScript.latin);
    PdfDocument? document;
    try {
      document = await PdfDocument.openFile(input.path);
      final total = document.pagesCount;
      final text = StringBuffer();

      for (var number = 1; number <= total; number++) {
        final image = await _renderPage(document, number, workDir);
        try {
          final result = await recognizer.processImage(InputImage.fromFilePath(image.path));
          if (number > 1) text.writeln();
          text.writeln('--- $number / $total ---');
          text.writeln();
          for (final block in result.blocks) {
            text.writeln(block.text.trim());
            text.writeln();
          }
        } finally {
          await image.delete();
        }
        onProgress?.call(number, total);
      }

      final output = await _outputFile(input);
      return await output.writeAsString(text.toString(), encoding: utf8, flush: true);
    } finally {
      await recognizer.close();
      await document?.close();
      if (await workDir.exists()) {
        await workDir.delete(recursive: true);
      }
    }
  }

  static Future<File> _renderPage(PdfDocument document, int number, Directory dir) async {
    final page = await document.getPage(number);
    try {
      final longest = math.max(page.width, page.height);
      final scale = math.min(_renderScale, _maxSidePx / longest);
      final rendered = await page.render(
        width: page.width * scale,
        height: page.height * scale,
        format: PdfPageImageFormat.png,
        backgroundColor: '#FFFFFF',
      );
      if (rendered == null) {
        throw StateError('Page $number could not be rendered');
      }
      return await File('${dir.path}/page_$number.png').writeAsBytes(rendered.bytes, flush: true);
    } finally {
      await page.close();
    }
  }

  static Future<File> _outputFile(File input) async {
    final documents = await getApplicationDocumentsDirectory();
    final dir = await Directory('${documents.path}/evrak').create(recursive: true);
    final name = input.path.split(Platform.pathSeparator).last;
    final dot = name.lastIndexOf('.');
    final stem = dot > 0 ? name.substring(0, dot) : name;
    var file = File('${dir.path}/${stem}_ocr.txt');
    for (var i = 1; await file.exists(); i++) {
      file = File('${dir.path}/${stem}_ocr_$i.txt');
    }
    return file;
  }
}

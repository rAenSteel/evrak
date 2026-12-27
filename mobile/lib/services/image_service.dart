// Offline image conversion, resizing, and EXIF stripping for Evrak Mobile.
import 'dart:io';
import 'dart:isolate';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:image/image.dart' as img;
import 'package:path_provider/path_provider.dart';

class EvrakImageService {
  const EvrakImageService._();

  /// Largest image (width x height) that will be decoded.
  static const int maxPixels = 90000000;

  /// Converts [input] to [fmt] (`jpg`, `png`, `bmp` or `tiff`).
  ///
  /// A positive [maxSide] limits the longer edge; images are never enlarged.
  /// EXIF orientation is always applied to the pixels. With [stripMeta], EXIF
  /// and text metadata are dropped; an ICC colour profile is kept because
  /// removing it can change the visible colours.
  static Future<File> convertImage(
    File input, {
    required String fmt,
    int quality = 88,
    int maxSide = 0,
    bool stripMeta = true,
  }) async {
    final ext = _normalizeFormat(fmt);
    if (quality < 1 || quality > 100) {
      throw RangeError.range(quality, 1, 100, 'quality');
    }
    if (maxSide < 0) {
      throw ArgumentError.value(maxSide, 'maxSide', 'Must not be negative');
    }

    final source = await input.readAsBytes();
    final output = await Isolate.run(
      () => _convert(source, ext, quality, maxSide, stripMeta),
    );
    return _writeUnique(input, ext, output);
  }

  /// Decodes the first frame of [bytes] with EXIF orientation applied.
  ///
  /// The dimensions are checked from the header, before pixels are allocated.
  static img.Image decodeUpright(Uint8List bytes) {
    final decoder = img.findDecoderForData(bytes);
    final info = decoder?.startDecode(bytes);
    if (info == null) {
      throw const FormatException('Unsupported or damaged image');
    }
    _checkPixels(info.width, info.height);

    final decoded = img.decodeImage(bytes, frame: 0);
    if (decoded == null) {
      throw const FormatException('Unsupported or damaged image');
    }
    _checkPixels(decoded.width, decoded.height);
    return img.bakeOrientation(decoded);
  }

  /// Whether [image] has an alpha channel, including grey + alpha images.
  static bool hasAlpha(img.Image image) =>
      image.numChannels == 4 || image.numChannels == 2;

  static Uint8List _convert(
    Uint8List source,
    String ext,
    int quality,
    int maxSide,
    bool stripMeta,
  ) {
    var image = decodeUpright(source);
    final exif = image.exif;

    final longest = math.max(image.width, image.height);
    if (maxSide > 0 && longest > maxSide) {
      // Palette images can only be resized smoothly as true colour.
      if (image.hasPalette) image = _toTrueColor(image);
      final scale = maxSide / longest;
      image = img.copyResize(
        image,
        width: math.max(1, (image.width * scale).round()),
        height: math.max(1, (image.height * scale).round()),
        interpolation: img.Interpolation.average,
      );
    }

    if (ext == 'jpg' || ext == 'bmp') {
      image = _toTrueColor(image);
    }
    if (ext == 'jpg' && hasAlpha(image)) {
      // JPEG has no alpha: flatten onto white rather than black.
      final canvas = img.Image(width: image.width, height: image.height)
        ..clear(img.ColorRgb8(255, 255, 255));
      image = img.compositeImage(canvas, image);
    }

    if (stripMeta) {
      image.exif = img.ExifData();
      image.textData = null;
    } else {
      image.exif = exif;
    }

    return switch (ext) {
      'jpg' => img.encodeJpg(image, quality: quality),
      'png' => img.encodePng(image),
      'bmp' => img.encodeBmp(image),
      _ => img.encodeTiff(image),
    };
  }

  static img.Image _toTrueColor(img.Image image) => image.convert(
        format: img.Format.uint8,
        numChannels: hasAlpha(image) ? 4 : 3,
      );

  static void _checkPixels(int width, int height) {
    if (width <= 0 || height <= 0) {
      throw const FormatException('Image has invalid dimensions');
    }
    if (width * height > maxPixels) {
      throw FormatException(
        'Image is too large: ${width}x$height exceeds $maxPixels pixels',
      );
    }
  }

  static String _normalizeFormat(String fmt) {
    final value = fmt.trim().toLowerCase().replaceFirst('.', '');
    return switch (value) {
      'jpg' || 'jpeg' => 'jpg',
      'png' => 'png',
      'bmp' => 'bmp',
      'tif' || 'tiff' => 'tiff',
      _ => throw ArgumentError.value(fmt, 'fmt', 'Unsupported image format'),
    };
  }

  static Future<Directory> _outputDir() async {
    final base = await getApplicationDocumentsDirectory();
    final dir = Directory('${base.path}${Platform.pathSeparator}evrak');
    return dir.create(recursive: true);
  }

  static Future<File> _writeUnique(
    File input,
    String ext,
    List<int> bytes,
  ) async {
    final dir = await _outputDir();
    final name = input.uri.pathSegments.last;
    final dot = name.lastIndexOf('.');
    final stem = dot > 0 ? name.substring(0, dot) : name;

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
}

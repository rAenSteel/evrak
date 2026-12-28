// Offline FFmpeg audio/video conversion and trimming for Evrak Mobile.
import 'dart:io';

import 'package:ffmpeg_kit_flutter_new/ffmpeg_kit.dart';
import 'package:ffmpeg_kit_flutter_new/return_code.dart';
import 'package:path_provider/path_provider.dart';

class EvrakMediaException implements Exception {
  final String message;
  const EvrakMediaException(this.message);

  @override
  String toString() => message;
}

class _MediaPreset {
  final String extension;
  final List<String> args;
  const _MediaPreset(this.extension, this.args);
}

class EvrakMediaService {
  static const List<String> audioPresets = ['mp3', 'm4a', 'opus', 'ogg', 'flac', 'wav'];
  static const List<String> videoPresets = ['mp4_h264', 'mp4_h265', 'webm_vp9', 'gif', 'remux_mp4', 'remux_mkv'];

  static bool hasPreset(String preset) => _presets.containsKey(preset);

  static const Map<String, _MediaPreset> _presets = {
    // Audio presets (-vn strips video/album-art tracks so video -> MP3 and M4A -> MP3 always succeed)
    'mp3': _MediaPreset('mp3', ['-vn', '-map', '0:a:0', '-c:a', 'libmp3lame', '-q:a', '2']),
    'm4a': _MediaPreset('m4a', ['-vn', '-map', '0:a:0', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart']),
    'opus': _MediaPreset('opus', ['-vn', '-map', '0:a:0', '-c:a', 'libopus', '-b:a', '128k']),
    'ogg': _MediaPreset('ogg', ['-vn', '-map', '0:a:0', '-c:a', 'libvorbis', '-q:a', '5']),
    'flac': _MediaPreset('flac', ['-vn', '-map', '0:a:0', '-c:a', 'flac']),
    'wav': _MediaPreset('wav', ['-vn', '-map', '0:a:0', '-c:a', 'pcm_s16le']),
    // Video presets
    'mp4_h264': _MediaPreset('mp4', [
      '-map', '0:v:0', '-map', '0:a:0?',
      // yuv420p H.264 requires even dimensions.
      '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2,format=yuv420p',
      '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23',
      '-c:a', 'aac', '-b:a', '160k',
      '-movflags', '+faststart',
    ]),
    'mp4_h265': _MediaPreset('mp4', [
      '-map', '0:v:0', '-map', '0:a:0?',
      '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2,format=yuv420p',
      '-c:v', 'libx265', '-preset', 'fast', '-crf', '28',
      '-tag:v', 'hvc1',
      '-c:a', 'aac', '-b:a', '160k',
      '-movflags', '+faststart',
    ]),
    'webm_vp9': _MediaPreset('webm', [
      '-map', '0:v:0', '-map', '0:a:0?',
      '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2,format=yuv420p',
      '-c:v', 'libvpx-vp9', '-crf', '32', '-b:v', '0', '-cpu-used', '4',
      '-c:a', 'libopus', '-b:a', '128k',
    ]),
    'gif': _MediaPreset('gif', [
      '-filter_complex',
      "[0:v:0]fps=12,scale='min(480,iw)':-1:flags=lanczos,split[a][b];"
          '[a]palettegen[p];[b][p]paletteuse[out]',
      '-map', '[out]', '-loop', '0',
    ]),
    'remux_mp4': _MediaPreset('mp4', [
      '-map', '0:v?', '-map', '0:a?', '-c', 'copy', '-movflags', '+faststart',
    ]),
    'remux_mkv': _MediaPreset('mkv', ['-map', '0:v?', '-map', '0:a?', '-c', 'copy']),
  };

  static final RegExp _timestamp = RegExp(r'^(?:(?:\d+:)?[0-5]?\d:[0-5]?\d|\d+)(?:\.\d+)?$');

  /// Converts [input] with [preset]. [start] and [end] are optional positions in
  /// the source, written as seconds, `MM:SS` or `HH:MM:SS` (with optional decimals).
  ///
  /// Remux presets copy streams, so their cuts snap to nearby keyframes.
  Future<File> convertMedia(
    File input, {
    required String preset,
    String start = '',
    String end = '',
  }) async {
    final config = _presets[preset];
    if (config == null) {
      throw ArgumentError.value(preset, 'preset', 'Unknown media preset');
    }
    if (!await input.exists()) {
      throw FileSystemException('File not found', input.path);
    }

    final from = start.trim();
    final to = end.trim();
    final fromSeconds = from.isEmpty ? 0.0 : _parseSeconds(from, 'start');
    if (to.isNotEmpty && _parseSeconds(to, 'end') <= fromSeconds) {
      throw ArgumentError.value(end, 'end', 'Must be later than start');
    }

    final output = await _outputFile(input, config.extension);
    var succeeded = false;
    try {
      final session = await FFmpegKit.executeWithArguments([
        '-hide_banner', '-nostdin', '-y',
        if (from.isNotEmpty) ...['-ss', from],
        if (to.isNotEmpty) ...['-to', to],
        '-protocol_whitelist', 'file,pipe',
        '-i', input.absolute.path,
        ...config.args,
        output.path,
      ]);
      final code = await session.getReturnCode();
      if (!ReturnCode.isSuccess(code)) {
        final log = (await session.getOutput() ?? '').trim();
        final tail = log.length > 800 ? log.substring(log.length - 800) : log;
        throw EvrakMediaException('FFmpeg failed (code ${code?.getValue()}): $tail');
      }
      if (!await output.exists() || await output.length() == 0) {
        throw const EvrakMediaException('FFmpeg produced no output.');
      }
      succeeded = true;
      return output;
    } finally {
      if (!succeeded && await output.exists()) {
        await output.delete();
      }
    }
  }

  static double _parseSeconds(String value, String name) {
    if (!_timestamp.hasMatch(value)) {
      throw ArgumentError.value(value, name, 'Expected seconds, MM:SS or HH:MM:SS');
    }
    return value.split(':').fold<double>(0, (total, part) => total * 60 + double.parse(part));
  }

  static Future<File> _outputFile(File input, String extension) async {
    final documents = await getApplicationDocumentsDirectory();
    final dir = await Directory('${documents.path}/evrak').create(recursive: true);
    final name = input.path.split(Platform.pathSeparator).last;
    final dot = name.lastIndexOf('.');
    final stem = dot > 0 ? name.substring(0, dot) : name;
    var file = File('${dir.path}/$stem.$extension');
    for (var i = 1; await file.exists(); i++) {
      file = File('${dir.path}/${stem}_$i.$extension');
    }
    return file;
  }
}

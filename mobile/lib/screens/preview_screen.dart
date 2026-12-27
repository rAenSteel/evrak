// Interactive pinch-to-zoom PDF & image preview screen for Evrak Mobile.
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:pdfx/pdfx.dart';
import 'package:share_plus/share_plus.dart';

import '../l10n/locale_loader.dart';
import '../theme/evrak_theme.dart';

const _imageExtensions = {'jpg', 'jpeg', 'png', 'webp', 'bmp', 'gif', 'heic', 'avif'};
const _textExtensions = {'txt', 'md', 'csv', 'json', 'html'};

String _fileName(File file) => file.path.split(Platform.pathSeparator).last;

String _fileExtension(File file) {
  final name = _fileName(file);
  final dot = name.lastIndexOf('.');
  return dot < 0 ? '' : name.substring(dot + 1).toLowerCase();
}

class PreviewScreen extends StatelessWidget {
  final File file;
  final EvrakI18n i18n;
  const PreviewScreen({super.key, required this.file, required this.i18n});

  Future<void> _share(BuildContext context) async {
    final messenger = ScaffoldMessenger.of(context);
    // iPad anchors the share sheet to this rectangle.
    final box = context.findRenderObject() as RenderBox?;
    final origin = box == null ? null : box.localToGlobal(Offset.zero) & box.size;
    try {
      await Share.shareXFiles([XFile(file.path)], sharePositionOrigin: origin);
    } catch (e) {
      messenger.showSnackBar(
        SnackBar(content: Text(i18n.t('toolpage.unexpected_error', {'error': e}))),
      );
    }
  }

  Widget _body() {
    final key = ValueKey(file.path);
    if (!file.existsSync()) {
      return _InfoCard(key: key, file: file, i18n: i18n, message: i18n.t('preview.not_found'));
    }
    final extension = _fileExtension(file);
    if (extension == 'pdf') return _PdfPreview(key: key, file: file, i18n: i18n);
    if (_imageExtensions.contains(extension)) return _ImagePreview(key: key, file: file, i18n: i18n);
    if (_textExtensions.contains(extension)) return _TextPreview(key: key, file: file, i18n: i18n);
    return _InfoCard(key: key, file: file, i18n: i18n);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: Text(_fileName(file), maxLines: 1, overflow: TextOverflow.ellipsis),
        backgroundColor: Colors.transparent,
        actions: [
          Builder(
            builder: (buttonContext) => IconButton(
              icon: const Icon(Icons.share_rounded),
              tooltip: MaterialLocalizations.of(context).shareButtonLabel,
              onPressed: () => _share(buttonContext),
            ),
          ),
        ],
      ),
      body: SafeArea(child: _body()),
    );
  }
}

class _PdfPreview extends StatefulWidget {
  final File file;
  final EvrakI18n i18n;
  const _PdfPreview({super.key, required this.file, required this.i18n});

  @override
  State<_PdfPreview> createState() => _PdfPreviewState();
}

class _PdfPreviewState extends State<_PdfPreview> {
  late final PdfControllerPinch _controller;
  int _page = 1;
  int _total = 0;

  @override
  void initState() {
    super.initState();
    _controller = PdfControllerPinch(document: PdfDocument.openFile(widget.file.path));
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  // The viewer can report changes during layout, when setState is not allowed.
  void _updateAfterFrame(VoidCallback change) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) setState(change);
    });
    WidgetsBinding.instance.ensureVisualUpdate();
  }

  @override
  Widget build(BuildContext context) {
    return Stack(
      children: [
        Positioned.fill(
          child: PdfViewPinch(
            controller: _controller,
            onDocumentLoaded: (document) => _updateAfterFrame(() => _total = document.pagesCount),
            onPageChanged: (page) => _updateAfterFrame(() => _page = page),
            builders: PdfViewPinchBuilders<DefaultBuilderOptions>(
              options: const DefaultBuilderOptions(),
              documentLoaderBuilder: (_) => const Center(child: CircularProgressIndicator()),
              pageLoaderBuilder: (_) => const Center(child: CircularProgressIndicator()),
              errorBuilder: (_, __) => _InfoCard(file: widget.file, i18n: widget.i18n),
            ),
          ),
        ),
        if (_total > 0)
          Positioned(
            left: 0,
            right: 0,
            bottom: 16,
            child: IgnorePointer(
              child: Center(
                child: FrostedSurface(
                  padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
                  child: Text(
                    widget.i18n.t('opt.pagenum.page_n_total', {'n': _page, 'total': _total}),
                    style: const TextStyle(fontWeight: FontWeight.w600),
                  ),
                ),
              ),
            ),
          ),
      ],
    );
  }
}

class _ImagePreview extends StatelessWidget {
  final File file;
  final EvrakI18n i18n;
  const _ImagePreview({super.key, required this.file, required this.i18n});

  @override
  Widget build(BuildContext context) {
    return InteractiveViewer(
      minScale: 1,
      maxScale: 8,
      child: SizedBox.expand(
        child: Image.file(
          file,
          fit: BoxFit.contain,
          // HEIC and AVIF decoding depends on the OS version.
          errorBuilder: (_, __, ___) => _InfoCard(file: file, i18n: i18n),
        ),
      ),
    );
  }
}

class _TextContent {
  final List<String> lines;
  final bool truncated;
  const _TextContent(this.lines, this.truncated);
}

class _TextPreview extends StatefulWidget {
  final File file;
  final EvrakI18n i18n;
  const _TextPreview({super.key, required this.file, required this.i18n});

  @override
  State<_TextPreview> createState() => _TextPreviewState();
}

class _TextPreviewState extends State<_TextPreview> {
  static const int _maxKb = 200;
  static const int _maxBytes = _maxKb * 1024;

  late final Future<_TextContent> _content = _load();

  Future<_TextContent> _load() async {
    final truncated = await widget.file.length() > _maxBytes;
    final bytes = <int>[];
    await for (final chunk in widget.file.openRead(0, _maxBytes)) {
      bytes.addAll(chunk);
    }
    var text = utf8.decode(bytes, allowMalformed: true);
    if (truncated) {
      // The byte limit may split the last character.
      text = text.replaceFirst(RegExp('\uFFFD+\$'), '');
    }
    return _TextContent(const LineSplitter().convert(text), truncated);
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<_TextContent>(
      future: _content,
      builder: (context, snapshot) {
        if (snapshot.hasError) return _InfoCard(file: widget.file, i18n: widget.i18n);
        final content = snapshot.data;
        if (content == null) return const Center(child: CircularProgressIndicator());
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (content.truncated)
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
                child: Text(
                  widget.i18n.t('preview.text_truncated', {'n': _maxKb}),
                  style: Theme.of(context).textTheme.bodySmall,
                ),
              ),
            Expanded(
              child: SelectionArea(
                child: Scrollbar(
                  child: ListView.builder(
                    primary: true,
                    padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
                    itemCount: content.lines.length,
                    itemBuilder: (_, index) => Text(
                      content.lines[index],
                      style: const TextStyle(fontFamily: 'monospace', fontSize: 13, height: 1.45),
                    ),
                  ),
                ),
              ),
            ),
          ],
        );
      },
    );
  }
}

class _InfoCard extends StatelessWidget {
  final File file;
  final EvrakI18n i18n;
  final String? message;
  const _InfoCard({super.key, required this.file, required this.i18n, this.message});

  static String _formatSize(int bytes) {
    if (bytes < 1024) return '$bytes B';
    const units = ['KB', 'MB', 'GB'];
    var size = bytes / 1024;
    var unit = 0;
    while (size >= 1024 && unit < units.length - 1) {
      size /= 1024;
      unit++;
    }
    return '${size.toStringAsFixed(1)} ${units[unit]}';
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final extension = _fileExtension(file);
    final type = extension.isEmpty ? i18n.t('preview.file') : extension.toUpperCase();
    final stat = file.statSync();
    final exists = stat.type != FileSystemEntityType.notFound;
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: FrostedSurface(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.insert_drive_file_rounded, size: 56, color: EvrakTheme.accent),
              const SizedBox(height: 16),
              Text(_fileName(file), textAlign: TextAlign.center, style: theme.textTheme.titleMedium),
              const SizedBox(height: 6),
              Text(exists ? '$type · ${_formatSize(stat.size)}' : type, style: theme.textTheme.bodyMedium),
              const SizedBox(height: 12),
              Text(
                message ?? i18n.t('preview.unsupported'),
                textAlign: TextAlign.center,
                style: theme.textTheme.bodySmall,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

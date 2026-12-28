// Apple-frosted mobile tool screen with file picker, options, signature pad, and results.
import 'dart:io';
import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:cunning_document_scanner/cunning_document_scanner.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:share_plus/share_plus.dart';

import '../l10n/locale_loader.dart';
import '../services/image_service.dart';
import '../services/media_service.dart';
import '../services/ocr_service.dart';
import '../services/pdf_service.dart';
import '../theme/evrak_theme.dart';
import 'preview_screen.dart';

const _imageExts = {'jpg', 'jpeg', 'png', 'webp', 'bmp', 'gif', 'tif', 'tiff', 'heic', 'heif'};
const _audioOnlyExts = {
  'mp3', 'wav', 'flac', 'aac', 'm4a', 'm4b', 'm4r', 'ogg', 'oga', 'opus', 'wma', 'aiff', 'aif', 'amr', 'ac3', //
  'mka', 'weba', 'caf', 'mpga',
};
const _videoExts = {
  'mp4', 'mkv', 'mov', 'avi', 'webm', 'm4v', 'wmv', 'flv', 'mpg', 'mpeg', 'ts', 'mts', 'm2ts', '3gp', 'ogv', 'gif',
};
const _mediaExts = {..._videoExts, ..._audioOnlyExts};

const _audioPresetLabels = <String, String>{
  'mp3': 'MP3 · Audio',
  'm4a': 'M4A · AAC',
  'opus': 'Opus · Audio',
  'ogg': 'OGG · Vorbis',
  'flac': 'FLAC · Lossless',
  'wav': 'WAV · Uncompressed',
};

const _videoPresetLabels = <String, String>{
  'mp4_h264': 'MP4 · H.264',
  'mp4_h265': 'MP4 · H.265 / HEVC',
  'webm_vp9': 'WebM · VP9',
  'gif': 'GIF · Animated',
  'remux_mp4': 'MP4 · Remux (no re-encode)',
  'remux_mkv': 'MKV · Remux (no re-encode)',
};

/// Mobile-only strings that the shared locale files do not contain:
/// [scan button, password mismatch, required field, signature hint].
const _mobileStrings = <String, List<String>>{
  'tr': ['Belge tara', 'Parolalar eşleşmiyor.', 'Bu alan gerekli: {name}', 'Parmağınla buraya imzala'],
  'en': ['Scan document', 'Passwords do not match.', 'This field is required: {name}', 'Sign here with your finger'],
  'zh': ['扫描文档', '两次输入的密码不一致。', '此项为必填：{name}', '用手指在此签名'],
  'es': ['Escanear documento', 'Las contraseñas no coinciden.', 'Campo obligatorio: {name}', 'Firma aquí con el dedo'],
  'hi': ['दस्तावेज़ स्कैन करें', 'पासवर्ड मेल नहीं खाते।', 'यह फ़ील्ड आवश्यक है: {name}', 'यहाँ उंगली से हस्ताक्षर करें'],
  'ar': ['مسح مستند ضوئيًا', 'كلمتا المرور غير متطابقتين.', 'هذا الحقل مطلوب: {name}', 'وقّع هنا بإصبعك'],
  'pt': ['Digitalizar documento', 'As senhas não coincidem.', 'Campo obrigatório: {name}', 'Assine aqui com o dedo'],
  'fr': ['Numériser un document', 'Les mots de passe ne correspondent pas.', 'Champ obligatoire : {name}', 'Signez ici avec le doigt'],
  'de': ['Dokument scannen', 'Die Passwörter stimmen nicht überein.', 'Pflichtfeld: {name}', 'Hier mit dem Finger unterschreiben'],
  'ru': ['Сканировать документ', 'Пароли не совпадают.', 'Обязательное поле: {name}', 'Распишитесь здесь пальцем'],
  'ja': ['書類をスキャン', 'パスワードが一致しません。', '必須項目です：{name}', 'ここに指で署名してください'],
  'ko': ['문서 스캔', '비밀번호가 일치하지 않습니다.', '필수 항목입니다: {name}', '여기에 손가락으로 서명하세요'],
  'it': ['Scansiona documento', 'Le password non coincidono.', 'Campo obbligatorio: {name}', 'Firma qui con il dito'],
  'id': ['Pindai dokumen', 'Kata sandi tidak cocok.', 'Wajib diisi: {name}', 'Tanda tangani di sini dengan jari'],
  'vi': ['Quét tài liệu', 'Mật khẩu không khớp.', 'Trường bắt buộc: {name}', 'Ký tại đây bằng ngón tay'],
};

String _baseName(File file) => file.path.split(Platform.pathSeparator).last;

String _extension(String name) {
  final dot = name.lastIndexOf('.');
  return dot < 0 ? '' : name.substring(dot + 1).toLowerCase();
}

String _sizeLabel(File file) {
  try {
    final bytes = file.lengthSync();
    if (bytes < 1024) return '$bytes B';
    if (bytes < 1024 * 1024) return '${(bytes / 1024).toStringAsFixed(0)} KB';
    return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
  } on FileSystemException {
    return '—';
  }
}

IconData _fileIcon(File file) {
  final ext = _extension(_baseName(file));
  if (ext == 'pdf') return Icons.picture_as_pdf_rounded;
  if (_imageExts.contains(ext)) return Icons.image_rounded;
  if (_audioOnlyExts.contains(ext)) return Icons.audiotrack_rounded;
  if (_videoExts.contains(ext)) return Icons.movie_rounded;
  return Icons.description_rounded;
}

String _plain(String html) => html.replaceAll(RegExp(r'<[^>]*>'), '');

void _snack(BuildContext context, String message) {
  ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(SnackBar(content: Text(message)));
}

void openFilePreview(BuildContext context, File file, EvrakI18n i18n) {
  if (!file.existsSync()) {
    _snack(context, i18n.t('history.missing_file'));
    return;
  }
  Navigator.push(
    context,
    MaterialPageRoute<void>(builder: (_) => PreviewScreen(file: file, i18n: i18n)),
  );
}

Future<void> shareFiles(BuildContext context, List<File> files, EvrakI18n i18n) async {
  final existing = files.where((f) => f.existsSync()).toList();
  if (existing.isEmpty) {
    _snack(context, i18n.t('history.missing_file'));
    return;
  }
  // iPad anchors the share popover to this rectangle.
  final box = context.findRenderObject() as RenderBox?;
  final origin = box != null && box.hasSize ? box.localToGlobal(Offset.zero) & box.size : null;
  try {
    await Share.shareXFiles(
      existing.map((f) => XFile(f.path)).toList(),
      sharePositionOrigin: origin,
    );
  } catch (e) {
    if (context.mounted) _snack(context, i18n.t('toolpage.unexpected_error', {'error': e}));
  }
}

/// Output row: tap to preview, trailing button to share. Also used by Recent Outputs.
class OutputFileTile extends StatelessWidget {
  final File file;
  final EvrakI18n i18n;
  const OutputFileTile({super.key, required this.file, required this.i18n});

  @override
  Widget build(BuildContext context) {
    return ListTile(
      contentPadding: EdgeInsets.zero,
      leading: Icon(_fileIcon(file), color: EvrakTheme.accent),
      title: Text(_baseName(file), maxLines: 2, overflow: TextOverflow.ellipsis),
      subtitle: Text(_sizeLabel(file)),
      onTap: () => openFilePreview(context, file, i18n),
      trailing: IconButton(
        icon: const Icon(Icons.ios_share_rounded),
        tooltip: MaterialLocalizations.of(context).shareButtonLabel,
        onPressed: () => shareFiles(context, [file], i18n),
      ),
    );
  }
}

class ToolScreen extends StatefulWidget {
  final String toolId;
  final IconData icon;
  final Color color;
  final EvrakI18n i18n;
  final void Function(List<File> files) onOutputsCreated;

  const ToolScreen({
    super.key,
    required this.toolId,
    required this.icon,
    required this.color,
    required this.i18n,
    required this.onOutputsCreated,
  });

  @override
  State<ToolScreen> createState() => _ToolScreenState();
}

class _ToolScreenState extends State<ToolScreen> {
  final List<File> _files = [];
  List<File> _outputs = [];
  final List<String> _errors = [];
  String? _status;
  bool _running = false;
  double? _progress;

  // Text options
  final _spec = TextEditingController();
  final _every = TextEditingController(text: '2');
  final _start = TextEditingController(text: '1');
  final _text = TextEditingController();
  final _title = TextEditingController();
  final _author = TextEditingController();
  final _subject = TextEditingController();
  final _keywords = TextEditingController();
  final _password = TextEditingController();
  final _confirm = TextEditingController();
  final _owner = TextEditingController();
  final _mediaStart = TextEditingController();
  final _mediaEnd = TextEditingController();

  // Choice options
  String _splitMode = 'each';
  int _rotation = 90;
  String _level = 'balanced';
  late String _format;
  int _dpi = 150;
  double _quality = 88;
  int _maxSide = 0;
  late bool _stripMeta;
  double _opacity = 0.25;
  double _angle = 45;
  double _fontSize = 60;
  late String _position;
  bool _skipFirst = false;
  double _widthFraction = 0.25;
  bool _clearMetadata = false;
  bool _allowPrint = true;
  bool _allowCopy = true;
  bool _obscure = true;
  String _preset = 'mp4_h264';

  // Signature
  final _signature = SignatureController();
  Uint8List? _signatureImage;

  EvrakI18n get _i18n => widget.i18n;
  String get _id => widget.toolId;
  bool get _combinesFiles => _id == 'merge' || _id == 'img2pdf';
  int get _minFiles => _id == 'merge' ? 2 : 1;

  Set<String> get _accepted => switch (_id) {
        'img2pdf' || 'imgconv' => _imageExts,
        'media' => _mediaExts,
        _ => const {'pdf'},
      };

  String _t(String key, [Map<String, Object?> params = const {}]) => _i18n.t(key, params);

  String _m(int index) => (_mobileStrings[_i18n.currentCode] ?? _mobileStrings['en']!)[index];

  @override
  void initState() {
    super.initState();
    _format = _id == 'pdf2img' ? 'png' : 'jpg';
    _position = _id == 'sign' ? 'bottom-right' : 'bottom-center';
    _stripMeta = _id == 'img2pdf';
    _text.text = _t('opt.watermark.default');
  }

  @override
  void dispose() {
    for (final c in [
      _spec, _every, _start, _text, _title, _author, _subject, //
      _keywords, _password, _confirm, _owner, _mediaStart, _mediaEnd,
    ]) {
      c.dispose();
    }
    _signature.dispose();
    super.dispose();
  }

  // ---------------------------------------------------------------- Files

  bool get _allFilesAudioOnly =>
      _files.isNotEmpty && _files.every((f) => _audioOnlyExts.contains(_extension(_baseName(f))));

  Map<String, String> get _availableMediaPresets => _allFilesAudioOnly
      ? _audioPresetLabels
      : {
          ..._audioPresetLabels,
          ..._videoPresetLabels,
        };

  void _syncMediaPreset() {
    if (_id != 'media') return;
    final available = _availableMediaPresets;
    if (!available.containsKey(_preset)) {
      _preset = 'mp3';
    }
  }

  Future<void> _pickFiles() async {
    try {
      final type = switch (_id) {
        'img2pdf' || 'imgconv' => FileType.image,
        // Many containers have no registered iOS/Android type; filter after picking instead.
        'media' => FileType.any,
        _ => FileType.custom,
      };
      final result = await FilePicker.platform.pickFiles(
        allowMultiple: true,
        type: type,
        allowedExtensions: type == FileType.custom ? _accepted.toList() : null,
      );
      if (result == null || !mounted) return;
      final rejected = <String>[];
      setState(() {
        for (final picked in result.files) {
          final path = picked.path;
          final ext = _extension(picked.name).isNotEmpty
              ? _extension(picked.name)
              : (path != null ? _extension(path) : '');
          if (path == null || !_accepted.contains(ext)) {
            rejected.add(picked.name);
          } else if (!_files.any((f) => f.path == path)) {
            _files.add(File(path));
          }
        }
        _syncMediaPreset();
      });
      if (rejected.isNotEmpty) {
        _snack(context, _t('files.rejected', {'name': rejected.join(', ')}));
      }
    } catch (e) {
      _showError(e);
    }
  }

  Future<void> _scanDocument() async {
    try {
      final paths = await CunningDocumentScanner.getPictures();
      if (paths == null || !mounted) return;
      setState(() => _files.addAll(paths.map(File.new)));
    } catch (e) {
      _showError(e);
    }
  }

  Future<void> _pickSignatureImage() async {
    try {
      final result = await FilePicker.platform.pickFiles(type: FileType.image);
      final path = result?.files.single.path;
      if (path == null) return;
      final bytes = await File(path).readAsBytes();
      if (mounted) setState(() => _signatureImage = bytes);
    } catch (e) {
      _showError(e);
    }
  }

  void _move(int from, int to) => setState(() => _files.insert(to, _files.removeAt(from)));

  // ---------------------------------------------------------------- Run

  String _message(Object error) => error.toString().replaceFirst(RegExp(r'^Exception:\s*'), '');

  void _showError(Object error) {
    if (!mounted) return;
    setState(() {
      _status = null;
      _errors
        ..clear()
        ..add(_message(error));
    });
  }

  String? _validate() {
    String required(String key) => _m(2).replaceAll('{name}', _t(key));
    final noSpec = _spec.text.trim().isEmpty;
    switch (_id) {
      case 'split':
        if (_splitMode == 'ranges' && noSpec) return required('opt.split.ranges_label');
        if (_splitMode == 'every' && (int.tryParse(_every.text.trim()) ?? 0) < 1) {
          return required('opt.split.every_label');
        }
      case 'extract':
        if (noSpec) return required('opt.pages');
      case 'delete':
        if (noSpec) return required('opt.delete.pages');
      case 'watermark':
        if (_text.text.trim().isEmpty) return required('opt.watermark.text');
      case 'pagenum':
        if ((int.tryParse(_start.text.trim()) ?? -1) < 0) return required('opt.pagenum.start');
      case 'sign':
        if (_signatureImage == null && _signature.isEmpty) return required('opt.sign.stamp');
      case 'encrypt':
        if (_password.text != _confirm.text) return _m(1);
        if (_password.text.isEmpty && _owner.text.isEmpty) return required('opt.encrypt.user_pw');
    }
    return null;
  }

  List<File> _asFiles(Object? result) => switch (result) {
        File file => [file],
        Iterable<Object?> items => items.whereType<File>().toList(),
        _ => <File>[],
      };

  /// Optional positional arguments accept either a fraction or a (done, total) callback.
  void _onOcrProgress(int fileIndex, [Object? a, Object? b]) {
    if (!mounted || a is! num) return;
    final double fraction;
    if (b is num) {
      if (b <= 0) return;
      fraction = a / b;
    } else {
      fraction = a.toDouble();
    }
    setState(() => _progress = (fileIndex + fraction.clamp(0.0, 1.0)) / _files.length);
  }

  Future<Object?> _runCombined() async => _id == 'merge'
      ? await EvrakPdfService.mergePdfs(List.of(_files))
      : await EvrakPdfService.imagesToPdf(List.of(_files), stripExif: _stripMeta);

  Future<Object?> _runSingle(File file, int index, Uint8List? signature) async {
    final spec = _spec.text.trim();
    switch (_id) {
      case 'split':
        return await EvrakPdfService.splitPdf(
          file,
          mode: _splitMode,
          every: int.tryParse(_every.text.trim()) ?? 2,
          spec: spec,
        );
      case 'extract':
        return await EvrakPdfService.extractPages(file, spec);
      case 'delete':
        return await EvrakPdfService.deletePages(file, spec);
      case 'rotate':
        return await EvrakPdfService.rotatePdf(file, _rotation, spec: spec);
      case 'compress':
        return await EvrakPdfService.compressPdf(file, level: _level);
      case 'ocr':
        return await EvrakOcrService().ocrPdf(
          file,
          onProgress: (current, total) => _onOcrProgress(index, current, total),
        );
      case 'pdf2img':
        return await EvrakPdfService.pdfToImages(file, fmt: _format, dpi: _dpi, spec: spec);
      case 'pdf2txt':
        return await EvrakPdfService.pdfToText(file);
      case 'watermark':
        return await EvrakPdfService.addWatermark(
          file,
          text: _text.text.trim(),
          opacity: _opacity,
          angle: _angle,
          fontSize: _fontSize,
          spec: spec,
        );
      case 'pagenum':
        return await EvrakPdfService.addPageNumbers(
          file,
          position: _position,
          start: int.tryParse(_start.text.trim()) ?? 1,
          skipFirst: _skipFirst,
        );
      case 'sign':
        return await EvrakPdfService.addSignature(
          file,
          signature!,
          position: _position,
          widthFraction: _widthFraction,
          spec: spec,
        );
      case 'metadata':
        return await EvrakPdfService.updateMetadata(
          file,
          title: _title.text.trim(),
          author: _author.text.trim(),
          subject: _subject.text.trim(),
          keywords: _keywords.text.trim(),
          clearAll: _clearMetadata,
        );
      case 'encrypt':
        return await EvrakPdfService.encryptPdf(
          file,
          userPassword: _password.text,
          ownerPassword: _owner.text,
          allowPrint: _allowPrint,
          allowCopy: _allowCopy,
        );
      case 'decrypt':
        return await EvrakPdfService.decryptPdf(file, password: _password.text);
      case 'imgconv':
        return await EvrakImageService.convertImage(
          file,
          fmt: _format,
          quality: _quality.round(),
          maxSide: _maxSide,
          stripMeta: _stripMeta,
        );
      case 'media':
        return await EvrakMediaService().convertMedia(
          file,
          preset: _preset,
          start: _mediaStart.text.trim(),
          end: _mediaEnd.text.trim(),
        );
      default:
        throw UnsupportedError(_t('status.unknown_tool', {'name': _id}));
    }
  }

  Future<void> _run() async {
    FocusScope.of(context).unfocus();
    final problem = _validate();
    if (problem != null) {
      _showError(problem);
      return;
    }
    setState(() {
      _running = true;
      _progress = null;
      _status = null;
      _errors.clear();
      _outputs = [];
    });

    final created = <File>[];
    final errors = <String>[];
    try {
      if (_combinesFiles) {
        created.addAll(_asFiles(await _runCombined()));
      } else {
        final signature = _id == 'sign' ? (_signatureImage ?? await _signature.toPng()) : null;
        final files = List.of(_files);
        for (var i = 0; i < files.length; i++) {
          if (mounted && files.length > 1) setState(() => _progress = i / files.length);
          try {
            created.addAll(_asFiles(await _runSingle(files[i], i, signature)));
          } catch (e) {
            errors.add('${_baseName(files[i])}: ${_message(e)}');
          }
        }
      }
    } catch (e) {
      errors.add(_message(e));
    }

    // Report even if the user left this screen, so the files still reach Recent Outputs.
    if (created.isNotEmpty) widget.onOutputsCreated(created);
    if (!mounted) return;
    setState(() {
      _running = false;
      _progress = null;
      _outputs = created;
      _errors.addAll(errors);
      if (errors.isEmpty) {
        _status = _plain(created.isEmpty
            ? _t('toolpage.done_no_files')
            : _t('toolpage.done_files', {'n': created.length}));
      } else {
        _status = created.isEmpty
            ? _t('toolpage.failed_status')
            : _t('toolpage.partial', {'n': errors.length});
      }
    });
  }

  // ---------------------------------------------------------------- Option widgets

  InputDecoration _decoration(String label, {String? hint, String? help, Widget? suffix}) => InputDecoration(
        labelText: label,
        hintText: hint,
        helperText: help,
        helperMaxLines: 3,
        suffixIcon: suffix,
        filled: true,
        fillColor: Theme.of(context).colorScheme.surface.withValues(alpha: 0.5),
        border: OutlineInputBorder(borderRadius: BorderRadius.circular(12)),
      );

  Widget _field(
    TextEditingController controller,
    String label, {
    String? hint,
    String? help,
    bool number = false,
  }) =>
      TextField(
        controller: controller,
        keyboardType: number ? TextInputType.number : TextInputType.text,
        decoration: _decoration(label, hint: hint, help: help),
      );

  Widget _passwordField(TextEditingController controller, String label, {String? help}) => TextField(
        controller: controller,
        obscureText: _obscure,
        autocorrect: false,
        enableSuggestions: false,
        decoration: _decoration(
          label,
          help: help,
          suffix: IconButton(
            icon: Icon(_obscure ? Icons.visibility_rounded : Icons.visibility_off_rounded),
            tooltip: _t('opt.password_toggle'),
            onPressed: () => setState(() => _obscure = !_obscure),
          ),
        ),
      );

  Widget _choice<T>(String label, T value, Map<T, String> items, ValueChanged<T> onChanged) => InputDecorator(
        decoration: _decoration(label),
        child: DropdownButtonHideUnderline(
          child: DropdownButton<T>(
            value: value,
            isExpanded: true,
            isDense: true,
            borderRadius: BorderRadius.circular(12),
            items: [
              for (final item in items.entries)
                DropdownMenuItem<T>(
                  value: item.key,
                  child: Text(item.value, overflow: TextOverflow.ellipsis),
                ),
            ],
            onChanged: (v) {
              if (v != null) setState(() => onChanged(v));
            },
          ),
        ),
      );

  Widget _slider(
    String label,
    double value,
    double min,
    double max,
    String Function(double) format,
    ValueChanged<double> onChanged,
  ) =>
      Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(children: [
            Expanded(child: Text(label)),
            Text(format(value), style: const TextStyle(fontWeight: FontWeight.w600)),
          ]),
          Slider(
            value: value,
            min: min,
            max: max,
            activeColor: widget.color,
            onChanged: (v) => setState(() => onChanged(v)),
          ),
        ],
      );

  Widget _toggle(String label, bool value, ValueChanged<bool> onChanged) => SwitchListTile.adaptive(
        contentPadding: EdgeInsets.zero,
        title: Text(label),
        value: value,
        onChanged: (v) => setState(() => onChanged(v)),
      );

  Widget _pagesField({String label = 'opt.pages', String? hint}) => _field(
        _spec,
        _t(label),
        hint: hint ?? _t('opt.pages_placeholder'),
        help: _t('opt.pages_help'),
      );

  Widget _positionChoice({bool center = false}) => _choice<String>(
        _t('opt.position'),
        _position,
        {
          for (final p in [
            'bottom-center', 'bottom-right', 'bottom-left', //
            'top-center', 'top-right', 'top-left',
            if (center) 'center',
          ])
            p: _t('opt.position.${p.replaceAll('-', '_')}'),
        },
        (v) => _position = v,
      );

  String _percent(double fraction) => '${(fraction * 100).round()}%';

  List<Widget> _options() => switch (_id) {
        'split' => [
            _choice<String>(
              _t('opt.split.mode'),
              _splitMode,
              {
                'each': _t('opt.split.each'),
                'every': _t('opt.split.every'),
                'ranges': _t('opt.split.ranges'),
              },
              (v) => _splitMode = v,
            ),
            if (_splitMode == 'every') _field(_every, _t('opt.split.every_label'), number: true),
            if (_splitMode == 'ranges')
              _field(_spec, _t('opt.split.ranges_label'),
                  hint: '1-3, 4-10, 11-', help: _t('opt.split.ranges_help')),
          ],
        'extract' => [_pagesField(hint: _t('opt.extract.placeholder'))],
        'delete' => [_pagesField(label: 'opt.delete.pages', hint: '2, 5-7')],
        'rotate' => [
            _choice<int>(
              _t('opt.direction'),
              _rotation,
              {90: _t('opt.rotate.right'), 270: _t('opt.rotate.left'), 180: '180°'},
              (v) => _rotation = v,
            ),
            _pagesField(),
          ],
        'compress' => [
            _choice<String>(
              _t('opt.compress.level'),
              _level,
              {
                for (final l in ['balanced', 'strong', 'ultra', 'print', 'lossless']) l: _t('opt.compress.$l'),
              },
              (v) => _level = v,
            ),
          ],
        'img2pdf' => [_toggle(_t('opt.strip_exif'), _stripMeta, (v) => _stripMeta = v)],
        'pdf2img' => [
            _choice<String>(
              _t('opt.format'),
              _format,
              {'png': _t('opt.pdf2img.png'), 'jpg': 'JPG'},
              (v) => _format = v,
            ),
            _choice<int>(
              _t('opt.resolution'),
              _dpi,
              {
                72: _t('opt.dpi.screen', {'n': 72}),
                150: _t('opt.dpi.recommended', {'n': 150}),
                200: '200 DPI',
                300: _t('opt.dpi.print', {'n': 300}),
              },
              (v) => _dpi = v,
            ),
            _pagesField(),
          ],
        'watermark' => [
            _field(_text, _t('opt.watermark.text'), hint: _t('opt.watermark.placeholder')),
            _slider(_t('opt.watermark.opacity'), _opacity, 0.05, 1, _percent, (v) => _opacity = v),
            _slider(_t('opt.font_size'), _fontSize, 8, 200, (v) => '${v.round()} pt',
                (v) => _fontSize = v.roundToDouble()),
            _choice<double>(
              _t('opt.watermark.angle'),
              _angle,
              {45.0: _t('opt.watermark.diagonal'), 0.0: '0°', 90.0: '90°'},
              (v) => _angle = v,
            ),
            _pagesField(),
          ],
        'pagenum' => [
            _positionChoice(),
            _field(_start, _t('opt.pagenum.start'), number: true),
            _toggle(_t('opt.pagenum.skip_first'), _skipFirst, (v) => _skipFirst = v),
          ],
        'sign' => [
            _signatureEditor(),
            _positionChoice(center: true),
            _slider(_t('opt.sign.width'), _widthFraction, 0.1, 0.8, _percent, (v) => _widthFraction = v),
            _pagesField(hint: _t('opt.sign.pages_placeholder')),
          ],
        'metadata' => [
            _toggle(_t('opt.metadata.clear'), _clearMetadata, (v) => _clearMetadata = v),
            _field(_title, _t('opt.metadata.title')),
            _field(_author, _t('opt.metadata.author')),
            _field(_subject, _t('opt.metadata.subject')),
            _field(_keywords, _t('opt.metadata.keywords')),
          ],
        'encrypt' => [
            _passwordField(_password, _t('opt.encrypt.user_pw')),
            _passwordField(_confirm, _t('opt.encrypt.confirm_pw')),
            _passwordField(_owner, _t('opt.encrypt.owner_pw'), help: _t('opt.encrypt.owner_pw_help')),
            _toggle(_t('opt.encrypt.print'), _allowPrint, (v) => _allowPrint = v),
            _toggle(_t('opt.encrypt.copy'), _allowCopy, (v) => _allowCopy = v),
          ],
        'decrypt' => [
            _passwordField(_password, _t('opt.decrypt.password'), help: _t('opt.decrypt.password_help')),
          ],
        'imgconv' => [
            // Limited to formats package:image can encode (it has no WEBP/AVIF/HEIC encoder).
            _choice<String>(
              _t('opt.target_format'),
              _format,
              {
                for (final f in ['jpg', 'png', 'tiff', 'bmp', 'gif']) f: f.toUpperCase(),
              },
              (v) => _format = v,
            ),
            if (_format == 'jpg')
              _slider(_t('opt.quality'), _quality, 10, 100, (v) => '${v.round()}%', (v) => _quality = v),
            _choice<int>(
              _t('opt.imgconv.max_side'),
              _maxSide,
              {
                0: _t('opt.imgconv.original'),
                for (final px in [3840, 2560, 1920, 1280, 800, 512]) px: '$px px',
              },
              (v) => _maxSide = v,
            ),
            _toggle(_t('opt.strip_exif'), _stripMeta, (v) => _stripMeta = v),
          ],
        'media' => [
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final quick in [
                  ('mp3', 'MP3', Icons.audiotrack_rounded),
                  ('m4a', 'M4A', Icons.audiotrack_rounded),
                  ('wav', 'WAV', Icons.graphic_eq_rounded),
                  if (!_allFilesAudioOnly) ...[
                    ('mp4_h264', 'MP4', Icons.movie_rounded),
                    ('gif', 'GIF', Icons.gif_box_rounded),
                  ],
                ])
                  ChoiceChip(
                    avatar: Icon(
                      quick.$3,
                      size: 16,
                      color: _preset == quick.$1 ? Colors.white : widget.color,
                    ),
                    label: Text(quick.$2),
                    selected: _preset == quick.$1,
                    selectedColor: widget.color,
                    labelStyle: TextStyle(
                      fontWeight: FontWeight.w600,
                      color: _preset == quick.$1 ? Colors.white : null,
                    ),
                    showCheckmark: false,
                    onSelected: (_) => setState(() => _preset = quick.$1),
                  ),
              ],
            ),
            _choice<String>(
              _t('opt.media.preset'),
              _availableMediaPresets.containsKey(_preset) ? _preset : 'mp3',
              _availableMediaPresets,
              (v) => _preset = v,
            ),
            _field(_mediaStart, _t('opt.media.start'), hint: '0:30'),
            _field(_mediaEnd, _t('opt.media.end'), hint: '1:45'),
          ],
        _ => const [],
      };

  Widget _signatureEditor() {
    final image = _signatureImage;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (image == null)
          SignaturePad(controller: _signature, hint: _m(3))
        else
          Container(
            height: 180,
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(12)),
            child: Image.memory(
              image,
              fit: BoxFit.contain,
              errorBuilder: (_, __, ___) => Center(
                child: Text(
                  _t('preview.note.sign_unreadable'),
                  style: const TextStyle(color: Colors.black54),
                ),
              ),
            ),
          ),
        const SizedBox(height: 4),
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          children: [
            TextButton.icon(
              onPressed: () {
                _signature.clear();
                setState(() => _signatureImage = null);
              },
              icon: const Icon(Icons.backspace_outlined),
              label: Text(_t('files.clear')),
            ),
            TextButton.icon(
              onPressed: _pickSignatureImage,
              icon: const Icon(Icons.add_photo_alternate_outlined),
              label: Text(_t('opt.sign.stamp')),
            ),
          ],
        ),
      ],
    );
  }

  // ---------------------------------------------------------------- Layout

  Widget _section({String? title, Widget? trailing, required List<Widget> children}) => Padding(
        padding: const EdgeInsets.only(bottom: 14),
        child: FrostedSurface(
          child: Material(
            type: MaterialType.transparency,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (title != null)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 10),
                    child: Row(children: [
                      Expanded(
                        child: Text(title, style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 15)),
                      ),
                      if (trailing != null) trailing,
                    ]),
                  ),
                ...children,
              ],
            ),
          ),
        ),
      );

  Widget _fileTile(int index) {
    final file = _files[index];
    return ListTile(
      key: ValueKey('${file.path}#$index'),
      contentPadding: EdgeInsets.zero,
      leading: Icon(_fileIcon(file), color: widget.color),
      title: Text(_baseName(file), maxLines: 1, overflow: TextOverflow.ellipsis),
      subtitle: Text(_sizeLabel(file)),
      onTap: () => openFilePreview(context, file, _i18n),
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (_combinesFiles) ...[
            IconButton(
              visualDensity: VisualDensity.compact,
              icon: const Icon(Icons.arrow_upward_rounded),
              tooltip: _t('files.move_up'),
              onPressed: index == 0 ? null : () => _move(index, index - 1),
            ),
            IconButton(
              visualDensity: VisualDensity.compact,
              icon: const Icon(Icons.arrow_downward_rounded),
              tooltip: _t('files.move_down'),
              onPressed: index == _files.length - 1 ? null : () => _move(index, index + 1),
            ),
          ],
          IconButton(
            visualDensity: VisualDensity.compact,
            icon: const Icon(Icons.close_rounded),
            tooltip: _t('files.remove'),
            onPressed: () => setState(() {
              _files.removeAt(index);
              _syncMediaPreset();
            }),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final options = _options();
    return Scaffold(
      appBar: AppBar(
        backgroundColor: Colors.transparent,
        title: Text(_t('tool.$_id.title'), style: const TextStyle(fontWeight: FontWeight.w700)),
      ),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              _section(children: [
                Row(children: [
                  Container(
                    width: 44,
                    height: 44,
                    decoration: BoxDecoration(
                      color: widget.color.withValues(alpha: 0.14),
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Icon(widget.icon, color: widget.color),
                  ),
                  const SizedBox(width: 12),
                  Expanded(child: Text(_t('tool.$_id.subtitle'))),
                ]),
              ]),
              AbsorbPointer(
                absorbing: _running,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    _section(
                      title: _t('files.count', {'n': _files.length}),
                      trailing: _files.isEmpty
                          ? null
                          : TextButton(
                              onPressed: () => setState(_files.clear),
                              child: Text(_t('files.clear')),
                            ),
                      children: [
                        for (var i = 0; i < _files.length; i++) _fileTile(i),
                        FilledButton.tonalIcon(
                          onPressed: _pickFiles,
                          icon: const Icon(Icons.add_rounded),
                          label: Text(_t('files.add')),
                        ),
                        if (_id == 'img2pdf')
                          Padding(
                            padding: const EdgeInsets.only(top: 8),
                            child: OutlinedButton.icon(
                              onPressed: _scanDocument,
                              icon: const Icon(Icons.document_scanner_rounded),
                              label: Text(_m(0)),
                            ),
                          ),
                      ],
                    ),
                    if (options.isNotEmpty)
                      _section(
                        title: _t('output.settings'),
                        children: [
                          for (final (i, option) in options.indexed)
                            Padding(
                              padding: EdgeInsets.only(top: i == 0 ? 0 : 14),
                              child: option,
                            ),
                        ],
                      ),
                  ],
                ),
              ),
              FilledButton.icon(
                style: FilledButton.styleFrom(
                  backgroundColor: widget.color,
                  foregroundColor: Colors.white,
                  minimumSize: const Size.fromHeight(54),
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
                ),
                onPressed: _running || _files.length < _minFiles ? null : _run,
                icon: _running
                    ? const SizedBox(
                        width: 20,
                        height: 20,
                        child: CircularProgressIndicator(strokeWidth: 2.5),
                      )
                    : Icon(widget.icon),
                label: Text(
                  _t('tool.$_id.title'),
                  style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 16),
                ),
              ),
              if (_running)
                Padding(
                  padding: const EdgeInsets.only(top: 12),
                  child: LinearProgressIndicator(
                    value: _progress,
                    color: widget.color,
                    borderRadius: BorderRadius.circular(4),
                  ),
                ),
              const SizedBox(height: 16),
              if (_errors.isNotEmpty)
                _section(children: [
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Icon(Icons.error_outline_rounded, color: scheme.error),
                      const SizedBox(width: 10),
                      Expanded(
                        child: SelectableText(
                          [if (_status != null) _status!, ..._errors].join('\n'),
                          style: TextStyle(color: scheme.error),
                        ),
                      ),
                    ],
                  ),
                ])
              else if (_status != null && _outputs.isEmpty)
                _section(children: [Text(_status!)]),
              if (_outputs.isNotEmpty)
                _section(
                  title: _errors.isEmpty ? _status : _t('files.count', {'n': _outputs.length}),
                  trailing: _outputs.length < 2
                      ? null
                      : Builder(
                          builder: (buttonContext) => IconButton(
                            icon: const Icon(Icons.ios_share_rounded),
                            tooltip: MaterialLocalizations.of(context).shareButtonLabel,
                            onPressed: () => shareFiles(buttonContext, _outputs, _i18n),
                          ),
                        ),
                  children: [
                    for (final file in _outputs) OutputFileTile(file: file, i18n: _i18n),
                  ],
                ),
            ],
          ),
        ),
      ),
    );
  }
}

// ==================================================================== Signature pad

/// Holds the drawn strokes and exports them as a tightly cropped transparent PNG.
class SignatureController extends ChangeNotifier {
  final List<List<Offset>> _strokes = [];

  bool get isEmpty => _strokes.isEmpty;

  void begin(Offset point) {
    _strokes.add([point]);
    notifyListeners();
  }

  void extend(Offset point) {
    if (_strokes.isEmpty) return;
    _strokes.last.add(point);
    notifyListeners();
  }

  void clear() {
    _strokes.clear();
    notifyListeners();
  }

  void paint(Canvas canvas) {
    const ink = Color(0xFF111827);
    const width = 3.0;
    final line = Paint()
      ..color = ink
      ..strokeWidth = width
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round
      ..style = PaintingStyle.stroke;
    for (final stroke in _strokes) {
      if (stroke.length == 1) {
        canvas.drawCircle(stroke.first, width / 2, Paint()..color = ink);
        continue;
      }
      final path = Path()..moveTo(stroke.first.dx, stroke.first.dy);
      for (var i = 1; i < stroke.length - 1; i++) {
        final mid = (stroke[i] + stroke[i + 1]) / 2;
        path.quadraticBezierTo(stroke[i].dx, stroke[i].dy, mid.dx, mid.dy);
      }
      path.lineTo(stroke.last.dx, stroke.last.dy);
      canvas.drawPath(path, line);
    }
  }

  Future<Uint8List> toPng({double scale = 3}) async {
    if (isEmpty) throw StateError('Signature is empty');
    var left = double.infinity, top = double.infinity;
    var right = double.negativeInfinity, bottom = double.negativeInfinity;
    for (final p in _strokes.expand((s) => s)) {
      left = math.min(left, p.dx);
      top = math.min(top, p.dy);
      right = math.max(right, p.dx);
      bottom = math.max(bottom, p.dy);
    }
    final bounds = Rect.fromLTRB(left, top, right, bottom).inflate(6);
    final recorder = ui.PictureRecorder();
    final canvas = Canvas(recorder)
      ..scale(scale)
      ..translate(-bounds.left, -bounds.top);
    paint(canvas);
    final picture = recorder.endRecording();
    final image = await picture.toImage((bounds.width * scale).ceil(), (bounds.height * scale).ceil());
    try {
      final data = await image.toByteData(format: ui.ImageByteFormat.png);
      if (data == null) throw StateError('Could not encode signature');
      return data.buffer.asUint8List();
    } finally {
      image.dispose();
      picture.dispose();
    }
  }
}

/// Wins the gesture arena on touch-down so that signing never scrolls the page.
class _ImmediatePanRecognizer extends PanGestureRecognizer {
  @override
  void addAllowedPointer(PointerDownEvent event) {
    super.addAllowedPointer(event);
    resolve(GestureDisposition.accepted);
  }
}

class SignaturePad extends StatelessWidget {
  final SignatureController controller;
  final String hint;
  final double height;
  const SignaturePad({super.key, required this.controller, required this.hint, this.height = 180});

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(builder: (context, constraints) {
      Offset inside(Offset p) => Offset(p.dx.clamp(0.0, constraints.maxWidth), p.dy.clamp(0.0, height));
      // RawGestureDetector is GestureDetector's base; it is needed for the custom recognizer.
      return RawGestureDetector(
        behavior: HitTestBehavior.opaque,
        gestures: {
          _ImmediatePanRecognizer: GestureRecognizerFactoryWithHandlers<_ImmediatePanRecognizer>(
            _ImmediatePanRecognizer.new,
            (recognizer) => recognizer
              ..dragStartBehavior = DragStartBehavior.down
              ..onStart = ((d) => controller.begin(inside(d.localPosition)))
              ..onUpdate = ((d) => controller.extend(inside(d.localPosition))),
          ),
        },
        child: ClipRRect(
          borderRadius: BorderRadius.circular(12),
          child: Container(
            height: height,
            width: double.infinity,
            // Always paper-white: the ink is dark in both themes.
            color: Colors.white,
            child: Stack(
              fit: StackFit.expand,
              children: [
                ListenableBuilder(
                  listenable: controller,
                  builder: (_, __) => controller.isEmpty
                      ? Center(child: Text(hint, style: const TextStyle(color: Colors.black38)))
                      : const SizedBox.shrink(),
                ),
                CustomPaint(painter: _SignaturePainter(controller)),
              ],
            ),
          ),
        ),
      );
    });
  }
}

class _SignaturePainter extends CustomPainter {
  final SignatureController controller;
  _SignaturePainter(this.controller) : super(repaint: controller);

  @override
  void paint(Canvas canvas, Size size) => controller.paint(canvas);

  @override
  bool shouldRepaint(_SignaturePainter oldDelegate) => oldDelegate.controller != controller;
}

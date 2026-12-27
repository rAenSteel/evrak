import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'l10n/locale_loader.dart';
import 'screens/tool_screen.dart';
import 'theme/evrak_theme.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final i18n = EvrakI18n();
  await i18n.init();
  runApp(EvrakApp(i18n: i18n));
}

class EvrakApp extends StatefulWidget {
  final EvrakI18n i18n;
  const EvrakApp({super.key, required this.i18n});

  @override
  State<EvrakApp> createState() => _EvrakAppState();
}

class _EvrakAppState extends State<EvrakApp> {
  Future<void> _onLanguageChanged(String code) async {
    await widget.i18n.setLanguage(code, persist: true);
    setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Evrak',
      debugShowCheckedModeBanner: false,
      theme: EvrakTheme.light(),
      darkTheme: EvrakTheme.dark(),
      themeMode: ThemeMode.system,
      locale: Locale(widget.i18n.currentCode),
      supportedLocales: EvrakI18n.bundledCodes.map(Locale.new),
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      builder: (context, child) => Directionality(
        textDirection: widget.i18n.isRtl ? TextDirection.rtl : TextDirection.ltr,
        child: child ?? const SizedBox.shrink(),
      ),
      home: HomeScreen(i18n: widget.i18n, onLanguageChanged: _onLanguageChanged),
    );
  }
}

class _MobileTool {
  final String id;
  final IconData icon;
  final Color color;
  const _MobileTool(this.id, this.icon, this.color);
}

const _mobileTools = <_MobileTool>[
  _MobileTool('merge', Icons.call_merge_rounded, Color(0xFFD9534F)),
  _MobileTool('split', Icons.content_cut_rounded, Color(0xFFD9534F)),
  _MobileTool('extract', Icons.file_copy_rounded, Color(0xFFD9534F)),
  _MobileTool('delete', Icons.delete_sweep_rounded, Color(0xFFD9534F)),
  _MobileTool('rotate', Icons.rotate_right_rounded, Color(0xFFD9534F)),
  _MobileTool('compress', Icons.compress_rounded, Color(0xFF2E9D5B)),
  _MobileTool('ocr', Icons.document_scanner_rounded, Color(0xFF2E9D5B)),
  _MobileTool('img2pdf', Icons.photo_library_rounded, Color(0xFF2F7ED8)),
  _MobileTool('pdf2img', Icons.image_rounded, Color(0xFF2F7ED8)),
  _MobileTool('pdf2txt', Icons.text_snippet_rounded, Color(0xFF2F7ED8)),
  _MobileTool('watermark', Icons.water_drop_rounded, Color(0xFF16A2A2)),
  _MobileTool('pagenum', Icons.format_list_numbered_rounded, Color(0xFF16A2A2)),
  _MobileTool('sign', Icons.draw_rounded, Color(0xFF16A2A2)),
  _MobileTool('metadata', Icons.info_outline_rounded, Color(0xFF16A2A2)),
  _MobileTool('encrypt', Icons.lock_rounded, Color(0xFF7B55C7)),
  _MobileTool('decrypt', Icons.lock_open_rounded, Color(0xFF7B55C7)),
  _MobileTool('imgconv', Icons.transform_rounded, Color(0xFFE08A1E)),
  _MobileTool('media', Icons.movie_rounded, Color(0xFFE08A1E)),
];

/// Lower-cases and strips common diacritics so "sikistir" finds "Sıkıştır".
String _fold(String text) {
  const map = {
    'ı': 'i', 'ş': 's', 'ğ': 'g', 'ü': 'u', 'ö': 'o', 'ç': 'c', 'á': 'a', 'à': 'a', 'â': 'a', 'ã': 'a', //
    'ä': 'a', 'é': 'e', 'è': 'e', 'ê': 'e', 'í': 'i', 'ì': 'i', 'î': 'i', 'ó': 'o', 'ò': 'o', 'ô': 'o',
    'õ': 'o', 'ú': 'u', 'ù': 'u', 'û': 'u', 'ñ': 'n', '\u0307': '',
  };
  return text.toLowerCase().split('').map((c) => map[c] ?? c).join();
}

class HomeScreen extends StatefulWidget {
  final EvrakI18n i18n;
  final Future<void> Function(String) onLanguageChanged;
  const HomeScreen({super.key, required this.i18n, required this.onLanguageChanged});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  static const _favoritesKey = 'evrak_favorites';

  final _search = TextEditingController();
  final Set<String> _favorites = {};
  final List<File> _outputs = [];
  int _tab = 0;

  EvrakI18n get i18n => widget.i18n;

  @override
  void initState() {
    super.initState();
    _loadFavorites();
  }

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  Future<void> _loadFavorites() async {
    final prefs = await SharedPreferences.getInstance();
    if (!mounted) return;
    setState(() => _favorites.addAll(prefs.getStringList(_favoritesKey) ?? const []));
  }

  Future<void> _toggleFavorite(String id) async {
    setState(() {
      if (!_favorites.remove(id)) _favorites.add(id);
    });
    final prefs = await SharedPreferences.getInstance();
    await prefs.setStringList(_favoritesKey, _favorites.toList());
  }

  void _addOutputs(List<File> files) {
    if (!mounted) return;
    setState(() {
      final paths = files.map((f) => f.path).toSet();
      _outputs
        ..removeWhere((f) => paths.contains(f.path))
        ..insertAll(0, files);
    });
  }

  void _openTool(_MobileTool tool) {
    FocusScope.of(context).unfocus();
    Navigator.push(
      context,
      MaterialPageRoute<void>(
        builder: (_) => ToolScreen(
          toolId: tool.id,
          icon: tool.icon,
          color: tool.color,
          i18n: i18n,
          onOutputsCreated: _addOutputs,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Evrak', style: TextStyle(fontWeight: FontWeight.w700)),
        backgroundColor: Colors.transparent,
        actions: [
          PopupMenuButton<String>(
            icon: const Icon(Icons.language_rounded),
            tooltip: i18n.t('nav.language'),
            onSelected: widget.onLanguageChanged,
            itemBuilder: (_) => i18n.locales
                .map((l) => PopupMenuItem(
                      value: l.code,
                      child: Row(
                        children: [
                          if (l.code == i18n.currentCode) const Icon(Icons.check, size: 16),
                          if (l.code == i18n.currentCode) const SizedBox(width: 8),
                          Text(l.name),
                        ],
                      ),
                    ))
                .toList(),
          ),
        ],
      ),
      body: IndexedStack(
        index: _tab,
        children: [_buildTools(context), _buildHistory(context)],
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _tab,
        onDestinationSelected: (index) {
          FocusScope.of(context).unfocus();
          setState(() => _tab = index);
        },
        destinations: [
          NavigationDestination(
            icon: const Icon(Icons.home_outlined),
            selectedIcon: const Icon(Icons.home_rounded),
            label: i18n.t('nav.home'),
          ),
          NavigationDestination(
            icon: Badge(
              isLabelVisible: _outputs.isNotEmpty,
              label: Text('${_outputs.length}'),
              child: const Icon(Icons.history_rounded),
            ),
            label: i18n.t('nav.history'),
          ),
        ],
      ),
    );
  }

  Widget _buildTools(BuildContext context) {
    final query = _fold(_search.text.trim());
    final matches = _mobileTools.where((tool) {
      final text = '${tool.id} ${i18n.t('tool.${tool.id}.title')} ${i18n.t('tool.${tool.id}.subtitle')}';
      return _fold(text).contains(query);
    }).toList();
    final favorites = _mobileTools.where((tool) => _favorites.contains(tool.id)).toList();
    // The shared string mentions a desktop shortcut, e.g. "(Ctrl+F)".
    final hint = i18n.t('home.search_placeholder').replaceAll(RegExp(r'\s*[(（][^)）]*Ctrl[^)）]*[)）]'), '');

    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
      children: [
        FrostedSurface(
          child: Row(
            children: [
              const Icon(Icons.verified_user_rounded, color: EvrakTheme.accent),
              const SizedBox(width: 12),
              Expanded(child: Text(i18n.t('home.subtitle'), style: Theme.of(context).textTheme.bodyMedium)),
            ],
          ),
        ),
        const SizedBox(height: 12),
        FrostedSurface(
          padding: const EdgeInsets.symmetric(horizontal: 4),
          child: TextField(
            controller: _search,
            onChanged: (_) => setState(() {}),
            textInputAction: TextInputAction.search,
            textAlignVertical: TextAlignVertical.center,
            decoration: InputDecoration(
              hintText: hint,
              border: InputBorder.none,
              prefixIcon: const Icon(Icons.search_rounded),
              suffixIcon: _search.text.isEmpty
                  ? null
                  : IconButton(
                      icon: const Icon(Icons.close_rounded),
                      tooltip: i18n.t('files.clear'),
                      onPressed: () => setState(_search.clear),
                    ),
            ),
          ),
        ),
        const SizedBox(height: 16),
        if (query.isEmpty && favorites.isNotEmpty) ...[
          Text(i18n.t('home.favorites'), style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 8),
          _buildGrid(context, favorites),
          const Divider(height: 32),
        ],
        if (matches.isEmpty)
          const Padding(
            padding: EdgeInsets.only(top: 48),
            child: Icon(Icons.search_off_rounded, size: 48, color: Colors.grey),
          )
        else
          _buildGrid(context, matches),
      ],
    );
  }

  Widget _buildGrid(BuildContext context, List<_MobileTool> tools) {
    return GridView.builder(
      shrinkWrap: true,
      padding: EdgeInsets.zero,
      physics: const NeverScrollableScrollPhysics(),
      gridDelegate: SliverGridDelegateWithMaxCrossAxisExtent(
        maxCrossAxisExtent: 240,
        mainAxisSpacing: 12,
        crossAxisSpacing: 12,
        // Grows with the system font size so text never overflows the card.
        mainAxisExtent: 76 + MediaQuery.textScalerOf(context).scale(68),
      ),
      itemCount: tools.length,
      itemBuilder: (context, index) => _buildCard(context, tools[index]),
    );
  }

  Widget _buildCard(BuildContext context, _MobileTool tool) {
    final favorite = _favorites.contains(tool.id);
    return InkWell(
      borderRadius: BorderRadius.circular(16),
      onTap: () => _openTool(tool),
      onLongPress: () => _toggleFavorite(tool.id),
      child: FrostedSurface(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Container(
                  width: 40,
                  height: 40,
                  decoration: BoxDecoration(
                    color: tool.color.withValues(alpha: 0.14),
                    borderRadius: BorderRadius.circular(12),
                  ),
                  child: Icon(tool.icon, color: tool.color),
                ),
                SizedBox(
                  width: 40,
                  height: 40,
                  child: IconButton(
                    padding: EdgeInsets.zero,
                    icon: Icon(
                      favorite ? Icons.star_rounded : Icons.star_outline_rounded,
                      color: favorite ? const Color(0xFFF5B301) : Theme.of(context).hintColor,
                    ),
                    tooltip: i18n.t(favorite ? 'home.favorite_remove' : 'home.favorite_add'),
                    onPressed: () => _toggleFavorite(tool.id),
                  ),
                ),
              ],
            ),
            const Spacer(),
            Text(i18n.t('tool.${tool.id}.title'),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 15)),
            const SizedBox(height: 2),
            Text(i18n.t('tool.${tool.id}.subtitle'),
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: Theme.of(context).textTheme.bodySmall),
          ],
        ),
      ),
    );
  }

  Widget _buildHistory(BuildContext context) {
    if (_outputs.isEmpty) {
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.history_rounded, size: 56, color: Colors.grey),
            const SizedBox(height: 12),
            Text(i18n.t('files.count', {'n': 0})),
          ],
        ),
      );
    }
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
      children: [
        Row(
          children: [
            Expanded(
              child: Text(i18n.t('history.title'), style: Theme.of(context).textTheme.titleMedium),
            ),
            TextButton(
              onPressed: () => setState(_outputs.clear),
              child: Text(i18n.t('history.clear')),
            ),
          ],
        ),
        const SizedBox(height: 8),
        for (final file in _outputs)
          Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: FrostedSurface(
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 4),
              child: Material(
                type: MaterialType.transparency,
                child: OutputFileTile(file: file, i18n: i18n),
              ),
            ),
          ),
      ],
    );
  }
}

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

class _ToolGroup {
  final String id;
  final IconData icon;
  final Color color;
  const _ToolGroup(this.id, this.icon, this.color);
}

class _MobileTool {
  final String id;
  final String groupId;
  final IconData icon;
  final Color color;
  const _MobileTool(this.id, this.groupId, this.icon, this.color);
}

const _toolGroups = <_ToolGroup>[
  _ToolGroup('organize', Icons.dashboard_customize_rounded, Color(0xFFD9534F)),
  _ToolGroup('optimize', Icons.auto_awesome_rounded, Color(0xFF2E9D5B)),
  _ToolGroup('convert', Icons.swap_horiz_rounded, Color(0xFF2F7ED8)),
  _ToolGroup('edit', Icons.edit_note_rounded, Color(0xFF16A2A2)),
  _ToolGroup('security', Icons.shield_rounded, Color(0xFF7B55C7)),
  _ToolGroup('files', Icons.perm_media_rounded, Color(0xFFE08A1E)),
];

const _mobileTools = <_MobileTool>[
  // Organize PDF
  _MobileTool('merge', 'organize', Icons.call_merge_rounded, Color(0xFFD9534F)),
  _MobileTool('split', 'organize', Icons.content_cut_rounded, Color(0xFFD9534F)),
  _MobileTool('extract', 'organize', Icons.file_copy_rounded, Color(0xFFD9534F)),
  _MobileTool('delete', 'organize', Icons.delete_sweep_rounded, Color(0xFFD9534F)),
  _MobileTool('rotate', 'organize', Icons.rotate_right_rounded, Color(0xFFD9534F)),
  // Optimize
  _MobileTool('compress', 'optimize', Icons.compress_rounded, Color(0xFF2E9D5B)),
  _MobileTool('ocr', 'optimize', Icons.document_scanner_rounded, Color(0xFF2E9D5B)),
  // Convert PDF
  _MobileTool('img2pdf', 'convert', Icons.photo_library_rounded, Color(0xFF2F7ED8)),
  _MobileTool('pdf2img', 'convert', Icons.image_rounded, Color(0xFF2F7ED8)),
  _MobileTool('pdf2txt', 'convert', Icons.text_snippet_rounded, Color(0xFF2F7ED8)),
  // Edit & Annotate
  _MobileTool('watermark', 'edit', Icons.water_drop_rounded, Color(0xFF16A2A2)),
  _MobileTool('pagenum', 'edit', Icons.format_list_numbered_rounded, Color(0xFF16A2A2)),
  _MobileTool('sign', 'edit', Icons.draw_rounded, Color(0xFF16A2A2)),
  _MobileTool('metadata', 'edit', Icons.info_outline_rounded, Color(0xFF16A2A2)),
  // Security
  _MobileTool('encrypt', 'security', Icons.lock_rounded, Color(0xFF7B55C7)),
  _MobileTool('decrypt', 'security', Icons.lock_open_rounded, Color(0xFF7B55C7)),
  // General Converter (Images & Audio/Video)
  _MobileTool('imgconv', 'files', Icons.transform_rounded, Color(0xFFE08A1E)),
  _MobileTool('media', 'files', Icons.music_video_rounded, Color(0xFFE08A1E)),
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
  String? _selectedGroup; // null = show all separated categories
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
        title: Row(
          children: [
            Container(
              width: 30,
              height: 30,
              decoration: BoxDecoration(
                color: EvrakTheme.accent.withValues(alpha: 0.14),
                borderRadius: BorderRadius.circular(9),
              ),
              child: const Icon(Icons.layers_rounded, size: 18, color: EvrakTheme.accent),
            ),
            const SizedBox(width: 10),
            const Text('Evrak', style: TextStyle(fontWeight: FontWeight.w800, letterSpacing: -0.3)),
          ],
        ),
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
            icon: const Icon(Icons.grid_view_outlined),
            selectedIcon: const Icon(Icons.grid_view_rounded),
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

  Widget _buildCategoryChips(BuildContext context) {
    final dark = Theme.of(context).brightness == Brightness.dark;
    return SizedBox(
      height: 40,
      child: ListView(
        scrollDirection: Axis.horizontal,
        children: [
          Padding(
            padding: const EdgeInsets.only(right: 8),
            child: ChoiceChip(
              avatar: Icon(
                Icons.apps_rounded,
                size: 16,
                color: _selectedGroup == null ? Colors.white : EvrakTheme.accent,
              ),
              label: Text(i18n.t('nav.home')),
              selected: _selectedGroup == null,
              selectedColor: EvrakTheme.accent,
              showCheckmark: false,
              labelStyle: TextStyle(
                fontWeight: FontWeight.w600,
                fontSize: 13,
                color: _selectedGroup == null ? Colors.white : null,
              ),
              side: BorderSide(
                color: _selectedGroup == null
                    ? EvrakTheme.accent
                    : (dark ? Colors.white : Colors.black).withValues(alpha: 0.1),
              ),
              onSelected: (_) => setState(() => _selectedGroup = null),
            ),
          ),
          for (final g in _toolGroups)
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: ChoiceChip(
                avatar: Icon(
                  g.icon,
                  size: 16,
                  color: _selectedGroup == g.id ? Colors.white : g.color,
                ),
                label: Text(i18n.t('group.${g.id}')),
                selected: _selectedGroup == g.id,
                selectedColor: g.color,
                showCheckmark: false,
                labelStyle: TextStyle(
                  fontWeight: FontWeight.w600,
                  fontSize: 13,
                  color: _selectedGroup == g.id ? Colors.white : null,
                ),
                side: BorderSide(
                  color: _selectedGroup == g.id
                      ? g.color
                      : g.color.withValues(alpha: dark ? 0.35 : 0.25),
                ),
                onSelected: (_) => setState(() => _selectedGroup = _selectedGroup == g.id ? null : g.id),
              ),
            ),
        ],
      ),
    );
  }

  Widget _buildSectionHeader(BuildContext context, {required IconData icon, required Color color, required String title, required int count}) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Row(
        children: [
          Container(
            width: 4,
            height: 20,
            decoration: BoxDecoration(
              color: color,
              borderRadius: BorderRadius.circular(4),
            ),
          ),
          const SizedBox(width: 10),
          Icon(icon, size: 18, color: color),
          const SizedBox(width: 6),
          Expanded(
            child: Text(
              title,
              style: Theme.of(context).textTheme.titleMedium?.copyWith(
                    fontWeight: FontWeight.w700,
                    letterSpacing: -0.2,
                  ),
            ),
          ),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 3),
            decoration: BoxDecoration(
              color: color.withValues(alpha: 0.12),
              borderRadius: BorderRadius.circular(20),
            ),
            child: Text(
              '$count',
              style: TextStyle(
                color: color,
                fontSize: 12,
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildTools(BuildContext context) {
    final query = _fold(_search.text.trim());
    final matches = _mobileTools.where((tool) {
      if (_selectedGroup != null && tool.groupId != _selectedGroup) return false;
      if (query.isEmpty) return true;
      final groupLabel = i18n.t('group.${tool.groupId}');
      final extra = tool.id == 'media' ? 'mp3 m4a wav flac opus ogg mp4 video audio ses' : '';
      final text = '${tool.id} $groupLabel $extra ${i18n.t('tool.${tool.id}.title')} ${i18n.t('tool.${tool.id}.subtitle')}';
      return _fold(text).contains(query);
    }).toList();

    final favorites = _mobileTools.where((tool) => _favorites.contains(tool.id)).toList();
    // The shared string mentions a desktop shortcut, e.g. "(Ctrl+F)".
    final hint = i18n.t('home.search_placeholder').replaceAll(RegExp(r'\s*[(（][^)）]*Ctrl[^)）]*[)）]'), '');

    final visibleGroups = _toolGroups
        .map((g) => (group: g, tools: matches.where((t) => t.groupId == g.id).toList()))
        .where((entry) => entry.tools.isNotEmpty)
        .toList();

    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 4, 16, 28),
      children: [
        FrostedSurface(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
          borderColor: EvrakTheme.accent.withValues(alpha: 0.22),
          child: Row(
            children: [
              Container(
                width: 34,
                height: 34,
                decoration: BoxDecoration(
                  color: EvrakTheme.accent.withValues(alpha: 0.13),
                  borderRadius: BorderRadius.circular(10),
                ),
                child: const Icon(Icons.verified_user_rounded, size: 19, color: EvrakTheme.accent),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Text(
                  i18n.t('home.subtitle'),
                  style: Theme.of(context).textTheme.bodySmall?.copyWith(height: 1.35),
                ),
              ),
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
        const SizedBox(height: 12),
        _buildCategoryChips(context),
        const SizedBox(height: 18),
        if (query.isEmpty && _selectedGroup == null && favorites.isNotEmpty) ...[
          _buildSectionHeader(
            context,
            icon: Icons.star_rounded,
            color: const Color(0xFFF5B301),
            title: i18n.t('home.favorites').replaceFirst(RegExp(r'^★\s*'), ''),
            count: favorites.length,
          ),
          _buildGrid(context, favorites),
          const SizedBox(height: 22),
        ],
        if (visibleGroups.isEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 52),
            child: Column(
              children: [
                const Icon(Icons.search_off_rounded, size: 48, color: Colors.grey),
                const SizedBox(height: 10),
                Text(
                  i18n.t('home.unsupported'),
                  style: Theme.of(context).textTheme.bodyMedium?.copyWith(color: Colors.grey),
                ),
              ],
            ),
          )
        else
          for (var i = 0; i < visibleGroups.length; i++) ...[
            if (i > 0) const SizedBox(height: 22),
            _buildSectionHeader(
              context,
              icon: visibleGroups[i].group.icon,
              color: visibleGroups[i].group.color,
              title: i18n.t('group.${visibleGroups[i].group.id}'),
              count: visibleGroups[i].tools.length,
            ),
            _buildGrid(context, visibleGroups[i].tools),
          ],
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
        mainAxisExtent: 82 + MediaQuery.textScalerOf(context).scale(68),
      ),
      itemCount: tools.length,
      itemBuilder: (context, index) => _buildCard(context, tools[index]),
    );
  }

  Widget _buildCard(BuildContext context, _MobileTool tool) {
    final favorite = _favorites.contains(tool.id);
    final dark = Theme.of(context).brightness == Brightness.dark;
    return Material(
      color: Colors.transparent,
      child: InkWell(
        borderRadius: BorderRadius.circular(18),
        onTap: () => _openTool(tool),
        onLongPress: () => _toggleFavorite(tool.id),
        child: FrostedSurface(
          radius: 18,
          borderColor: tool.color.withValues(alpha: dark ? 0.24 : 0.18),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Container(
                    width: 42,
                    height: 42,
                    decoration: BoxDecoration(
                      color: tool.color.withValues(alpha: dark ? 0.20 : 0.13),
                      borderRadius: BorderRadius.circular(13),
                    ),
                    child: Icon(tool.icon, color: tool.color, size: 22),
                  ),
                  SizedBox(
                    width: 36,
                    height: 36,
                    child: IconButton(
                      padding: EdgeInsets.zero,
                      icon: Icon(
                        favorite ? Icons.star_rounded : Icons.star_outline_rounded,
                        size: 20,
                        color: favorite ? const Color(0xFFF5B301) : Theme.of(context).hintColor.withValues(alpha: 0.6),
                      ),
                      tooltip: i18n.t(favorite ? 'home.favorite_remove' : 'home.favorite_add'),
                      onPressed: () => _toggleFavorite(tool.id),
                    ),
                  ),
                ],
              ),
              const Spacer(),
              Text(
                i18n.t('tool.${tool.id}.title'),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 15, letterSpacing: -0.2),
              ),
              const SizedBox(height: 3),
              Text(
                i18n.t('tool.${tool.id}.subtitle'),
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: Theme.of(context).textTheme.bodySmall?.copyWith(height: 1.3),
              ),
            ],
          ),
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
            Icon(Icons.history_rounded, size: 56, color: Theme.of(context).hintColor.withValues(alpha: 0.5)),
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

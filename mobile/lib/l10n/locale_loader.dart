import 'dart:convert';
import 'package:flutter/services.dart';
import 'package:shared_preferences/shared_preferences.dart';

class LocaleMeta {
  final String code;
  final String name;
  final String englishName;
  final bool rtl;
  const LocaleMeta({required this.code, required this.name, required this.englishName, required this.rtl});
}

class EvrakI18n {
  static const String defaultLang = 'tr';
  static const String _prefKey = 'evrak_language';
  static const List<String> bundledCodes = [
    'tr', 'en', 'zh', 'es', 'hi', 'ar', 'pt', 'fr', 'de', 'ru', 'ja', 'ko', 'it', 'id', 'vi'
  ];

  String _current = defaultLang;
  Map<String, String> _strings = {};
  Map<String, String> _fallbackTr = {};
  final List<LocaleMeta> locales = [];

  String get currentCode => _current;
  bool get isRtl => locales.any((l) => l.code == _current && l.rtl);

  Future<void> init() async {
    locales.clear();
    for (final code in bundledCodes) {
      try {
        final raw = await rootBundle.loadString('assets/locales/$code.json');
        final data = jsonDecode(raw) as Map<String, dynamic>;
        final meta = data['_meta'] as Map<String, dynamic>;
        locales.add(LocaleMeta(
          code: meta['code'] as String,
          name: meta['name'] as String,
          englishName: meta['english_name'] as String,
          rtl: (meta['rtl'] as bool?) ?? false,
        ));
        if (code == defaultLang) {
          _fallbackTr = Map<String, String>.from(data['strings'] as Map);
        }
      } catch (_) {}
    }
    final prefs = await SharedPreferences.getInstance();
    final saved = prefs.getString(_prefKey) ?? defaultLang;
    await setLanguage(saved, persist: false);
  }

  Future<void> setLanguage(String code, {bool persist = true}) async {
    final valid = locales.any((l) => l.code == code) ? code : defaultLang;
    final raw = await rootBundle.loadString('assets/locales/$valid.json');
    final data = jsonDecode(raw) as Map<String, dynamic>;
    _strings = Map<String, String>.from(data['strings'] as Map);
    _current = valid;
    if (persist) {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(_prefKey, valid);
    }
  }

  String t(String key, [Map<String, Object?> params = const {}]) {
    var text = _strings[key] ?? _fallbackTr[key] ?? key;
    params.forEach((k, v) {
      text = text.replaceAll('{$k}', '$v');
    });
    return text;
  }
}

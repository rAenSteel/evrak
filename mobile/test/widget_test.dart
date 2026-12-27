// Unit tests for Evrak Mobile: locale files and PDF page-range parsing.
import 'dart:convert';
import 'dart:io';

import 'package:evrak_mobile/services/pdf_service.dart';
import 'package:flutter_test/flutter_test.dart';

const _localeCodes = [
  'tr', 'en', 'zh', 'es', 'hi', 'ar', 'pt', 'fr', //
  'de', 'ru', 'ja', 'ko', 'it', 'id', 'vi',
];

Map<String, dynamic> _loadStrings(String code) {
  final file = File('assets/locales/$code.json');
  expect(file.existsSync(), isTrue, reason: '${file.path} is missing');
  final data = jsonDecode(file.readAsStringSync()) as Map<String, dynamic>;
  expect(data['_meta'], isA<Map<String, dynamic>>(), reason: '$code: _meta');
  expect(data['strings'], isA<Map<String, dynamic>>(), reason: '$code: strings');
  return data['strings'] as Map<String, dynamic>;
}

void main() {
  group('locale files', () {
    test('tr.json has 400 keys', () {
      expect(_loadStrings('tr').length, 400);
    });

    for (final code in _localeCodes) {
      test('$code.json is valid and matches the tr.json key count', () {
        expect(_loadStrings(code).length, _loadStrings('tr').length);
      });
    }
  });

  group('EvrakPdfService.parseRanges', () {
    test('parses pages and ranges into zero-based indices', () {
      expect(EvrakPdfService.parseRanges('1,3-5', 10), [0, 2, 3, 4]);
    });

    test('selects every page for an empty spec', () {
      expect(EvrakPdfService.parseRanges('', 3), [0, 1, 2]);
    });

    test('rejects a page beyond the end of the document', () {
      expect(() => EvrakPdfService.parseRanges('11', 10), throwsFormatException);
    });
  });
}

import 'dart:ui';
import 'package:flutter/material.dart';

/// Apple Liquid-Glass inspired Calm Frosted Minimalism theme for Android & iOS.
class EvrakTheme {
  static const Color accent = Color(0xFF3B82F6);

  static ThemeData light() => ThemeData(
        useMaterial3: true,
        brightness: Brightness.light,
        colorSchemeSeed: accent,
        scaffoldBackgroundColor: const Color(0xFFF4F6FA),
        cardTheme: CardThemeData(
          elevation: 0,
          color: Colors.white.withValues(alpha: 0.85),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
            side: BorderSide(color: Colors.black.withValues(alpha: 0.06)),
          ),
        ),
      );

  static ThemeData dark() => ThemeData(
        useMaterial3: true,
        brightness: Brightness.dark,
        colorSchemeSeed: accent,
        scaffoldBackgroundColor: const Color(0xFF13161C),
        cardTheme: CardThemeData(
          elevation: 0,
          color: const Color(0xFF1D222C).withValues(alpha: 0.85),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
            side: BorderSide(color: Colors.white.withValues(alpha: 0.08)),
          ),
        ),
      );
}

class FrostedSurface extends StatelessWidget {
  final Widget child;
  final EdgeInsetsGeometry padding;
  final double radius;
  const FrostedSurface({super.key, required this.child, this.padding = const EdgeInsets.all(14), this.radius = 16});

  @override
  Widget build(BuildContext context) {
    final dark = Theme.of(context).brightness == Brightness.dark;
    return ClipRRect(
      borderRadius: BorderRadius.circular(radius),
      child: BackdropFilter(
        filter: ImageFilter.blur(sigmaX: 16, sigmaY: 16),
        child: Container(
          padding: padding,
          decoration: BoxDecoration(
            color: (dark ? const Color(0xFF1E2430) : Colors.white).withValues(alpha: dark ? 0.72 : 0.78),
            borderRadius: BorderRadius.circular(radius),
            border: Border.all(color: (dark ? Colors.white : Colors.black).withValues(alpha: dark ? 0.09 : 0.06)),
          ),
          child: child,
        ),
      ),
    );
  }
}

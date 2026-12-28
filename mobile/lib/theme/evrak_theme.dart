import 'dart:ui';
import 'package:flutter/material.dart';

/// Apple Liquid-Glass inspired Calm Frosted Minimalism theme for Android & iOS.
class EvrakTheme {
  static const Color accent = Color(0xFF3B82F6);

  static ThemeData light() => ThemeData(
        useMaterial3: true,
        brightness: Brightness.light,
        colorSchemeSeed: accent,
        scaffoldBackgroundColor: const Color(0xFFF1F4F9),
        appBarTheme: const AppBarTheme(
          centerTitle: false,
          scrolledUnderElevation: 0,
        ),
        navigationBarTheme: NavigationBarThemeData(
          backgroundColor: Colors.white.withValues(alpha: 0.92),
          indicatorColor: accent.withValues(alpha: 0.14),
        ),
        cardTheme: CardThemeData(
          elevation: 0,
          color: Colors.white.withValues(alpha: 0.9),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(18),
            side: BorderSide(color: Colors.black.withValues(alpha: 0.06)),
          ),
        ),
      );

  static ThemeData dark() => ThemeData(
        useMaterial3: true,
        brightness: Brightness.dark,
        colorSchemeSeed: accent,
        scaffoldBackgroundColor: const Color(0xFF10131A),
        appBarTheme: const AppBarTheme(
          centerTitle: false,
          scrolledUnderElevation: 0,
        ),
        navigationBarTheme: NavigationBarThemeData(
          backgroundColor: const Color(0xFF171B24).withValues(alpha: 0.95),
          indicatorColor: accent.withValues(alpha: 0.22),
        ),
        cardTheme: CardThemeData(
          elevation: 0,
          color: const Color(0xFF1A202B).withValues(alpha: 0.9),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(18),
            side: BorderSide(color: Colors.white.withValues(alpha: 0.08)),
          ),
        ),
      );
}

class FrostedSurface extends StatelessWidget {
  final Widget child;
  final EdgeInsetsGeometry padding;
  final double radius;
  final Color? borderColor;
  final Color? tintColor;

  const FrostedSurface({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(14),
    this.radius = 18,
    this.borderColor,
    this.tintColor,
  });

  @override
  Widget build(BuildContext context) {
    final dark = Theme.of(context).brightness == Brightness.dark;
    final baseColor = tintColor ?? (dark ? const Color(0xFF1B212D) : Colors.white);
    final border = borderColor ?? (dark ? Colors.white : Colors.black).withValues(alpha: dark ? 0.09 : 0.07);
    return ClipRRect(
      borderRadius: BorderRadius.circular(radius),
      child: BackdropFilter(
        filter: ImageFilter.blur(sigmaX: 16, sigmaY: 16),
        child: Container(
          padding: padding,
          decoration: BoxDecoration(
            color: baseColor.withValues(alpha: dark ? 0.78 : 0.88),
            borderRadius: BorderRadius.circular(radius),
            border: Border.all(color: border),
            boxShadow: dark
                ? null
                : [
                    BoxShadow(
                      color: Colors.black.withValues(alpha: 0.03),
                      blurRadius: 10,
                      offset: const Offset(0, 3),
                    ),
                  ],
          ),
          child: child,
        ),
      ),
    );
  }
}

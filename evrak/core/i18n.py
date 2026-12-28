"""Çoklu dil (i18n) desteği: resources/locales/*.json dil paketlerini yükler ve tercihi saklar."""
from __future__ import annotations

import json
import re
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_LANG = "en"

_CODE_RE = re.compile(r"[A-Za-z0-9_-]+")


@dataclass(frozen=True)
class LocaleInfo:
    code: str
    name: str
    english_name: str
    rtl: bool
    path: Path


@dataclass(frozen=True)
class _Active:
    """Etkin dilin değişmez görüntüsü; tek atamayla değiştirildiği için t() kilitsiz okuyabilir."""
    code: str
    rtl: bool
    strings: dict[str, str]


_lock = threading.RLock()
_active: _Active | None = None              # None: henüz dil seçilmedi, varsayılan geçerli
_fallback: dict[str, str] | None = None     # Türkçe metinler (bir kez yüklenir)


def locales_dir() -> Path:
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        p = Path(meipass) / "resources" / "locales"
        if p.is_dir():
            return p
    return Path(__file__).resolve().parents[2] / "resources" / "locales"


# ------------------------------------------------------------------ dosya okuma

def _read_locale(path: Path) -> tuple[LocaleInfo, dict[str, str]] | None:
    """Dil dosyasını okur; eksik ya da bozuksa None döner. Dil kodu dosya adıdır."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None
    meta, strings = data.get("_meta"), data.get("strings")
    if not isinstance(meta, dict) or not isinstance(strings, dict):
        return None
    name = meta.get("name")
    if not isinstance(name, str) or not name.strip():
        return None
    english = meta.get("english_name")
    info = LocaleInfo(code=path.stem, name=name,
                      english_name=english if isinstance(english, str) and english else name,
                      rtl=meta.get("rtl") is True, path=path)
    return info, {k: v for k, v in strings.items() if isinstance(v, str)}


def _load(code: str) -> tuple[LocaleInfo, dict[str, str]] | None:
    if not isinstance(code, str) or not _CODE_RE.fullmatch(code):
        return None
    return _read_locale(locales_dir() / f"{code}.json")


def _fallback_strings() -> dict[str, str]:
    global _fallback
    table = _fallback
    if table is None:
        with _lock:
            if _fallback is None:
                loaded = _load(DEFAULT_LANG)
                _fallback = loaded[1] if loaded else {}
            table = _fallback
    return table


def available_locales() -> list[LocaleInfo]:
    """Geçerli dil paketleri: önce İngilizce, sonra Türkçe, sonra ada göre."""
    found = [loaded[0] for p in locales_dir().glob("*.json") if (loaded := _read_locale(p))]
    order = {DEFAULT_LANG: 0, "tr": 1}
    return sorted(found, key=lambda i: (order.get(i.code, 2), i.name.casefold(), i.code))


# ------------------------------------------------------------------ etkin dil

def current_language() -> str:
    active = _active
    return active.code if active else DEFAULT_LANG


def is_rtl(code: str | None = None) -> bool:
    active = _active
    if active is not None and code in (None, active.code):
        return active.rtl
    loaded = _load(code or DEFAULT_LANG)
    return loaded[0].rtl if loaded else False


def _qsettings() -> Any | None:
    """Qt yoksa (yalnızca çekirdek kullanımı) None döner."""
    try:
        from PySide6.QtCore import QSettings
    except (ImportError, OSError):
        return None
    return QSettings("Evrak", "Evrak")


def load_saved_language() -> str:
    """Kayıtlı dili etkinleştirir. Paketi bulunamayan kayıtlı tercih silinmez, yalnızca yok sayılır."""
    store = _qsettings()
    saved = store.value("language", DEFAULT_LANG) if store is not None else DEFAULT_LANG
    code = saved if isinstance(saved, str) else DEFAULT_LANG
    if code not in {i.code for i in available_locales()}:
        code = DEFAULT_LANG
    return set_language(code, persist=False)


def set_language(code: str, *, persist: bool = True) -> str:
    """Dili etkinleştirir (bilinmiyorsa Türkçe) ve gerçekten etkin olan kodu döndürür."""
    global _active
    with _lock:
        fallback = _fallback_strings()
        loaded = _load(code) or _load(DEFAULT_LANG)
        if loaded:
            info, strings = loaded
            _active = _Active(info.code, info.rtl, strings)
        else:
            _active = _Active(DEFAULT_LANG, False, fallback)
        active_code = _active.code
        if persist:
            store = _qsettings()
            if store is not None:
                store.setValue("language", active_code)
                store.sync()
    return active_code


# ------------------------------------------------------------------ çeviri

def t(key: str, default: str | None = None, **kwargs) -> str:
    """Metni etkin dilde, yoksa Türkçe, yoksa default, yoksa anahtarın kendisi olarak döndürür."""
    active = _active
    fallback = _fallback_strings()
    options = [active.strings.get(key) if active else None, fallback.get(key), default, key]
    candidates = [s for s in options if s is not None]
    if not kwargs:
        return candidates[0]
    # Çeviride hatalı yer tutucu varsa sıradaki kaynağa geç; anahtar en son çaredir.
    for text in candidates[:-1]:
        try:
            return text.format(**kwargs)
        except (LookupError, ValueError, AttributeError, TypeError):
            continue
    return candidates[0]

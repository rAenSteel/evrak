"""Sayfa aralığı ifadelerini çözümler: "1-3, 5, 8-", "-4", "son", "tek", "çift"."""
from __future__ import annotations

from .errors import ToolError

_LAST = {"son", "end", "last", "n"}


def _num(token: str, count: int) -> int:
    t = token.strip().lower()
    if t in _LAST:
        return count
    if not t.isdigit():
        raise ToolError(f"Geçersiz sayfa numarası: '{token.strip()}'")
    v = int(t)
    if v < 1 or v > count:
        raise ToolError(f"Sayfa {v} yok (belgede {count} sayfa var).")
    return v


def _parse_part(part: str, count: int) -> list[int]:
    p = part.strip().lower()
    if not p:
        return []
    if p in ("tek", "odd"):
        return list(range(0, count, 2))
    if p in ("çift", "cift", "even"):
        return list(range(1, count, 2))
    if p in ("hepsi", "tümü", "tumu", "all", "*"):
        return list(range(count))
    if "-" in p:
        a, b = p.split("-", 1)
        start = _num(a, count) if a.strip() else 1
        end = _num(b, count) if b.strip() else count
        step = 1 if end >= start else -1
        return [i - 1 for i in range(start, end + step, step)]
    return [_num(p, count) - 1]


def parse_ranges(spec: str, count: int) -> list[int]:
    """0 tabanlı sayfa indeksleri (verilen sırayla, tekrar olabilir)."""
    if count <= 0:
        raise ToolError("Belgede sayfa yok.")
    spec = (spec or "").strip()
    if not spec:
        return list(range(count))
    out: list[int] = []
    for part in spec.replace(";", ",").split(","):
        out.extend(_parse_part(part, count))
    if not out:
        raise ToolError("Hiç sayfa seçilmedi.")
    return out


def parse_range_groups(spec: str, count: int) -> list[list[int]]:
    """Virgülle ayrılmış her parça ayrı bir grup (bölme işlemi için)."""
    groups = []
    for part in (spec or "").replace(";", ",").split(","):
        g = _parse_part(part, count)
        if g:
            groups.append(g)
    if not groups:
        raise ToolError("Bölme aralığı girilmedi. Örnek: 1-3, 4-10, 11-")
    return groups

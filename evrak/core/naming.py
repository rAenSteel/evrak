from __future__ import annotations

import os
import tempfile
from pathlib import Path


def _read_umask() -> int:
    mask = os.umask(0o077)
    os.umask(mask)
    return mask


# umask yalnızca değiştirilerek okunabilir; iş parçacıkları başlamadan, içe aktarırken bir kez oku.
_UMASK = _read_umask()


def _taken(p: Path) -> bool:
    """Kırık sembolik bağlar da dolu sayılır (exists() onlar için False döner)."""
    return p.exists() or p.is_symlink()


def unique_path(directory: Path | str, stem: str, ext: str) -> Path:
    """Var olan dosyanın üzerine yazmamak için 'ad (1).ext' biçiminde benzersiz yol üretir."""
    directory = Path(directory)
    ext = ext if ext.startswith(".") or not ext else "." + ext
    candidate = directory / f"{stem}{ext}"
    i = 1
    while _taken(candidate):
        candidate = directory / f"{stem} ({i}){ext}"
        i += 1
    return candidate


def unique_dir(directory: Path | str, name: str) -> Path:
    directory = Path(directory)
    candidate = directory / name
    i = 1
    while _taken(candidate):
        candidate = directory / f"{name} ({i})"
        i += 1
    candidate.mkdir(parents=True)
    return candidate


def temp_sibling(out: Path, ext: str = "") -> Path:
    """Hedefin yanında tahmin edilemeyen adlı, özel (0600) boş geçici dosya oluşturur.

    Dosya gerçekten oluşturulur: çağıran, hata durumunda silmekle yükümlüdür.
    """
    out = Path(out)
    suffix = "." + ext.lstrip(".") if ext else ".part"
    fd, name = tempfile.mkstemp(prefix=f".{out.stem}.evrak-", suffix=suffix, dir=out.parent)
    os.close(fd)
    return Path(name)


def finalize(tmp: Path, target: Path) -> Path:
    try:
        # mkstemp 0600 ile oluşturur; çıktı kullanıcının olağan umask izinlerini alsın.
        os.chmod(tmp, 0o666 & ~_UMASK)
    except OSError:
        pass  # izin desteklemeyen dosya sistemleri
    os.replace(tmp, target)
    return target


def human_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"

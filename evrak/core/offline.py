"""Linux seccomp tabanlı çevrimdışı kilit: tüm ağ soketlerini çekirdek düzeyinde engeller."""
from __future__ import annotations

import ctypes as c
import errno
import functools
import os
import subprocess
import sys
import tempfile
from typing import Callable

_ACTIVE = False
_STATUS_DETAIL = "Henüz etkinleştirilmedi"

_PROXY_VARS = (
    "http_proxy", "https_proxy", "ftp_proxy", "all_proxy", "no_proxy",
    "HTTP_PROXY", "HTTPS_PROXY", "FTP_PROXY", "ALL_PROXY", "NO_PROXY",
)


class _ScmpArgCmp(c.Structure):
    _fields_ = [
        ("arg", c.c_uint),
        ("op", c.c_int),
        ("datum_a", c.c_uint64),
        ("datum_b", c.c_uint64),
    ]


class _SockFprog(c.Structure):
    _fields_ = [("len", c.c_ushort), ("filter", c.c_void_p)]


def strip_proxy_env(env: dict[str, str] | None = None) -> None:
    target = os.environ if env is None else env
    for key in _PROXY_VARS:
        target.pop(key, None)


def is_active() -> bool:
    return _ACTIVE


def status_detail() -> str:
    return _STATUS_DETAIL


def libseccomp_available() -> bool:
    if not sys.platform.startswith("linux"):
        return False
    try:
        c.CDLL("libseccomp.so.2")
        return True
    except OSError:
        return False


def _build_filter(lib) -> int:
    """Ağ engeli kurallarını içeren (henüz yüklenmemiş) seccomp bağlamını döndürür."""
    SCMP_ACT_ALLOW = 0x7FFF0000
    SCMP_ACT_ERRNO_EPERM = 0x00050000 | errno.EPERM
    SCMP_CMP_NE = 1
    AF_UNIX = 1

    lib.seccomp_init.restype = c.c_void_p
    lib.seccomp_init.argtypes = [c.c_uint32]
    lib.seccomp_load.argtypes = [c.c_void_p]
    lib.seccomp_load.restype = c.c_int
    lib.seccomp_release.argtypes = [c.c_void_p]
    lib.seccomp_rule_add_array.argtypes = [
        c.c_void_p, c.c_uint32, c.c_int, c.c_uint, c.POINTER(_ScmpArgCmp)
    ]
    lib.seccomp_rule_add_array.restype = c.c_int
    lib.seccomp_syscall_resolve_name.argtypes = [c.c_char_p]
    lib.seccomp_syscall_resolve_name.restype = c.c_int

    ctx = lib.seccomp_init(SCMP_ACT_ALLOW)
    if not ctx:
        raise RuntimeError("seccomp başlatılamadı")
    try:
        for name in (b"socket", b"socketpair", b"io_uring_setup"):
            nr = lib.seccomp_syscall_resolve_name(name)
            if nr < 0:
                if name == b"io_uring_setup":
                    continue
                raise RuntimeError(f"Sistem çağrısı çözümlenemedi: {name.decode()}")
            rule = _ScmpArgCmp(0, SCMP_CMP_NE, AF_UNIX, 0)
            arg_cnt = 1 if name != b"io_uring_setup" else 0
            rc = lib.seccomp_rule_add_array(
                ctx, SCMP_ACT_ERRNO_EPERM, nr, arg_cnt, c.byref(rule) if arg_cnt else None
            )
            if rc != 0:
                raise RuntimeError(f"seccomp kuralı eklenemedi ({name.decode()}: {rc})")
    except BaseException:
        lib.seccomp_release(ctx)
        raise
    return ctx


def enable_offline_sandbox() -> tuple[bool, str]:
    """AF_UNIX dışındaki soketleri ve io_uring_setup'ı BU süreçte ve alt süreçlerinde engeller.

    Arayüz süreci bunu çağırmaz (xdg-open ile açılan tarayıcı/dosya yöneticisi de kilitlenirdi);
    harici araçlar için child_sandbox_preexec() kullanılır.
    """
    global _ACTIVE, _STATUS_DETAIL
    strip_proxy_env()
    if _ACTIVE:
        return True, _STATUS_DETAIL
    if not sys.platform.startswith("linux"):
        _STATUS_DETAIL = "Yalnızca Linux desteklenir"
        return False, _STATUS_DETAIL
    try:
        lib = c.CDLL("libseccomp.so.2")
    except OSError as e:
        _STATUS_DETAIL = f"libseccomp.so.2 bulunamadı ({e})"
        return False, _STATUS_DETAIL
    try:
        ctx = _build_filter(lib)
    except RuntimeError as e:
        _STATUS_DETAIL = str(e)
        return False, _STATUS_DETAIL
    try:
        rc = lib.seccomp_load(ctx)
    finally:
        lib.seccomp_release(ctx)
    if rc != 0:
        _STATUS_DETAIL = f"seccomp yüklenemedi (kod {rc})"
        return False, _STATUS_DETAIL

    _ACTIVE = True
    _STATUS_DETAIL = "Etkin (ağ soketleri çekirdekte engelli)"
    return True, _STATUS_DETAIL


@functools.lru_cache(maxsize=1)
def child_sandbox_preexec() -> Callable[[], None] | None:
    """Alt süreç için preexec_fn döndürür (seccomp kullanılamıyorsa None).

    BPF programı ana süreçte hazırlanır; fork sonrasında yalnızca iki prctl çağrısı yapılır
    (çok iş parçacıklı süreçte dlopen / libseccomp çağırmak kilitlenmeye yol açabilir).
    """
    if not sys.platform.startswith("linux"):
        return None
    try:
        lib = c.CDLL("libseccomp.so.2")
        ctx = _build_filter(lib)
        try:
            lib.seccomp_export_bpf.argtypes = [c.c_void_p, c.c_int]
            lib.seccomp_export_bpf.restype = c.c_int
            with tempfile.TemporaryFile() as f:
                if lib.seccomp_export_bpf(ctx, f.fileno()) != 0:
                    return None
                f.seek(0)
                bpf = f.read()
        finally:
            lib.seccomp_release(ctx)
        if not bpf or len(bpf) % 8:
            return None
        prctl = c.CDLL(None, use_errno=True).prctl
        prctl.argtypes = [c.c_int, c.c_ulong, c.c_ulong, c.c_ulong, c.c_ulong]
        prctl.restype = c.c_int
        buf = c.create_string_buffer(bpf, len(bpf))
        prog = _SockFprog(len(bpf) // 8, c.cast(buf, c.c_void_p))
        addr = c.addressof(prog)
    except (OSError, AttributeError, RuntimeError, ValueError):
        return None

    def _preexec(_keep=(buf, prog)) -> None:
        # Kilit kurulamazsa araç ağ erişimiyle sessizce çalışmasın: hata exec'i durdurur
        # (ana süreçte subprocess.SubprocessError olarak görünür).
        if prctl(38, 1, 0, 0, 0) != 0:     # PR_SET_NO_NEW_PRIVS
            raise OSError(c.get_errno(), "PR_SET_NO_NEW_PRIVS başarısız")
        if prctl(22, 2, addr, 0, 0) != 0:  # PR_SET_SECCOMP, SECCOMP_MODE_FILTER
            raise OSError(c.get_errno(), "PR_SET_SECCOMP başarısız")

    return _preexec


@functools.lru_cache(maxsize=1)
def child_sandbox_available() -> bool:
    """Bir deneme alt süreciyle ağın gerçekten engellendiğini doğrular."""
    preexec = child_sandbox_preexec()
    if preexec is None:
        return False
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--internal-worker", "seccomp-probe"]
    else:
        probe = ("import socket, sys\n"
                 "try:\n    socket.socket(socket.AF_INET).close()\n"
                 "except PermissionError:\n    sys.exit(0)\n"
                 "sys.exit(1)\n")
        cmd = [sys.executable, "-I", "-S", "-c", probe]
    try:
        return subprocess.run(cmd, preexec_fn=preexec, capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def child_status_detail() -> str:
    if child_sandbox_available():
        return "Etkin (alt süreçlerde ağ soketleri çekirdekte engelli)"
    return "Kullanılamıyor (libseccomp yok ya da çekirdek/kapsayıcı izin vermiyor)"

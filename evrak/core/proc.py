"""Harici programları iptal edilebilir ve satır satır okunabilir şekilde çalıştırır."""
from __future__ import annotations

import os
import queue
import signal
import subprocess
import sys
import threading
from collections import deque
from typing import Callable, Sequence

from .context import JobContext
from .errors import Cancelled, ToolError
from .offline import child_sandbox_preexec, strip_proxy_env


IS_WIN = sys.platform == "win32"


def _group_kwargs() -> dict:
    """Alt süreci kendi grubunda başlatan, platforma özgü Popen argümanları."""
    if IS_WIN:
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
    return {"start_new_session": True, "preexec_fn": child_sandbox_preexec()}


def _kill_tree_windows(p: subprocess.Popen) -> None:
    try:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        p.wait(timeout=3)
    except (OSError, subprocess.SubprocessError):
        p.kill()
        p.wait()


def _kill_group(p: subprocess.Popen) -> None:
    if IS_WIN:
        _kill_tree_windows(p)
        return
    try:
        os.killpg(p.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        return
    try:
        p.wait(timeout=3)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.wait()


def run(cmd: Sequence[str], ctx: JobContext | None = None, *,
        on_stdout: Callable[[str], None] | None = None,
        on_stderr: Callable[[str], None] | None = None,
        env: dict | None = None, cwd: str | None = None,
        error_label: str | None = None, ok_codes: Sequence[int] = (0,)) -> tuple[int, str]:
    """Komutu çalıştırır. (dönüş kodu, stderr kuyruğu) döner.

    ok_codes dışındaki dönüş kodlarında ToolError fırlatır. İptal edilirse süreç
    grubunu öldürür ve Cancelled fırlatır.
    """
    full_env = os.environ.copy()
    strip_proxy_env(full_env)
    full_env.setdefault("LC_ALL", "C.UTF-8")
    if env:
        full_env.update(env)
    try:
        p = subprocess.Popen(
            list(cmd), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL, env=full_env, cwd=cwd,
            text=True, encoding="utf-8", errors="replace",
            bufsize=1, **_group_kwargs(),
        )
    except FileNotFoundError:
        raise ToolError(f"Program bulunamadı: {cmd[0]}")

    q: "queue.Queue[tuple[str, str | None]]" = queue.Queue()
    err_tail: deque[str] = deque(maxlen=60)

    def reader(stream, name):
        for line in stream:
            q.put((name, line.rstrip("\r\n")))
        q.put((name, None))

    threads = [threading.Thread(target=reader, args=(p.stdout, "out"), daemon=True),
               threading.Thread(target=reader, args=(p.stderr, "err"), daemon=True)]
    for t in threads:
        t.start()

    open_streams = 2
    try:
        while open_streams:
            if ctx is not None and ctx.cancelled:
                _kill_group(p)
                raise Cancelled()
            try:
                name, line = q.get(timeout=0.1)
            except queue.Empty:
                continue
            if line is None:
                open_streams -= 1
                continue
            if name == "out":
                if on_stdout:
                    on_stdout(line)
            else:
                err_tail.append(line)
                if on_stderr:
                    on_stderr(line)
        code = p.wait()
    except BaseException:
        if p.poll() is None:
            _kill_group(p)
        raise

    tail = "\n".join(err_tail)
    if code not in ok_codes:
        label = error_label or os.path.basename(cmd[0])
        detail = "\n".join(list(err_tail)[-12:]).strip()
        raise ToolError(f"{label} başarısız oldu (kod {code}).\n{detail}".strip())
    return code, tail

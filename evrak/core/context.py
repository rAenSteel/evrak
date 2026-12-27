"""İşlerin ilerleme bildirmesi ve iptal edilebilmesi için bağlam nesnesi."""
from __future__ import annotations

import threading
from typing import Callable, Optional

from .errors import Cancelled

ProgressFn = Callable[[Optional[float], Optional[str]], None]


class JobContext:
    def __init__(self, on_progress: ProgressFn | None = None,
                 on_log: Callable[[str], None] | None = None):
        self._cancel = threading.Event()
        self._on_progress = on_progress
        self._on_log = on_log
        self.messages: list[str] = []

    # --- iptal ---
    def cancel(self) -> None:
        self._cancel.set()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def check(self) -> None:
        if self._cancel.is_set():
            raise Cancelled()

    # --- ilerleme / günlük ---
    def progress(self, fraction: float | None, message: str | None = None) -> None:
        """fraction: 0..1 arası ya da None (belirsiz)."""
        if fraction is not None:
            fraction = max(0.0, min(1.0, fraction))
        if self._on_progress:
            self._on_progress(fraction, message)

    def log(self, message: str) -> None:
        self.messages.append(message)
        if self._on_log:
            self._on_log(message)

    def sub(self, start: float, end: float) -> "SubContext":
        """Toplu işlerde ilerlemeyi [start, end] aralığına eşleyen alt bağlam."""
        return SubContext(self, start, end)


class SubContext(JobContext):
    def __init__(self, parent: JobContext, start: float, end: float):
        self._parent = parent
        self._start = start
        self._end = end
        self.messages = parent.messages

    def cancel(self) -> None:
        self._parent.cancel()

    @property
    def cancelled(self) -> bool:
        return self._parent.cancelled

    def check(self) -> None:
        self._parent.check()

    def progress(self, fraction, message=None) -> None:
        if fraction is None:
            self._parent.progress(None, message)
        else:
            f = max(0.0, min(1.0, fraction))
            self._parent.progress(self._start + (self._end - self._start) * f, message)

    def log(self, message: str) -> None:
        self._parent.log(message)

    def sub(self, start: float, end: float) -> "SubContext":
        span = self._end - self._start
        return SubContext(self._parent, self._start + span * start, self._start + span * end)

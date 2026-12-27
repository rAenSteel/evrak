"""pdf2docx'i ayrı süreçte çalıştırır: arayüz donmaz, iptal edilebilir, ilerleme bildirir.

Kullanım: python -m evrak.workers.pdf2docx_run girdi.pdf çıktı.docx
"""
import logging
import re
import sys


class _ProgressHandler(logging.Handler):
    pat = re.compile(r"\((\d+)/(\d+)\)")

    def emit(self, record):
        msg = record.getMessage()
        m = self.pat.search(msg)
        if m:
            # pdf2docx iki aşamada sayfa sayar: ayrıştırma (%0-50) ve oluşturma (%50-100)
            a, b = int(m.group(1)), int(m.group(2))
            stage = 0 if "Parsing" in self.phase else 1
            done = stage * b + a
            print(f"PROGRESS {done} {2 * b}", flush=True)
        if "Parsing pages" in msg:
            self.phase = "Parsing"
        elif "Creating pages" in msg:
            self.phase = "Creating"

    phase = "Parsing"


def main() -> int:
    src, dst = sys.argv[1], sys.argv[2]
    root = logging.getLogger()
    root.handlers[:] = [_ProgressHandler()]
    root.setLevel(logging.INFO)
    from pdf2docx import Converter

    cv = Converter(src)
    try:
        cv.convert(dst, multi_processing=False)
    finally:
        cv.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

import sys


def _run_internal_worker(argv: list[str]) -> int:
    kind = argv[0] if argv else ""
    rest = argv[1:]
    if kind == "pdf2docx":
        from evrak.workers.pdf2docx_run import main as worker_main
        sys.argv = ["pdf2docx_run", *rest]
        return worker_main()
    if kind == "ocrmypdf":
        import runpy
        sys.argv = ["ocrmypdf", *rest]
        try:
            runpy.run_module("ocrmypdf", run_name="__main__")
            return 0
        except SystemExit as e:
            return int(e.code) if isinstance(e.code, int) else (0 if e.code is None else 1)
    if kind == "seccomp-probe":
        import socket
        try:
            socket.socket(socket.AF_INET).close()
        except PermissionError:
            return 0
        return 1
    return 2


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--internal-worker":
        raise SystemExit(_run_internal_worker(sys.argv[2:]))
    from evrak.ui.app import main
    raise SystemExit(main())

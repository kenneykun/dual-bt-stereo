"""Entry point.

    run.py                     GUI
    run.py --autostart         GUI, bridge starts by itself
    run.py --devices           list output devices
    run.py --selftest          end-to-end audio test (writes cli.log)
"""
from __future__ import annotations

import sys

_LINES: list[str] = []


def _say(msg: str) -> None:
    _LINES.append(msg)
    try:
        if sys.stdout is not None:      # None under pythonw.exe / --windowed
            print(msg)
            sys.stdout.flush()
    except Exception:
        pass


def _write_log(name: str) -> None:
    try:
        from stereobridge.paths import data_dir
        (data_dir() / name).write_text("\n".join(_LINES), encoding="utf-8")
    except Exception:
        pass


def _fix_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None:
                stream.reconfigure(encoding="utf-8")
        except Exception:
            pass


def main() -> int:
    _fix_console()

    if "--devices" in sys.argv:
        from stereobridge import devices
        for d in devices.list_render_devices():
            tag = "BT" if d.is_bluetooth else (d.enumerator or "local")
            _say(f"[{tag:>5}] {d.name}")
            _say(f"        id={d.id}")
        _write_log("cli.log")
        return 0

    if "--selftest" in sys.argv:
        from stereobridge.selftest import run
        ok, _ = run(report=_say)
        _write_log("selftest.log")
        return 0 if ok else 2

    from stereobridge import gui
    return gui.run(autostart="--autostart" in sys.argv,
                   open_layout="--layout" in sys.argv,
                   open_wizard="--wizard" in sys.argv)


def _entry() -> int:
    try:
        return main()
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 0
    except BaseException:
        import traceback
        try:
            from stereobridge.paths import data_dir
            (data_dir() / "crash.log").write_text(traceback.format_exc(),
                                                  encoding="utf-8")
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(_entry())

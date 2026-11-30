"""End-to-end self test: capture -> two sinks -> real audio out.

Used both from the command line and from inside the frozen exe, where it
is the only way to prove the bundled numpy/scipy/soundcard/pycaw stack
actually works on this machine.
"""
from __future__ import annotations

import threading
import time
from typing import Callable, Iterable

import numpy as np

from . import devices
from .config import BridgeConfig, SinkConfig
from .engine import Bridge

SR = 48000


def _pick(devs, *needles):
    for d in devs:
        if d.is_bluetooth and all(n in d.name for n in needles):
            return d
    return None


def run(report: Callable[[str], None] | None = None,
        seconds: float = 8.0) -> tuple[bool, list[str]]:
    lines: list[str] = []

    def say(msg: str) -> None:
        lines.append(msg)
        if report is not None:
            report(msg)

    devs = devices.list_render_devices()
    say("active render endpoints:")
    for d in devs:
        kind = "BT " if d.is_bluetooth else ("USB" if d.is_usb else "   ")
        say(f"   {kind} {d.name}")

    # any endpoint can be a sink now; the tap just has to be a different one.
    usable = [d for d in devs if d.is_selectable]
    tap = next((d for d in devs if not d.is_selectable), None)
    if tap is None:
        local = [d for d in devs if not d.is_bluetooth and not d.is_usb]
        tap = local[0] if local else (devs[0] if devs else None)
    sinks = [d for d in usable if tap is None or d.id != tap.id]
    a = sinks[0] if len(sinks) > 0 else None
    b = sinks[1] if len(sinks) > 1 else None
    if not (tap and a and b):
        say("!! could not auto-pick tap / sink A / sink B "
            "(need one spare output plus two others)")
        return False, lines
    say(f"tap  : {tap.name}")
    say(f"sinkA: {a.name}")
    say(f"sinkB: {b.name}")

    cfg = BridgeConfig(
        tap_device_id=tap.id, tap_device_name=tap.name,
        sample_rate=SR, block_frames=480,
        capture_buffer_ms=200.0, sink_buffer_ms=300.0,
        sinks=[
            SinkConfig(device_id=a.id, device_name=a.name, source="left", gain_db=-3.0),
            SinkConfig(device_id=b.id, device_name=b.name, source="right"),
        ],
    )

    devices.set_mute(tap.id, True)
    bridge = Bridge(cfg)
    bridge.start()
    stop = threading.Event()

    def tone() -> None:
        devices.com_init()
        try:
            n = int(SR * (seconds + 4.0))
            t = np.arange(n) / SR
            x = (0.25 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32)
            stereo = np.column_stack([x, x * 0.6])
            with devices.open_player(tap.id, SR, 200.0) as p:
                p.play(np.zeros((SR // 10, 2), np.float32))
                for i in range(0, n, 960):
                    if stop.is_set():
                        break
                    p.play(stereo[i:i + 960])
        finally:
            devices.com_uninit()

    threading.Thread(target=tone, daemon=True).start()
    try:
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < seconds:
            time.sleep(1.0)
            st = bridge.stats()
            c = st["capture"]
            row = [f"t={time.perf_counter() - t0:4.1f}",
                   f"cap={'OK' if c['connected'] else '--'}",
                   f"in={c['peak']:.3f}"]
            for i, s in enumerate(st["sinks"]):
                row.append(f"S{i} {'OK' if s['connected'] else '--'} "
                           f"fill={s['fill_ms']:5.1f}ms {s['ratio_ppm']:+6.0f}ppm "
                           f"xrun={s['underruns']:3d} peak={s['peak']:.3f}")
            say("  ".join(row))
    finally:
        stop.set()
        bridge.stop()
        devices.set_mute(tap.id, False)

    st = bridge.stats()
    ok = True
    for i, s in enumerate(st["sinks"]):
        if not s["connected"]:
            say(f"  sink {i}: NOT CONNECTED ({s['error']})")
            ok = False
        if s["peak"] < 0.02:
            say(f"  sink {i}: no audio detected")
            ok = False
        if s["underruns"] > 20:
            say(f"  sink {i}: {s['underruns']} underruns")
            ok = False
    say("RESULT: " + ("PASS" if ok else "FAIL"))
    return ok, lines

"""Microphone-based latency measurement.

Instead of asking the user to tap, play the two channels alternately with a
known gap and record the result: the acoustic arrival difference minus the
scheduled gap *is* the latency difference.  Everything upstream of the
speakers (engine, buffers) is common to both sides and cancels out.

Two practical caveats, both learned on real hardware:

* a speakerphone's microphone runs echo cancellation, which suppresses the
  sound of *its own* speaker -- that side then has a much weaker onset, so
  the measurement leans on the other speaker.  It still works, but it is
  why the caller should sanity-check the spread;
* the microphone also hears the room.  Two metres of extra path is ~6 ms,
  which is small next to a 150-300 ms Bluetooth gap but not nothing.
"""
from __future__ import annotations

import statistics
import sys
import threading
import time

import numpy as np

from . import devices, testaudio

SR = 48000
GAP_S = 1.0            # scheduled gap between consecutive clicks
LEAD_S = 1.0           # silence before the first click
AMPLITUDE = 0.40
SEARCH_S = 0.45        # +/- window around each predicted click


def microphones() -> list[tuple[str, str]]:
    """[(id, name)] for every capture endpoint, excluding loopbacks."""
    import soundcard as sc
    out = []
    for m in sc.all_microphones(include_loopback=False):
        try:
            out.append((m.id, m.name))
        except Exception:
            continue
    return out


def _open_mic(mic_id: str):
    import soundcard as sc
    for m in sc.all_microphones(include_loopback=False):
        if m.id == mic_id:
            return m
    return sc.default_microphone()


def _track(reps: int) -> np.ndarray:
    """Stereo click track: left at even beats, right at odd beats."""
    click = testaudio.click() * AMPLITUDE
    total = int(SR * (LEAD_S + reps * 2 * GAP_S + 1.0))
    track = np.zeros((total, 2), dtype=np.float32)
    for k in range(reps * 2):
        start = int((LEAD_S + k * GAP_S) * SR)
        seg = click[: max(0, min(len(click), total - start))]
        if len(seg):
            track[start:start + len(seg), k % 2] += seg
    return track


def _onsets(x: np.ndarray, reps: int) -> list[int]:
    """Correlate with the click template, then search around the known grid."""
    hp = np.concatenate([[0.0], np.diff(x)])       # kill low-frequency rumble
    tmpl = testaudio.click()[: int(0.03 * SR)].astype(np.float32)
    tmpl = tmpl - tmpl.mean()
    tmpl /= (np.linalg.norm(tmpl) + 1e-9)
    corr = np.abs(np.convolve(hp, tmpl[::-1], mode="same"))

    lo, hi = int(0.3 * SR), min(len(corr), int(2.2 * SR))
    if hi <= lo:
        return []
    anchor = lo + int(np.argmax(corr[lo:hi]))
    found = [anchor]
    w = int(SEARCH_S * SR)
    for k in range(1, reps * 2):
        pred = anchor + int(k * GAP_S * SR)
        lo, hi = max(0, pred - w), min(len(corr), pred + w)
        if hi <= lo:
            return []
        found.append(lo + int(np.argmax(corr[lo:hi])))
    return found


def measure(tap_id: str, a_id: str, b_id: str, mic_id: str,
            reps: int = 5, attempts: int = 3) -> dict:
    """Return {'delta_ms', 'spread_ms', 'pairs', 'error'} -- delta>0 means B is late.

    Runs are cheap, so a noisy attempt is retried instead of being reported:
    a single blip (Windows sound, a door) otherwise ruins the number.
    """
    best = None
    for _ in range(max(1, attempts)):
        res = _measure_once(tap_id, a_id, b_id, mic_id, reps)
        if res.get("error"):
            best = best or res
            continue
        if best is None or res["spread_ms"] < best["spread_ms"]:
            best = res
        if res["spread_ms"] <= 20.0 and res["kept"] >= 3:
            return res
    return best or {"error": "measurement failed", "delta_ms": None, "pairs": 0}


def _measure_once(tap_id: str, a_id: str, b_id: str, mic_id: str,
                  reps: int) -> dict:
    if not (tap_id and a_id and b_id and mic_id):
        return {"error": "missing device", "delta_ms": None, "pairs": 0}
    if len({tap_id, a_id, b_id}) < 3:
        return {"error": "tap must differ from both speakers", "delta_ms": None, "pairs": 0}

    track = _track(reps)
    frames = len(track) + int(SR * 1.0)
    captured: dict = {}

    mic = _open_mic(mic_id)
    if mic is None:
        return {"error": "no microphone", "delta_ms": None, "pairs": 0}

    def record() -> None:
        with mic.recorder(samplerate=SR, channels=1) as rec:
            captured["data"] = rec.record(numframes=frames)

    th = threading.Thread(target=record, daemon=True)
    th.start()
    time.sleep(0.6)
    devices.com_init()
    try:
        devices.play_clip(tap_id, track)
    finally:
        devices.com_uninit()
    th.join(timeout=(frames / SR) + 5.0)

    data = captured.get("data")
    if data is None:
        return {"error": "recording failed", "delta_ms": None, "pairs": 0}

    x = np.asarray(data, dtype=np.float32).reshape(-1)
    if x.size < SR:
        return {"error": "recording too short", "delta_ms": None, "pairs": 0}

    onsets = _onsets(x, reps)
    if len(onsets) < 4:
        return {"error": "clicks not detected", "delta_ms": None, "pairs": 0}

    gaps = np.diff(np.array(onsets)) / SR
    deltas = [(gaps[i] - GAP_S) * 1000.0 for i in range(0, len(gaps) - 1, 2)]
    if not deltas:
        return {"error": "not enough clicks", "delta_ms": None, "pairs": 0}

    med = statistics.median(deltas)
    mad = statistics.median([abs(d - med) for d in deltas]) or 0.0
    kept = [d for d in deltas if abs(d - med) <= max(3 * mad, 25.0)]
    value = statistics.median(kept) if kept else med
    return {
        "delta_ms": float(round(value, 1)),
        "spread_ms": float(round(mad, 1)),
        "pairs": len(deltas),
        "kept": len(kept),
        "error": "",
    }


def apply(cfg, delta_ms: float) -> None:
    """Write a measured difference into the two sink delays (faster one waits)."""
    if delta_ms >= 0:
        cfg.sinks[0].delay_ms = 0.0
        cfg.sinks[1].delay_ms = float(min(delta_ms, 500.0))
    else:
        cfg.sinks[0].delay_ms = float(min(-delta_ms, 500.0))
        cfg.sinks[1].delay_ms = 0.0
    cfg.auto_delay = False

"""Per-burst pairing instead of a global correlation.

The earlier version cross-correlated the whole envelopes, which a single
spurious peak could drag anywhere.  Bursts are now paired one-to-one, the
median difference is the answer, and the fraction that agree is the
confidence -- both of which are meaningful numbers.
"""
import threading
import time

import numpy as np

from . import devices, testaudio

SR = 48000
GAP_S = 1.0
LEAD_S = 1.0
AMPLITUDE = 0.35
FREQ_A = 440.0          # A4 -- left channel marker
FREQ_B = 1480.0         # F#6 -- right marker (3.36:1, no harmonic overlap)
NOTE_S = 0.60           # note length
DEMOD_MS = 10.0
MAX_LAG_S = 0.60


_VIRTUAL_MIC = ("立体声混音", "stereo mix", "what u hear", "loopback",
                "wave out", "混音", "monitor of",
                "cable output", "vb-audio", "voicemeeter out", "virtual audio")


def _is_real_mic(name: str) -> bool:
    """Reject "stereo mix" style endpoints: they hear the digital stream,
    not the room, so they cannot measure acoustic latency at all."""
    low = name.lower()
    return not any(k.lower() in low for k in _VIRTUAL_MIC)


def microphones() -> list[tuple[str, str]]:
    import soundcard as sc
    out = []
    for m in sc.all_microphones(include_loopback=False):
        try:
            if not _is_real_mic(m.name):
                continue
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


def _burst(freq: float) -> np.ndarray:
    """A piano note rather than a bare sine -- calibration is heard repeatedly."""
    return testaudio.piano_note(freq, NOTE_S, SR, AMPLITUDE)


def _track(reps: int) -> np.ndarray:
    a, b = _burst(FREQ_A), _burst(FREQ_B)
    total = int(SR * (LEAD_S + reps * GAP_S + 1.0))
    out = np.zeros((total, 2), dtype=np.float32)
    for k in range(reps):
        start = int((LEAD_S + k * GAP_S) * SR)
        seg = min(len(a), total - start)
        out[start:start + seg, 0] += a[:seg]
        out[start:start + seg, 1] += b[:seg]
    return out


def _demod(x: np.ndarray, freq: float) -> np.ndarray:
    n = np.arange(x.size)
    mixed = x * np.exp(-2j * np.pi * freq * n / SR)
    k = max(1, int(SR * DEMOD_MS / 1000.0))
    return np.abs(np.convolve(mixed, np.ones(k) / k, mode="same"))


def _downsample(x: np.ndarray, n: int = 700) -> list[float]:
    """Peak-preserving downsample, so a short burst still shows up."""
    x = np.asarray(x, dtype=np.float32).reshape(-1)
    if x.size <= n:
        return [float(v) for v in x]
    k = x.size // n
    trimmed = x[: k * n].reshape(n, k)
    return [float(v) for v in trimmed.max(axis=1)]


def _burst_onsets(env: np.ndarray, reps: int) -> list[int]:
    """Rising edges above a fraction of the band's own peak."""
    if env.size == 0 or not np.isfinite(env).all():
        return []
    thr = env.max() * 0.45
    above = env > thr
    edges = np.flatnonzero(np.diff(above.astype(np.int8)) == 1)
    picked: list[int] = []
    for e in edges:
        if not picked or (e - picked[-1]) > int(0.4 * SR):
            picked.append(int(e))
    if len(picked) > reps:
        picked = picked[:reps]
    return picked


def measure(tap_id: str, a_id: str, b_id: str, mic_id: str,
            reps: int = 5, agreement_ms: float = 10.0) -> dict:
    """Measure, and only return a value two consecutive runs agree on."""
    runs: list[dict] = []
    for _ in range(3):
        res = _measure_once(tap_id, a_id, b_id, mic_id, reps)
        runs.append(res)
        good = [r for r in runs if not r.get("error")]
        if len(good) >= 2:
            values = sorted(r["delta_ms"] for r in good)
            if values[-1] - values[0] <= agreement_ms:
                return {
                    "delta_ms": float(round(float(np.median(values)), 1)),
                    "spread_ms": float(round(values[-1] - values[0], 1)),
                    "runs": len(good),
                    "confidence": float(min(r["confidence"] for r in good)),
                    "error": "",
                    "trace": good[-1].get("trace"),
                }
    good = [r for r in runs if not r.get("error")]
    if good and len(good) >= 2:
        return {"error": "unstable", "delta_ms": None,
                "values": [r["delta_ms"] for r in good],
                "trace": good[-1].get("trace")}
    # surface the most specific reason instead of a generic failure
    for r in runs:
        if r.get("error") and r["error"] != "":
            return r
    return good[0] if good else {"error": "measurement failed", "delta_ms": None}


def _measure_once(tap_id: str, a_id: str, b_id: str, mic_id: str,
                  reps: int) -> dict:
    if not (tap_id and a_id and b_id and mic_id):
        return {"error": "missing device", "delta_ms": None}
    if len({tap_id, a_id, b_id}) < 3:
        return {"error": "tap must differ from both speakers", "delta_ms": None}

    track = _track(reps)
    frames = len(track) + int(SR * 0.8)
    captured: dict = {}
    mic = _open_mic(mic_id)
    if mic is None:
        return {"error": "no microphone", "delta_ms": None}

    def record() -> None:
        with mic.recorder(samplerate=SR, channels=1) as rec:
            captured["data"] = rec.record(numframes=frames)

    th = threading.Thread(target=record, daemon=True)
    th.start()
    time.sleep(0.5)
    devices.com_init()
    try:
        devices.play_clip(tap_id, track)
    finally:
        devices.com_uninit()
    th.join(timeout=(frames / SR) + 5.0)

    data = captured.get("data")
    if data is None:
        return {"error": "recording failed", "delta_ms": None}
    x = np.asarray(data, dtype=np.float32).reshape(-1)
    if x.size < SR:
        return {"error": "recording too short", "delta_ms": None}

    env_a = _demod(x, FREQ_A)
    env_b = _demod(x, FREQ_B)
    loudest = max(env_a.max(), env_b.max())
    if loudest <= 0:
        return {"error": "silent", "delta_ms": None}
    ratio = min(env_a.max(), env_b.max()) / loudest
    if ratio < 0.15:
        # almost always a speakerphone mic: its echo cancellation removes
        # the sound of its own speaker, so that side never reaches the mic
        return {"error": "one_side_silent", "delta_ms": None,
                "ratio": round(float(ratio), 3)}

    on_a = _burst_onsets(env_a, reps)
    on_b = _burst_onsets(env_b, reps)

    trace = {
        "duration": x.size / SR,
        "raw": _downsample(np.abs(x)),
        "band_a": _downsample(env_a),
        "band_b": _downsample(env_b),
        "onsets_a": [o / SR for o in on_a],
        "onsets_b": [o / SR for o in on_b],
        "peak_a": float(env_a.max()),
        "peak_b": float(env_b.max()),
        "freq_a": FREQ_A,
        "freq_b": FREQ_B,
    }
    if len(on_a) < 2 or len(on_b) < 2:
        return {"error": "clicks not detected", "delta_ms": None, "trace": trace}

    n = min(len(on_a), len(on_b))
    diffs = np.array([(on_b[i] - on_a[i]) / SR * 1000.0 for i in range(n)])
    med = float(np.median(diffs))
    agree = float(np.mean(np.abs(diffs - med) < 30.0))
    if abs(med) > MAX_LAG_S * 1000:
        return {"error": "difference out of range", "delta_ms": None}
    return {"delta_ms": float(round(med, 1)), "confidence": round(agree, 2),
            "runs": 1, "error": "", "trace": trace}


def apply(cfg, delta_ms: float) -> None:
    if delta_ms >= 0:
        cfg.sinks[0].delay_ms = 0.0
        cfg.sinks[1].delay_ms = float(min(delta_ms, 500.0))
    else:
        cfg.sinks[0].delay_ms = float(min(-delta_ms, 500.0))
        cfg.sinks[1].delay_ms = 0.0
    cfg.auto_delay = False

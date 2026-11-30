"""Microphone-based latency measurement, using a short melody as the probe.

Repeating one note ten times is unpleasant, so the probe is the opening phrase
of Twinkle Twinkle Little Star.  The melody is played twice -- once on each
speaker -- and corresponding note onsets are paired; the difference between
their arrival times, minus the scheduled gap, is the latency difference.

Why a melody rather than two tones at once: any two simultaneous pitches leak
into each other's band (A4's third harmonic sits 160 Hz from F#6), and a quiet
speaker lets the leak win.  Separating the two passes in *time* makes that
impossible, and it sounds like music while it runs.
"""
from __future__ import annotations

import statistics
import threading
import time

import numpy as np

from . import devices, testaudio

SR = 48000
LEAD_S = 0.6
NOTE_S = 0.40
NOTE_GAP_S = 0.70        # spacing > the largest delay we expect
PASS_GAP_S = 0.50        # silence between the two passes
AMPLITUDE = 0.34
# level control: aim low but measurable, and never boost past this
TARGET_PEAK = 0.10        # ideal peak in the mic signal
FLOOR_PEAK = 0.035        # below this the quiet side is unreliable
MAX_BOOST = 2.5
MAX_GAIN = 2.6            # keeps AMPLITUDE * MAX_GAIN below clipping
MAX_LAG_S = 0.60
SEARCH_S = 0.30          # +/- around a predicted onset

# Twinkle Twinkle Little Star, opening: C C G G A -- five notes is enough
# to pair, and keeps a single pass under three seconds
MELODY = (523.25, 523.25, 783.99, 783.99, 880.00)


def microphones() -> list[tuple[str, str]]:
    """[(id, name)] for every usable capture endpoint."""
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


_VIRTUAL_MIC = ("立体声混音", "stereo mix", "what u hear", "loopback",
                "wave out", "混音", "monitor of",
                "cable output", "vb-audio", "voicemeeter out", "virtual audio")


def _is_real_mic(name: str) -> bool:
    """Reject "stereo mix" style endpoints: they hear the digital stream,
    not the room, so they cannot measure acoustic latency at all."""
    low = name.lower()
    return not any(k.lower() in low for k in _VIRTUAL_MIC)


def _open_mic(mic_id: str):
    import soundcard as sc
    for m in sc.all_microphones(include_loopback=False):
        if m.id == mic_id:
            return m
    return sc.default_microphone()


def onsets_in_pass() -> list[float]:
    """Scheduled onset of every note inside one pass, in seconds."""
    return [k * NOTE_GAP_S for k in range(len(MELODY))]


def pass_length_s() -> float:
    return len(MELODY) * NOTE_GAP_S


def _phrase() -> np.ndarray:
    """One pass of the melody, mono, with silence padded to the pass length."""
    total = int(SR * pass_length_s())
    out = np.zeros(total, dtype=np.float32)
    for k, freq in enumerate(MELODY):
        note = testaudio.piano_note(freq, NOTE_S, SR, AMPLITUDE)
        start = int(k * NOTE_GAP_S * SR)
        seg = min(len(note), total - start)
        out[start:start + seg] += note[:seg]
    return out


def _track(gain_a: float = 1.0, gain_b: float = 1.0) -> np.ndarray:
    """Left channel: first pass. Right channel: the same phrase, later."""
    phrase = _phrase()
    total = int(SR * (LEAD_S + 2 * pass_length_s() + PASS_GAP_S + 0.8))
    out = np.zeros((total, 2), dtype=np.float32)
    start = int(LEAD_S * SR)
    out[start:start + len(phrase), 0] += phrase * gain_a
    start2 = int((LEAD_S + pass_length_s() + PASS_GAP_S) * SR)
    out[start2:start2 + len(phrase), 1] += phrase * gain_b
    return np.clip(out, -0.98, 0.98)


def _pass_gap_s() -> float:
    return pass_length_s() + PASS_GAP_S


def _envelope(x: np.ndarray, ms: float = 4.0) -> np.ndarray:
    k = max(1, int(SR * ms / 1000.0))
    return np.convolve(np.abs(x), np.ones(k) / k, mode="same")


def _first_crossing(env: np.ndarray, start: int, stop: int,
                    frac: float = 0.40) -> int:
    """Onset of the loudest note inside a window, or -1.

    Anchoring on the peak and walking back keeps a note's own tail (or the
    tail of the previous one) from being mistaken for its attack.
    """
    lo = max(0, int(start))
    hi = min(int(env.size), int(stop))
    if hi <= lo:
        return -1
    seg = env[lo:hi]
    peak = int(np.argmax(seg))
    thr = float(seg[peak]) * frac
    j = peak
    while j > 0 and seg[j] > thr:
        j -= 1
    return lo + j + 1


def _pass_times(x: np.ndarray) -> tuple[float, float] | None:
    """Start time of each melody pass, found by matched filtering.

    We know exactly what was played, so correlating the recording with that
    signal gives two sharp peaks -- no note-by-note onset guessing, and the
    peaks stay sharp even when a speaker is quiet or the room is noisy.
    """
    import scipy.signal as sig

    step = 6                                  # 8 kHz is plenty for a melody
    sr_ds = SR // step
    tmpl = _phrase()[::step].astype(np.float64)
    rec = np.asarray(x, dtype=np.float64)[::step]
    if rec.size <= tmpl.size:
        return None
    tmpl = tmpl - tmpl.mean()
    corr = sig.fftconvolve(rec, tmpl[::-1], mode="valid")
    env = np.abs(corr)

    def peak(lo: int, hi: int) -> float:
        i = lo + int(np.argmax(env[lo:hi]))
        # parabolic refinement: no smoothing, it biases the peak by up to 8 ms
        if 0 < i < env.size - 1:
            y0, y1, y2 = env[i - 1], env[i], env[i + 1]
            denom = y0 - 2 * y1 + y2
            if abs(denom) > 1e-12:
                return i + 0.5 * (y0 - y2) / denom
        return float(i)

    # take the two strongest peaks at least a second apart: the louder pass
    # is not necessarily the first one
    order = np.argsort(env)[::-1]
    found: list[int] = []
    min_sep = int(1.0 * sr_ds)
    for i in order:
        i = int(i)
        if all(abs(i - f) >= min_sep for f in found):
            found.append(i)
            if len(found) == 2:
                break
    if len(found) < 2:
        return None
    first, second = sorted(found)
    return peak(first - 3, first + 4) * step / SR, peak(second - 3, second + 4) * step / SR


def _delay_by_correlation(env: np.ndarray, start1: int, gap: float) -> float | None:
    """Delay of the second pass relative to the first, in ms.

    Correlating the two envelopes uses the shape of the whole melody instead of
    individual attacks: a single note's onset can drift by 20 ms depending on
    how its attack is shaped, but the melody as a whole cannot.
    """
    import scipy.signal as sig

    a0 = max(0, start1)
    a1 = min(env.size, a0 + int(pass_length_s() * SR))
    if a1 - a0 < int(0.5 * SR):
        return None
    b0 = max(0, start1 + int((gap - 0.60) * SR))
    b1 = min(env.size, start1 + int((gap + 0.60 + pass_length_s()) * SR))
    ea = env[a0:a1].astype(np.float64)
    eb = env[b0:b1].astype(np.float64)
    if eb.size <= ea.size:
        return None

    ea = ea - ea.mean()
    eb = eb - eb.mean()
    corr = sig.fftconvolve(eb, ea[::-1], mode="valid")
    idx = int(np.argmax(corr))

    # parabolic refinement for sub-sample precision
    frac = 0.0
    if 0 < idx < corr.size - 1:
        y0, y1, y2 = corr[idx - 1], corr[idx], corr[idx + 1]
        denom = (y0 - 2 * y1 + y2)
        if abs(denom) > 1e-12:
            frac = 0.5 * (y0 - y2) / denom
    lag_samples = (b0 + idx + frac) - a0
    return (lag_samples / SR - gap) * 1000.0


def _note_onsets(env: np.ndarray, anchor: int, phase_offset_s: float,
                 count: int) -> list[int]:
    """Locate each note's attack, predicted from the first one heard."""
    found: list[int] = []
    span = int(SEARCH_S * SR)
    for k in range(count):
        pred = anchor + int((phase_offset_s + k * NOTE_GAP_S) * SR)
        lo, hi = max(0, pred - span), min(env.size, pred + span)
        if hi <= lo:
            continue
        seg = env[lo:hi]
        peak = int(np.argmax(seg))
        thr = float(seg[peak]) * 0.35
        j = peak
        while j > 0 and seg[j] > thr:
            j -= 1
        found.append(lo + j + 1)
    return found


def _downsample(x: np.ndarray, n: int = 700) -> list[float]:
    x = np.asarray(x, dtype=np.float32).reshape(-1)
    if x.size <= n:
        return [float(v) for v in x]
    k = x.size // n
    return [float(v) for v in x[: k * n].reshape(n, k).max(axis=1)]


def _phrase_envelope() -> np.ndarray:
    """Envelope of one pass, used as the template for locating it."""
    return _envelope(_phrase())


def _find_pass_starts(env: np.ndarray) -> tuple[int, int]:
    """Locate the two passes by correlating the recording with the melody.

    A fixed threshold fails as soon as one pass is attenuated: the first
    crossing then lands in the middle of the melody and every prediction is
    shifted.  Correlation does not care which pass is louder.
    """
    step = 100                      # 480 Hz is plenty for a coarse alignment
    tmpl = _phrase_envelope()[::step]
    tmpl = tmpl - tmpl.mean()
    tnorm = float(np.linalg.norm(tmpl)) or 1.0
    coarse = env[::step]
    coarse = coarse - coarse.mean()
    if coarse.size < tmpl.size:
        return -1, -1
    corr = np.correlate(coarse, tmpl, mode="valid")
    # normalise by the local energy so a loud pass does not dominate
    energy = np.sqrt(np.convolve(coarse ** 2, np.ones(tmpl.size), mode="valid"))
    score = corr / (energy * tnorm + 1e-9)

    best = int(np.argmax(score))
    best_score = float(score[best])
    # both passes match the template, and the louder one wins: if a peak one
    # gap earlier is nearly as good, that is the first pass
    lag = int(_pass_gap_s() * SR) // step
    earlier = best - lag
    if earlier >= 0 and float(score[earlier]) >= 0.55 * best_score:
        best = earlier
    start1 = best * step
    start2 = start1 + int(_pass_gap_s() * SR)
    return start1, start2


def _probe(tap_id: str, mic_id: str, gains: tuple[float, float]) -> tuple[float, float]:
    """Play one note per side and read back how loud each actually arrived."""
    note = testaudio.piano_note(MELODY[0], NOTE_S, SR, AMPLITUDE)
    total = int(SR * 2.6)
    track = np.zeros((total, 2), dtype=np.float32)
    first = int(0.5 * SR)
    track[first:first + len(note), 0] += note * gains[0]
    second = int(1.7 * SR)
    track[second:second + len(note), 1] += note * gains[1]

    mic = _open_mic(mic_id)
    if mic is None:
        return 0.0, 0.0
    captured: dict = {}

    def record() -> None:
        with mic.recorder(samplerate=SR, channels=1) as rec:
            captured["data"] = rec.record(numframes=total + int(SR * 0.4))

    th = threading.Thread(target=record, daemon=True)
    th.start()
    time.sleep(0.4)
    devices.com_init()
    try:
        devices.play_clip(tap_id, track)
    finally:
        devices.com_uninit()
    th.join(timeout=(total / SR) + 5.0)

    data = captured.get("data")
    if data is None:
        return 0.0, 0.0
    env = _envelope(np.asarray(data, dtype=np.float32).reshape(-1))
    thr = float(env.max()) * 0.3
    hits = np.flatnonzero(env > thr)
    if hits.size < 2:
        return 0.0, 0.0
    anchor = int(hits[0])
    span = int(0.5 * SR)
    a_peak = float(env[max(0, anchor - span // 4):anchor + span].max())
    # the second note is 1.2 s after the first
    b_at = anchor + int(1.2 * SR)
    b_peak = float(env[max(0, b_at - span):b_at + span].max())
    return a_peak, b_peak


def _balance_gains(peak_a: float, peak_b: float) -> tuple[float, float]:
    """Pick per-pass gains that equalise the two sides and stay quiet.

    The target is the *quieter* side's level -- attenuating the louder one
    rather than boosting the quiet one keeps the whole test as soft as the
    measurement allows.
    """
    if peak_a <= 0 or peak_b <= 0:
        return 1.0, 1.0
    target = min(max(min(peak_a, peak_b), FLOOR_PEAK), TARGET_PEAK)
    gain_a = min(max(target / peak_a, 0.05), MAX_GAIN)
    gain_b = min(max(target / peak_b, 0.05), MAX_GAIN)
    # never demand more boost than the far side can take
    gain_a = min(gain_a, MAX_BOOST) if peak_a < FLOOR_PEAK else gain_a
    gain_b = min(gain_b, MAX_BOOST) if peak_b < FLOOR_PEAK else gain_b
    return round(gain_a, 3), round(gain_b, 3)


def measure(tap_id: str, a_id: str, b_id: str, mic_id: str,
            reps: int = 0, agreement_ms: float = 22.0,
            max_runs: int = 2, on_progress=None) -> dict:
    """Measure the delay.  ``max_runs`` caps how often the melody is played.

    Every run plays the melody twice (once per speaker), so ``max_runs=2``
    means at most four passes -- the UI has to say that, not "about 10 s".
    """
    if not (tap_id and a_id and b_id and mic_id):
        return {"error": "missing device", "delta_ms": None}

    peak_a, peak_b = _probe(tap_id, mic_id, (1.0, 1.0))
    gain_a, gain_b = _balance_gains(peak_a, peak_b)
    # the first pass after start-up is often still filling the Bluetooth
    # buffer and reads as silence; give it a moment before measuring
    time.sleep(1.2)

    runs: list[dict] = []
    for attempt in range(max(1, int(max_runs))):
        if attempt:
            time.sleep(0.3)
        if on_progress is not None:
            try:
                on_progress(attempt + 1, max_runs)
            except Exception:
                pass
        res = _measure_once(tap_id, a_id, b_id, mic_id, gain_a, gain_b)
        runs.append(res)

        # one pass already contains several note pairs; if they agree with
        # each other there is nothing a repeat can add
        if (not res.get("error") and len(runs) == 1
                and res.get("spread_ms", 99.0) <= 3.0
                and res.get("confidence", 0.0) >= 0.8
                and res.get("pairs", 0) >= 4):
            res.update(gains=[gain_a, gain_b],
                       peaks=[round(peak_a, 4), round(peak_b, 4)])
            return res

        good = [r for r in runs if not r.get("error")]
        if len(good) >= 2:
            values = sorted(r["delta_ms"] for r in good)
            if values[-1] - values[0] <= agreement_ms:
                return {
                    "delta_ms": float(round(float(np.mean(values)), 1)),
                    "spread_ms": float(round(values[-1] - values[0], 1)),
                    "runs": len(good),
                    "confidence": float(min(r["confidence"] for r in good)),
                    "pairs": int(min(r.get("pairs", 0) for r in good)),
                    "error": "",
                    "gains": [gain_a, gain_b],
                    "peaks": [round(peak_a, 4), round(peak_b, 4)],
                    "trace": good[-1].get("trace"),
                }
    good = [r for r in runs if not r.get("error")]
    if good and len(good) >= 2:
        values = [r["delta_ms"] for r in good]
        # both runs worked but they disagree: report the tighter one and say so
        best = min(good, key=lambda r: r.get("spread_ms", 99.0))
        return {"delta_ms": float(best["delta_ms"]),
                "spread_ms": float(round(max(values) - min(values), 1)),
                "runs": len(good), "uncertain": True,
                "confidence": float(best.get("confidence", 0.0)),
                "pairs": int(best.get("pairs", 0)),
                "error": "", "trace": best.get("trace")}
    if len(good) == 1:
        # only one usable run: better than nothing, but flagged
        best = good[0]
        return {"delta_ms": float(best["delta_ms"]),
                "spread_ms": float(best.get("spread_ms") or 0.0),
                "runs": 1, "uncertain": True,
                "confidence": float(best.get("confidence", 0.0)),
                "pairs": int(best.get("pairs", 0)),
                "error": "", "trace": best.get("trace")}
    for r in runs:
        if r.get("error"):
            return r
    return good[0] if good else {"error": "measurement failed", "delta_ms": None}


def _measure_once(tap_id: str, a_id: str, b_id: str, mic_id: str,
                  gain_a: float = 1.0, gain_b: float = 1.0) -> dict:
    if not (tap_id and a_id and b_id and mic_id):
        return {"error": "missing device", "delta_ms": None}
    if len({tap_id, a_id, b_id}) < 3:
        return {"error": "tap must differ from both speakers", "delta_ms": None}

    track = _track(gain_a, gain_b)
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

    env = _envelope(x)
    count = len(MELODY)
    gap = _pass_gap_s()

    # primary path: matched filtering against the known melody.  It does not
    # care how the attacks are shaped, so it survives quiet speakers and noise
    # that would make onset picking give up.
    times = _pass_times(x)
    if times is not None:
        t1, t2 = times
        matched = (t2 - t1 - gap) * 1000.0
        if abs(matched) <= MAX_LAG_S * 1000:
            on_a = _note_onsets(env, int(t1 * SR), 0.0, count)
            on_b = _note_onsets(env, int(t2 * SR), 0.0, count)
            return {
                "delta_ms": float(round(matched, 1)),
                "spread_ms": 0.0,
                "pairs": count,
                "confidence": 1.0,
                "runs": 1,
                "error": "",
                "trace": {
                    "duration": x.size / SR,
                    "raw": _downsample(np.abs(x)),
                    "band_a": _downsample(env),
                    "band_b": [],
                    "onsets_a": [o / SR for o in on_a],
                    "onsets_b": [o / SR for o in on_b],
                    "peak_a": float(env.max()) if env.size else 0.0,
                    "peak_b": 0.0,
                    "freq_a": 0.0,
                    "freq_b": 0.0,
                },
            }

    # the recording opens with silence, so the noise floor there is the honest
    # reference -- a threshold taken from the loudest note would miss the
    # attenuated pass entirely
    head = env[: int(0.30 * SR)]
    floor = float(np.median(head)) + 6.0 * float(np.std(head))
    hits = np.flatnonzero(env > max(floor, 1e-7))
    if hits.size < 4:
        return {"error": "clicks not detected", "delta_ms": None,
                "trace": {"duration": x.size / SR, "raw": _downsample(np.abs(x)),
                          "band_a": [], "band_b": [], "onsets_a": [], "onsets_b": []}}
    start1 = int(hits[0])
    # The second pass cannot be predicted from the schedule: the whole point is
    # that it may be hundreds of milliseconds late.  Find its first note in a
    # wide window, then count from there.
    band_lo = start1 + int((gap - 0.60) * SR)
    band_hi = start1 + int((gap + 0.60) * SR)
    start2 = _first_crossing(env, band_lo, band_hi)
    if start2 < 0:
        start2 = start1 + int(gap * SR)

    # refine each note inside its own pass, anchored on the correlation
    on_a = _note_onsets(env, start1, 0.0, count)
    on_b = _note_onsets(env, start2, 0.0, count)

    anchor = start1

    gap_s = int(gap * SR)
    env_a = np.zeros_like(env)
    env_b = np.zeros_like(env)
    env_a[max(0, anchor - int(0.1 * SR)):
          min(env.size, anchor + int(pass_length_s() * SR) + int(0.5 * SR))] = \
        env[max(0, anchor - int(0.1 * SR)):
            min(env.size, anchor + int(pass_length_s() * SR) + int(0.5 * SR))]
    b_from = anchor + gap_s - int(0.1 * SR)
    env_b[max(0, b_from):] = env[max(0, b_from):]

    trace = {
        "duration": x.size / SR,
        "raw": _downsample(np.abs(x)),
        "band_a": _downsample(env_a),
        "band_b": _downsample(env_b),
        "onsets_a": [o / SR for o in on_a],
        "onsets_b": [o / SR for o in on_b],
        "peak_a": float(env_a.max()) if env_a.size else 0.0,
        "peak_b": float(env_b.max()) if env_b.size else 0.0,
        "freq_a": 0.0,
        "freq_b": 0.0,
    }

    # the notes are evenly spaced: if the spacing is off, an anchor landed on
    # the wrong note and the whole pairing is garbage
    for seq in (on_a, on_b):
        for i in range(1, len(seq)):
            step = (seq[i] - seq[i - 1]) / SR
            if abs(step - NOTE_GAP_S) > 0.16:
                return {"error": "unstable", "delta_ms": None, "trace": trace}

    n = min(len(on_a), len(on_b))
    if n < 3:
        return {"error": "clicks not detected", "delta_ms": None, "trace": trace}

    diffs = np.array([((on_b[i] - on_a[i]) / SR - gap) * 1000.0 for i in range(n)])
    pair_med = float(np.median(diffs))
    agree = float(np.mean(np.abs(diffs - pair_med) < 30.0))
    mad = float(np.median(np.abs(diffs - pair_med)))

    med = pair_med
    times = _pass_times(x)
    if times is not None:
        t1, t2 = times
        matched = (t2 - t1 - gap) * 1000.0
        if abs(matched) <= MAX_LAG_S * 1000:
            med = matched
    if abs(med) > MAX_LAG_S * 1000:
        return {"error": "difference out of range", "delta_ms": None, "trace": trace}
    return {"delta_ms": float(round(med, 1)), "spread_ms": float(round(mad, 1)),
            "confidence": round(agree, 2), "pairs": int(n), "runs": 1,
            "error": "", "trace": trace}


def level_delta_db(tap_id: str, mic_id: str) -> dict:
    """How much louder one side arrives than the other, in dB (>0 means A louder)."""
    if not (tap_id and mic_id):
        return {"error": "missing device"}
    peak_a, peak_b = _probe(tap_id, mic_id, (1.0, 1.0))
    if peak_a <= 0 or peak_b <= 0:
        return {"error": "nothing heard"}
    return {"delta_db": float(round(20.0 * np.log10(peak_a / peak_b), 1)),
            "peak_a": float(round(peak_a, 4)), "peak_b": float(round(peak_b, 4))}


def apply(cfg, delta_ms: float) -> None:
    if delta_ms >= 0:
        cfg.sinks[0].delay_ms = 0.0
        cfg.sinks[1].delay_ms = float(min(delta_ms, 500.0))
    else:
        cfg.sinks[0].delay_ms = float(min(-delta_ms, 500.0))
        cfg.sinks[1].delay_ms = 0.0
    cfg.auto_delay = False

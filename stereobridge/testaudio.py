"""Test audio, synthesised at runtime.

No bundled music file: shipping a real track would mean either a licence
or a few hundred KB in the repo, and a bare sine is genuinely unpleasant
to listen to twelve times in a row.  So the "test track" is an original
chord loop generated here -- Am / F / C / G, soft plucks, a sub bass and
a light hat -- which also doubles as a decent stereo image check.

If you would rather use your own material, drop a WAV next to the exe as
``test_music.wav`` and it will be picked up instead.
"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 48000

# (start seconds, chord tones in Hz)  -- Am F C G, two seconds each pass
PROGRESSION = [
    (0.0, [220.00, 261.63, 329.63]),   # A3  C4  E4   Am
    (0.6, [174.61, 220.00, 261.63]),   # F3  A3  C4   F
    (1.2, [261.63, 329.63, 392.00]),   # C4  E4  G4   C
    (1.8, [196.00, 246.94, 293.66]),   # G3  B3  D4   G
]
LOOP = 2.4


def _pluck(freq: float, dur: float, amp: float = 0.22, bright: float = 0.45):
    n = int(SR * dur)
    t = np.arange(n) / SR
    env = np.exp(-t * 7.0) * (1.0 - np.exp(-t * 900.0))   # fast attack, soft tail
    body = (np.sin(2 * np.pi * freq * t)
            + bright * 0.45 * np.sin(2 * np.pi * freq * 2 * t)
            + bright * 0.16 * np.sin(2 * np.pi * freq * 3 * t))
    return (amp * env * body).astype(np.float32)


def _bass(freq: float, dur: float, amp: float = 0.26):
    n = int(SR * dur)
    t = np.arange(n) / SR
    env = np.exp(-t * 3.2) * (1.0 - np.exp(-t * 400.0))
    return (amp * env * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def _hat(dur: float = 0.05, amp: float = 0.06, seed: int = 7):
    n = int(SR * dur)
    rng = np.random.default_rng(seed)
    t = np.arange(n) / SR
    noise = rng.standard_normal(n) * np.exp(-t * 90.0)
    # cheap high-pass: difference the noise
    hp = np.diff(noise, prepend=noise[0])
    return (amp * hp).astype(np.float32)


def music_clip(seconds: float = 4.8) -> np.ndarray:
    """Stereo musical loop, ``seconds`` long, already level-safe."""
    total = int(SR * seconds)
    left = np.zeros(total, dtype=np.float32)
    right = np.zeros(total, dtype=np.float32)

    step = 0.3                              # eighth notes
    idx = 0
    while idx * step < seconds:
        at = int(idx * step * SR)
        chord_at, tones = PROGRESSION[idx % len(PROGRESSION)]
        tone = tones[idx % len(tones)]
        note = _pluck(tone, 0.9)
        # alternate the arpeggio across the image so L/R is audibly different
        pan = 0.62 if idx % 2 == 0 else 0.38
        _mix(left, right, at, note, pan)
        idx += 1

    for bar, (chord_at, tones) in enumerate(PROGRESSION):
        at = int(chord_at * SR)
        _mix(left, right, at, _bass(tones[0] / 2.0, 1.4), 0.5)

    hat = _hat()
    for k in range(int(seconds / 0.3)):
        _mix(left, right, int(k * 0.3 * SR), hat, 0.5)

    peak = float(max(np.max(np.abs(left)), np.max(np.abs(right))))
    gain = 0.6 / peak if peak > 0 else 1.0
    return np.column_stack([left * gain, right * gain]).astype(np.float32)


def _mix(left: np.ndarray, right: np.ndarray, at: int, mono: np.ndarray,
         pan: float) -> None:
    if at >= len(left):
        return
    take = min(len(mono), len(left) - at)
    if take <= 0:
        return
    left[at:at + take] += mono[:take] * (1.0 - pan) * 2.0
    right[at:at + take] += mono[:take] * pan * 2.0


def piano_note(freq: float, dur: float = 0.6, sr: int = SR,
               amp: float = 0.35) -> np.ndarray:
    """Short synthesised piano note: fast attack, exponential decay, a few partials.

    Used by the latency calibration.  It has to stay pleasant to listen to
    ten times in a row, but it also has to keep its energy concentrated at
    the fundamental -- the measurement tells the two speakers apart by
    demodulating those two fundamentals.
    """
    n = max(64, int(sr * dur))
    tt = np.arange(n) / sr
    partials = ((1.0, 1.00), (2.0, 0.28), (3.0, 0.12), (4.0, 0.05), (5.0, 0.02))
    x = np.zeros(n, dtype=np.float64)
    for k, a in partials:
        if freq * k >= sr * 0.45:
            break
        x += a * np.sin(2 * np.pi * freq * k * tt)
    env = (1.0 - np.exp(-tt / 0.004)) * np.exp(-tt / (dur * 0.30))
    x *= env
    release = min(int(0.02 * sr), n)
    x[-release:] *= np.linspace(1.0, 0.0, release)
    peak = float(np.max(np.abs(x))) or 1.0
    return (x / peak * amp).astype(np.float32)


def click(sr: int = SR, ms: float = 45.0, amp: float = 0.5) -> np.ndarray:
    """Percussive tick for the metronome -- woodblock-ish, not a sine beep."""
    n = max(8, int(sr * ms / 1000.0))
    t = np.arange(n) / sr
    rng = np.random.default_rng(3)
    noise = rng.standard_normal(n) * np.exp(-t * 380.0)
    body = np.sin(2 * np.pi * 880.0 * t) * np.exp(-t * 60.0)
    x = (0.35 * noise + 0.75 * body) * amp
    fade = min(8, n)
    x[:fade] *= np.linspace(0.0, 1.0, fade)
    return x.astype(np.float32)


def render_click_track(beats: int, interval: float, sr: int = SR,
                       amp: float = 0.55, accent_first: bool = True,
                       lead_in: float = 0.0) -> np.ndarray:
    total = int(sr * (lead_in + interval * beats + 0.25))
    buf = np.zeros(total, dtype=np.float32)
    tick = click(sr, amp=amp)
    loud = click(sr, amp=amp * 1.35)
    for k in range(beats):
        at = int((lead_in + k * interval) * sr)
        sound = loud if (accent_first and k % 4 == 0) else tick
        take = min(len(sound), total - at)
        if take > 0:
            buf[at:at + take] += sound[:take]
    peak = float(np.max(np.abs(buf)))
    if peak > 0.85:
        buf *= 0.85 / peak
    return np.column_stack([buf, buf])


def load_wav(path: Path, sr: int = SR) -> np.ndarray | None:
    """Read a user-supplied WAV (any rate / channels) as stereo float32."""
    try:
        with wave.open(str(path), "rb") as w:
            ch = w.getnchannels()
            width = w.getsampwidth()
            rate = w.getframerate()
            raw = w.readframes(w.getnframes())
    except Exception:
        return None
    if width != 2 or rate <= 0:
        return None
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        data = data.reshape(-1, ch)[:, :2]
        if data.shape[1] == 1:
            data = np.repeat(data, 2, axis=1)
    else:
        data = np.repeat(data[:, None], 2, axis=1)
    if rate != sr:                          # cheap linear resample
        n = int(len(data) * sr / rate)
        idx = np.linspace(0, len(data) - 1, n)
        data = np.column_stack([np.interp(idx, np.arange(len(data)), data[:, c])
                                for c in (0, 1)]).astype(np.float32)
    return data


def test_music(sr: int = SR) -> np.ndarray:
    """User WAV if present, otherwise the built-in generated loop."""
    for name in ("test_music.wav", "test_music.WAV"):
        try:
            from .paths import resource
            for base in (resource("assets"), resource("."), resource("..")):
                p = base / name
                if p.exists():
                    clip = load_wav(p, sr)
                    if clip is not None and len(clip) > sr // 4:
                        return clip
        except Exception:
            pass
    return music_clip()

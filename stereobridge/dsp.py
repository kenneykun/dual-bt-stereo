"""DSP building blocks: EQ, delay, variable-rate resampler, soft clip.

Everything works on float32 arrays shaped (frames, channels).
"""
from __future__ import annotations

import numpy as np
from scipy import signal

SOURCES = ("left", "right", "mono", "stereo", "diff")
SOURCE_LABELS = {
    "left": "只取左声道",
    "right": "只取右声道",
    "mono": "混合成单声道",
    "stereo": "原样立体声",
    "diff": "左右差分 (消除人声)",
}


# --------------------------------------------------------------------------
# RBJ cookbook biquads
# --------------------------------------------------------------------------
def _peak(fs, f0, q, gain_db):
    a_ = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * np.pi * f0 / fs
    alpha = np.sin(w0) / (2.0 * q)
    cw = np.cos(w0)
    b = np.array([1 + alpha * a_, -2 * cw, 1 - alpha * a_])
    a = np.array([1 + alpha / a_, -2 * cw, 1 - alpha / a_])
    return b, a


def _shelf(fs, f0, gain_db, high: bool):
    a_ = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * np.pi * f0 / fs
    cw = np.cos(w0)
    sw = np.sin(w0)
    alpha = sw / 2.0 * np.sqrt(2.0)          # S = 1
    beta = 2.0 * np.sqrt(a_) * alpha
    if not high:
        b = np.array([a_ * ((a_ + 1) - (a_ - 1) * cw + beta),
                      2 * a_ * ((a_ - 1) - (a_ + 1) * cw),
                      a_ * ((a_ + 1) - (a_ - 1) * cw - beta)])
        a = np.array([(a_ + 1) + (a_ - 1) * cw + beta,
                      -2 * ((a_ - 1) + (a_ + 1) * cw),
                      (a_ + 1) + (a_ - 1) * cw - beta])
    else:
        b = np.array([a_ * ((a_ + 1) + (a_ - 1) * cw + beta),
                      -2 * a_ * ((a_ - 1) + (a_ + 1) * cw),
                      a_ * ((a_ + 1) + (a_ - 1) * cw - beta)])
        a = np.array([(a_ + 1) - (a_ - 1) * cw + beta,
                      2 * ((a_ - 1) - (a_ + 1) * cw),
                      (a_ + 1) - (a_ - 1) * cw - beta])
    return b, a


def _sos_of(b, a):
    return signal.tf2sos(b / a[0], a / a[0])


class Eq:
    """High-pass + 3 band EQ, implemented as an SOS cascade."""

    def __init__(self, channels: int, fs: int):
        self.nch = channels
        self.fs = fs
        self.sos = np.zeros((0, 6))
        self.zi = np.zeros((0, 2, channels))
        self._signature = None

    def update(self, hpf_hz=0.0, low_db=0.0, low_hz=120.0,
               mid_db=0.0, mid_hz=1000.0, mid_q=1.0,
               high_db=0.0, high_hz=6000.0) -> None:
        sig = (round(hpf_hz, 2), round(low_db, 2), round(low_hz, 2),
               round(mid_db, 2), round(mid_hz, 2), round(mid_q, 3),
               round(high_db, 2), round(high_hz, 2))
        if sig == self._signature:
            return
        self._signature = sig

        sections = []
        nyq = self.fs / 2.0
        if hpf_hz and hpf_hz > 15.0:
            sections.append(signal.butter(
                2, min(hpf_hz, nyq * 0.95), "highpass", fs=self.fs, output="sos"))
        if abs(low_db) > 0.05:
            sections.append(_sos_of(*_shelf(self.fs, min(low_hz, nyq * 0.9), low_db, False)))
        if abs(mid_db) > 0.05:
            sections.append(_sos_of(*_peak(self.fs, min(mid_hz, nyq * 0.9), mid_q, mid_db)))
        if abs(high_db) > 0.05:
            sections.append(_sos_of(*_shelf(self.fs, min(high_hz, nyq * 0.9), high_db, True)))

        self.sos = np.vstack(sections) if sections else np.zeros((0, 6))
        n = self.sos.shape[0]
        old = self.zi
        if old.shape[0] != n:
            new = np.zeros((n, 2, self.nch))
            if old.shape[0]:
                m = min(n, old.shape[0])
                new[:m] = old[:m]
            self.zi = new

    def process(self, x: np.ndarray) -> np.ndarray:
        if self.sos.shape[0] == 0:
            return x
        y, self.zi = signal.sosfilt(self.sos, x, axis=0, zi=self.zi)
        return y.astype(np.float32, copy=False)

    def reset(self) -> None:
        self.zi = np.zeros((self.sos.shape[0], 2, self.nch))


class Delay:
    """Fractional delay line with click-free parameter smoothing."""

    def __init__(self, channels: int, fs: int, max_ms: float = 1000.0):
        self.nch = channels
        self.fs = fs
        self.n = max(4, int(fs * max_ms / 1000.0) + 8)
        self.buf = np.zeros((self.n, channels), dtype=np.float32)
        self.w = 0
        self.cur = 0.0        # smoothed delay in ms
        self.target = 0.0

    def set_ms(self, ms: float) -> None:
        self.target = float(ms)

    def process(self, x: np.ndarray) -> np.ndarray:
        n = int(x.shape[0])
        w0 = self.w
        idx = (w0 + np.arange(n)) % self.n
        self.buf[idx] = x                     # always keep the line primed
        self.w = (w0 + n) % self.n

        if abs(self.cur - self.target) < 0.01 and self.cur < 1e-3:
            return x

        self.cur += (self.target - self.cur) * 0.15
        if abs(self.cur - self.target) < 0.01:
            self.cur = self.target
        d = float(np.clip(self.cur * self.fs / 1000.0, 0.0, self.n - 4))
        pos = (w0 + np.arange(n) - d) % self.n
        i0 = np.floor(pos).astype(np.int64)
        frac = (pos - i0)[:, None].astype(np.float32)
        i1 = (i0 + 1) % self.n
        out = self.buf[i0] * (1.0 - frac) + self.buf[i1] * frac
        return out.astype(np.float32, copy=False)


class VarRate:
    """Linear-interpolating resampler with a continuous fractional phase.

    Consumes exactly ``out_frames * ratio`` input frames per call, so the
    ratio is an exact consumption rate (used for clock drift correction).
    """

    def __init__(self, channels: int = 2):
        self.nch = channels
        self.buf = np.zeros((0, channels), dtype=np.float32)
        self.pos = 0.0

    def reset(self) -> None:
        self.buf = np.zeros((0, self.nch), dtype=np.float32)
        self.pos = 0.0

    @property
    def pending(self) -> float:
        return float(len(self.buf)) - self.pos

    def feed(self, x: np.ndarray) -> None:
        if len(x) == 0:
            return
        self.buf = np.concatenate((self.buf, x.astype(np.float32, copy=False)))

    def needed(self, out_frames: int, ratio: float) -> int:
        want = self.pos + out_frames * ratio + 2.0
        return max(0, int(np.ceil(want - len(self.buf))))

    def produce(self, out_frames: int, ratio: float):
        idx = self.pos + np.arange(out_frames, dtype=np.float64) * ratio
        last = idx[-1]
        if last + 1.0 > len(self.buf) - 1:
            return None
        i0 = np.floor(idx).astype(np.int64)
        frac = (idx - i0)[:, None].astype(np.float32)
        out = self.buf[i0] * (1.0 - frac) + self.buf[i0 + 1] * frac
        self.pos = last + ratio
        k = int(np.floor(self.pos))
        if k > 0:
            self.buf = self.buf[k:].copy()
            self.pos -= k
        return out.astype(np.float32, copy=False)


def route(x: np.ndarray, source: str) -> np.ndarray:
    """Turn an input block into a 2-channel block according to ``source``."""
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    if source == "left":
        return np.repeat(x[:, :1], 2, axis=1)
    if source == "right":
        return np.repeat(x[:, 1:2], 2, axis=1)
    if source == "mono":
        m = 0.5 * (x[:, :1] + x[:, 1:2])
        return np.repeat(m, 2, axis=1)
    if source == "diff":
        d = 0.5 * (x[:, :1] - x[:, 1:2])
        return np.repeat(d, 2, axis=1)
    return x


def db_to_gain(db: float) -> float:
    return float(10.0 ** (db / 20.0))


def soft_clip(x: np.ndarray, ceiling: float = 0.98) -> np.ndarray:
    peak = float(np.max(np.abs(x))) if x.size else 0.0
    if peak <= ceiling:
        return x
    return (np.tanh(x * (1.0 / max(peak, 1e-9)) * 1.5) / np.tanh(1.5) * ceiling
            ).astype(np.float32, copy=False)

"""Thread-safe ring buffer for float32 audio frames."""
from __future__ import annotations

import threading

import numpy as np


class RingBuffer:
    """Single-producer / single-consumer circular buffer of audio frames."""

    def __init__(self, channels: int = 2, capacity_frames: int = 96000):
        self._cap = int(capacity_frames)
        self._ch = int(channels)
        self._buf = np.zeros((self._cap, self._ch), dtype=np.float32)
        self._w = 0  # total frames written
        self._r = 0  # total frames read
        self._lock = threading.Lock()
        self.overflow_events = 0
        self.dropped_frames = 0

    @property
    def channels(self) -> int:
        return self._ch

    @property
    def capacity(self) -> int:
        return self._cap

    def clear(self) -> None:
        with self._lock:
            self._w = 0
            self._r = 0
            self.overflow_events = 0
            self.dropped_frames = 0

    @property
    def available(self) -> int:
        with self._lock:
            return self._w - self._r

    def write(self, x: np.ndarray) -> int:
        if x.ndim == 1:
            x = x[:, None]
        n = int(x.shape[0])
        if n == 0:
            return 0
        if x.shape[1] != self._ch:
            raise ValueError(f"expected {self._ch} channels, got {x.shape[1]}")
        x = np.ascontiguousarray(x, dtype=np.float32)
        if n > self._cap:  # keep the newest frames only
            x = x[-self._cap:]
            n = self._cap
        with self._lock:
            free = self._cap - (self._w - self._r)
            if n > free:  # overflow: drop the oldest audio
                drop = n - free
                self._r += drop
                self.overflow_events += 1
                self.dropped_frames += drop
            start = self._w % self._cap
            first = min(n, self._cap - start)
            self._buf[start:start + first] = x[:first]
            if n > first:
                self._buf[:n - first] = x[first:]
            self._w += n
        return n

    def read(self, n: int) -> np.ndarray:
        n = int(n)
        with self._lock:
            avail = self._w - self._r
            if n > avail:
                n = avail
            if n <= 0:
                return np.zeros((0, self._ch), dtype=np.float32)
            start = self._r % self._cap
            first = min(n, self._cap - start)
            if first == n:
                out = self._buf[start:start + n].copy()
            else:
                out = np.concatenate(
                    (self._buf[start:], self._buf[:n - first])
                ).copy()
            self._r += n
        return out

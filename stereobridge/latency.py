"""Tap-based latency estimation.

You cannot measure a Bluetooth speaker's delay without a reference, so we
use the only one available: a human tapping along to a metronome.  That
gives ``speaker latency + human bias``, not the speaker latency alone.

The bias is the point: it is a property of the *person*, not the speaker,
so it is very nearly identical in the two passes.  Subtracting the two
results cancels it and leaves the real inter-speaker difference — which
is exactly what needs compensating.
"""
from __future__ import annotations

import statistics
from .i18n import T

MIN_TAPS = 3
JITTER_FLOOR_MS = 45.0
MAX_DELAY_MS = 500.0    # highest per-sink delay the sliders expose


def estimate_offset(taps: list[float], t0: float | None,
                    interval: float = 0.6, beats: int = 8):
    """Return ``(mean_ms, stdev_ms, n)`` for taps against a beat grid.

    ``t0`` is the perf_counter anchor of the first beat; beat k lands at
    ``t0 + k * interval`` in *submission* time, so the mean offset is the
    end-to-end delay plus the tapper's own bias.
    """
    if t0 is None or len(taps) < MIN_TAPS:
        return None

    offsets: list[float] = []
    for t in taps:
        k = int(round((t - t0) / interval))
        if 0 <= k < beats:
            offsets.append((t - (t0 + k * interval)) * 1000.0)
    if len(offsets) < MIN_TAPS:
        return None

    med = statistics.median(offsets)
    mad = statistics.median([abs(o - med) for o in offsets]) or 1.0
    keep = [o for o in offsets if abs(o - med) <= max(JITTER_FLOOR_MS, 3.0 * mad)]
    if len(keep) < MIN_TAPS:
        return None
    return statistics.mean(keep), statistics.pstdev(keep), len(keep)


def alignment(offset_a: float, offset_b: float, threshold_ms: float = 5.0):
    """Turn two measured offsets into the delay pair that lines them up.

    Only the *faster* speaker is delayed; we can never advance the slow
    one.  Returns ``(delay_a_ms, delay_b_ms, verdict)``.

    Mixed transports make the gap much larger than two Bluetooth speakers
    would: USB is ~10-30 ms, Bluetooth 150-300 ms.  So the delay is clamped
    to what a sink actually accepts, and the verdict says so when the gap
    does not fit.
    """
    delta = offset_a - offset_b
    if abs(delta) < threshold_ms:
        return 0.0, 0.0, T("两只音箱延迟几乎一致，不需要补偿")
    if abs(delta) > MAX_DELAY_MS:
        side = "B" if delta > 0 else "A"
        overflow = abs(delta) - MAX_DELAY_MS
        msg = (f"{T('延迟差 ')}{abs(delta):.0f}{T(' ms 超出上限，只能补 ')}"
               f"{MAX_DELAY_MS:.0f} ms ({side}{T(' 仍差 ')}{overflow:.0f} ms)")
        if delta > 0:
            return 0.0, MAX_DELAY_MS, msg
        return MAX_DELAY_MS, 0.0, msg
    if delta > 0:                       # A is slower -> hold B back
        return 0.0, round(delta, 1), \
            f"{T('左 A 比右 B 慢 ')}{delta:.0f}{T(' ms → 把右 B 延后 ')}{delta:.0f}{T(' ms 对齐')}"
    return round(-delta, 1), 0.0, \
        f"{T('右 B 比左 A 慢 ')}{-delta:.0f}{T(' ms → 把左 A 延后 ')}{-delta:.0f}{T(' ms 对齐')}"

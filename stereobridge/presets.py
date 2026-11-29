"""One-click tone presets.

A preset is a complete EQ snapshot, not an additive tweak: applying it
resets every EQ field first, so switching between presets never stacks.
Volume (gain_db) is deliberately *not* part of a preset -- the main window
owns that, and letting presets move it would fight the volume sliders.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .config import SinkConfig

# every field a preset may touch, with its neutral value
NEUTRAL: dict[str, float] = {
    "hpf_hz": 0.0,
    "low_db": 0.0,
    "low_hz": 120.0,
    "mid_db": 0.0,
    "mid_hz": 1000.0,
    "mid_q": 1.0,
    "high_db": 0.0,
    "high_hz": 6000.0,
}


@dataclass(frozen=True)
class Preset:
    key: str
    name: str
    hint: str
    eq: dict = field(default_factory=dict)

    @property
    def full_eq(self) -> dict:
        out = dict(NEUTRAL)
        out.update(self.eq)
        return out


PRESETS: list[Preset] = [
    Preset("flat", "原声", "不做任何修饰，忠实还原"),
    Preset("bass", "低音", "低频 +6 dB，鼓点更有下潜", {
        "low_db": 6.0, "low_hz": 100.0, "high_db": 0.5,
    }),
    Preset("vocal", "人声", "中频 +5 dB，人声更靠前", {
        "mid_db": 5.0, "mid_hz": 1600.0, "mid_q": 1.2,
        "low_db": -2.0, "high_db": 1.5,
    }),
    Preset("treble", "高音", "高频 +6 dB，更通透", {
        "high_db": 6.0, "high_hz": 6500.0, "low_db": -1.0,
    }),
    Preset("clear", "清晰", "提亮临场感，压掉浑浊的中低频", {
        "mid_db": 2.5, "mid_hz": 3000.0, "mid_q": 0.9,
        "low_db": -2.5, "high_db": 3.0,
    }),
    Preset("night", "夜间", "收低频、降高频，不扰邻", {
        "low_db": -6.0, "high_db": -3.0, "hpf_hz": 90.0,
    }),
]

BY_KEY = {p.key: p for p in PRESETS}
CUSTOM = "custom"


def apply(sink: SinkConfig, key: str) -> None:
    """Write a preset into a sink config (no-op for unknown keys)."""
    preset = BY_KEY.get(key)
    if preset is None:
        return
    for name, value in preset.full_eq.items():
        setattr(sink, name, value)
    sink.preset = key


def match(sink: SinkConfig) -> str:
    """Which preset currently describes this sink (or 'custom')."""
    for preset in PRESETS:
        if all(abs(getattr(sink, k) - v) < 1e-6 for k, v in preset.full_eq.items()):
            return preset.key
    return CUSTOM


def name_of(key: str) -> str:
    if key == CUSTOM:
        return "自定义"
    p = BY_KEY.get(key)
    return p.name if p else "自定义"

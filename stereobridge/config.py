"""Configuration objects + JSON persistence."""
from __future__ import annotations

import dataclasses
import json
from dataclasses import dataclass, field
from pathlib import Path

from .paths import data_dir

CONFIG_DIR = data_dir()


@dataclass
class SinkConfig:
    device_id: str = ""
    device_name: str = ""
    enabled: bool = True
    source: str = "left"          # left | right | mono | stereo | diff
    gain_db: float = 0.0
    delay_ms: float = 0.0
    invert: bool = False
    mute: bool = False
    trim_db: float = 0.0          # distance compensation, not user volume
    hpf_hz: float = 0.0
    low_db: float = 0.0
    low_hz: float = 120.0
    mid_db: float = 0.0
    mid_hz: float = 1000.0
    mid_q: float = 1.0
    high_db: float = 0.0
    high_hz: float = 6000.0
    target_ms: float = 120.0
    preset: str = "flat"
    # -- spatial layout --------------------------------------------------
    x: float = 0.5                # metres from the left wall
    y: float = 3.0                # metres from the back wall
    role: str = "left"            # left right center surround_l surround_r full
    use_matrix: bool = False      # when True the sink uses mix_l/mix_r
    mix_l: float = 1.0
    mix_r: float = 0.0


@dataclass
class BridgeConfig:
    tap_device_id: str = ""
    tap_device_name: str = ""
    tap_mute: bool = True
    volume_pct: int = 100        # app-side volume, 0-100
    tap_volume_lock: bool = True   # volume is the user's now, not pinned
    tap_trim_db: float = 0.0      # measured loopback gain, compensated in software
    setup_complete: bool = False  # first-run wizard finished
    minimize_to_tray: bool = True
    sample_rate: int = 48000
    block_frames: int = 480
    capture_buffer_ms: float = 200.0
    sink_buffer_ms: float = 300.0
    max_drift_pct: float = 0.6
    restore_default_on_stop: bool = True
    previous_default_id: str = ""
    # -- spatial layout --------------------------------------------------
    mode: str = "stereo"          # stereo | party | surround | spatial
    room_w: float = 4.0
    room_h: float = 3.5
    listen_x: float = 2.0
    listen_y: float = 1.2
    auto_delay: bool = False
    auto_level: bool = False
    source_angle: float = 0.0     # virtual source azimuth (spatial mode)
    orbit: bool = False           # let the source rotate
    visual_delay_ms: float = 0.0
    language: str = "auto"   # auto | zh | en  # lane delay, so the dot matches what you hear
    sinks: list[SinkConfig] = field(
        default_factory=lambda: [
            SinkConfig(source="left", role="left", x=0.8, y=0.6),
            SinkConfig(source="right", role="right", x=3.2, y=0.6),
        ]
    )

    # -- serialisation ----------------------------------------------------
    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "BridgeConfig":
        cfg = cls()
        for f in dataclasses.fields(cls):
            if f.name == "sinks":
                continue
            if f.name in data:
                setattr(cfg, f.name, data[f.name])
        sinks = []
        for raw in data.get("sinks", []):
            s = SinkConfig()
            for f in dataclasses.fields(SinkConfig):
                if f.name in raw:
                    setattr(s, f.name, raw[f.name])
            sinks.append(s)
        while len(sinks) < 2:
            sinks.append(SinkConfig(source="left" if not sinks else "right"))
        cfg.sinks = sinks[:8]

        # Old configs saved every speaker at the same spot (they all shared
        # one default) -> spread them along the front wall.
        if len(cfg.sinks) >= 2:
            spots = {(round(s.x, 3), round(s.y, 3)) for s in cfg.sinks}
            if len(spots) == 1:
                n = len(cfg.sinks)
                span = max(0.4, cfg.room_w - 1.4)
                for i, s in enumerate(cfg.sinks):
                    s.x = round(0.7 + i * span / max(1, n - 1), 2)
                    s.y = 0.6
        return cfg


def config_path() -> Path:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    return CONFIG_DIR / "last.json"

def load() -> BridgeConfig:
    p = config_path()
    if p.exists():
        try:
            return BridgeConfig.from_dict(json.loads(p.read_text("utf-8")))
        except Exception:
            pass
    return BridgeConfig()


def save(cfg: BridgeConfig) -> Path:
    p = config_path()
    p.write_text(json.dumps(cfg.to_dict(), ensure_ascii=False, indent=2), "utf-8")
    return p


def save_named(cfg: BridgeConfig, name: str) -> Path:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    safe = "".join(c for c in name if c not in '\\/:*?"<>|').strip() or "profile"
    p = CONFIG_DIR / f"{safe}.json"
    p.write_text(json.dumps(cfg.to_dict(), ensure_ascii=False, indent=2), "utf-8")
    return p


def list_profiles() -> list[str]:
    if not CONFIG_DIR.exists():
        return []
    return sorted(p.stem for p in CONFIG_DIR.glob("*.json") if p.name != "last.json")


def load_named(name: str) -> BridgeConfig | None:
    p = CONFIG_DIR / f"{name}.json"
    if not p.exists():
        return None
    try:
        return BridgeConfig.from_dict(json.loads(p.read_text("utf-8")))
    except Exception:
        return None

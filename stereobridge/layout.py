"""Room layout: where each speaker sits, and therefore what it should play.

Coordinates are metres.  x runs left -> right, y runs front (0, the wall
with the screen) -> back (room_h, where the listener sits).  Azimuth is
measured at the listener: 0 deg = straight ahead, positive = to the right.
"""
from __future__ import annotations

import math

from .config import BridgeConfig, SinkConfig

SPEED_OF_SOUND = 343.0

MODES: dict[str, str] = {
    "stereo": "左右分声道",
    "party": "全屋同播",
    "surround": "环绕矩阵",
    "spatial": "空间定位",
}

ROLES: dict[str, str] = {
    "left": "左前",
    "right": "右前",
    "center": "中置",
    "surround_l": "左后",
    "surround_r": "右后",
    "full": "全频",
}

# (mix_l, mix_r) for the matrix decoder
ROLE_MATRIX: dict[str, tuple[float, float]] = {
    "left": (1.0, 0.0),
    "right": (0.0, 1.0),
    "center": (0.7071, 0.7071),
    "surround_l": (0.5, -0.5),     # L-R difference = everything not in the centre
    "surround_r": (0.5, -0.5),
    "full": (0.7071, 0.7071),
}

MAX_DELAY_MS = 500.0


def distance(cfg: BridgeConfig, sink: SinkConfig) -> float:
    dx = sink.x - cfg.listen_x
    dy = sink.y - cfg.listen_y
    return max(0.05, math.hypot(dx, dy))


def azimuth(cfg: BridgeConfig, sink: SinkConfig) -> float:
    """Degrees: 0 = straight in front of the listener, +90 = hard right."""
    dx = sink.x - cfg.listen_x
    dy = sink.y - cfg.listen_y        # negative when the speaker is in front
    return math.degrees(math.atan2(dx, -dy))


def auto_delays(cfg: BridgeConfig) -> list[float]:
    """Extra delay per speaker so every wavefront reaches the listener together.

    The farthest speaker fires first (0 ms) and the nearest one is held
    back by the time difference.  We can only add delay, never advance.
    """
    ds = [distance(cfg, s) for s in cfg.sinks]
    if not ds:
        return []
    far = max(ds)
    return [min(MAX_DELAY_MS, max(0.0, (far - d) / SPEED_OF_SOUND * 1000.0))
            for d in ds]


def auto_levels(cfg: BridgeConfig) -> list[float]:
    """Distance compensation in dB: the far speakers get a lift."""
    ds = [distance(cfg, s) for s in cfg.sinks]
    if not ds:
        return []
    near = min(ds)
    out = []
    for d in ds:
        db = 20.0 * math.log10(max(d, 0.05) / near)
        out.append(round(max(-12.0, min(12.0, db)), 1))
    return out


def pan_gains(angle_deg: float, speaker_angles: list[float],
              channel: int = 1) -> list[float]:
    """Equal-power cosine panning of one virtual source over all speakers.

    Weights are cos^2 of the angular distance, then normalised to unit
    *power* (sum of squares = 1).  Normalising amplitude instead would
    dip 3 dB whenever the source sits between two speakers.
    """
    if not speaker_angles:
        return []
    w = []
    for a in speaker_angles:
        c = math.cos(math.radians(angle_deg - a))
        w.append(max(0.0, c) ** 2)
    norm = math.sqrt(sum(x * x for x in w))
    if norm <= 1e-9:
        # source sits between two speakers with no overlap -> nearest wins
        best = min(range(len(speaker_angles)),
                   key=lambda i: abs(angle_deg - speaker_angles[i]))
        w = [0.0] * len(speaker_angles)
        w[best] = 1.0
        norm = 1.0
    return [x / norm for x in w]


def apply(cfg: BridgeConfig) -> None:
    """Rewrite every sink's mix/delay/trim from the current mode + layout."""
    sinks = cfg.sinks
    if not sinks:
        return

    angles = [azimuth(cfg, s) for s in sinks]

    if cfg.mode == "party":
        for s in sinks:
            s.use_matrix = False
            s.source = "stereo"

    elif cfg.mode == "stereo":
        for i, s in enumerate(sinks):
            s.use_matrix = True
            if i == 0:
                s.mix_l, s.mix_r = 1.0, 0.0
            elif i == 1:
                s.mix_l, s.mix_r = 0.0, 1.0
            else:
                s.mix_l = s.mix_r = 0.0          # spare speakers stay silent

    elif cfg.mode == "surround":
        for s in sinks:
            s.use_matrix = True
            s.mix_l, s.mix_r = ROLE_MATRIX.get(s.role, ROLE_MATRIX["full"])

    elif cfg.mode == "spatial":
        wl = pan_gains(cfg.source_angle - 30.0, angles)
        wr = pan_gains(cfg.source_angle + 30.0, angles)
        for i, s in enumerate(sinks):
            s.use_matrix = True
            s.mix_l, s.mix_r = round(wl[i], 4), round(wr[i], 4)

    if cfg.auto_delay:
        for s, d in zip(sinks, auto_delays(cfg)):
            s.delay_ms = round(d, 1)
    if cfg.auto_level:
        for s, g in zip(sinks, auto_levels(cfg)):
            s.trim_db = g


def add_sink(cfg: BridgeConfig) -> SinkConfig:
    """Add a speaker at a sensible empty spot near the front wall."""
    n = len(cfg.sinks)
    s = SinkConfig(x=min(cfg.room_w - 0.3, 0.4 + 0.8 * n), y=0.6,
                   role="full", preset="flat")
    cfg.sinks.append(s)
    return s

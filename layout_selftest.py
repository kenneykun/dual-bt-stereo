"""Room-layout maths, no audio devices involved.

    python layout_selftest.py
"""
from __future__ import annotations

import math
import sys

sys.stdout.reconfigure(encoding="utf-8")

from stereobridge import layout
from stereobridge.config import BridgeConfig, SinkConfig

ok = True


def check(name: str, cond: bool, detail: str = "") -> None:
    global ok
    ok = ok and bool(cond)
    print(f"{'PASS' if cond else 'FAIL'}  {name} {detail}")


def room() -> BridgeConfig:
    return BridgeConfig(room_w=4.0, room_h=3.5, listen_x=2.0, listen_y=2.6)


# --- azimuth ---------------------------------------------------------
c = room()
fl = SinkConfig(x=0.5, y=0.5)          # front-left
fr = SinkConfig(x=3.5, y=0.5)          # front-right
back = SinkConfig(x=2.0, y=3.4)        # directly behind
check("front-left azimuth < 0", layout.azimuth(c, fl) < -20,
      f"({layout.azimuth(c, fl):.1f} deg)")
check("front-right azimuth > 0", layout.azimuth(c, fr) > 20,
      f"({layout.azimuth(c, fr):.1f} deg)")
check("behind ~ 180", abs(abs(layout.azimuth(c, back)) - 180) < 25,
      f"({layout.azimuth(c, back):.1f} deg)")

# --- distance + delay -------------------------------------------------
c = room()
c.sinks = [SinkConfig(x=2.0, y=1.6),      # 1.0 m in front
           SinkConfig(x=2.0, y=4.6)]      # 2.0 m behind  (room_h ignored here)
ds = layout.auto_delays(c)
check("nearest speaker gets the most delay", ds[0] > ds[1] and ds[1] == 0.0,
      f"({ds[0]:.2f} ms / {ds[1]:.2f} ms)")
check("delay matches 1 m / 343 m/s", abs(ds[0] - 1000.0 / layout.SPEED_OF_SOUND) < 0.2,
      f"({ds[0]:.2f} ms, expect {1000 / layout.SPEED_OF_SOUND:.2f})")

# --- level compensation ----------------------------------------------
lv = layout.auto_levels(c)
check("far speaker is lifted ~ +6 dB", 5.0 < lv[1] < 7.0, f"({lv[1]:+.1f} dB)")
check("near speaker unchanged", abs(lv[0]) < 0.01, f"({lv[0]:+.1f} dB)")

# --- panning ----------------------------------------------------------
angles = [-90.0, 0.0, 90.0]
g = layout.pan_gains(0.0, angles)
check("centre source lands on the centre speaker", g[1] > 0.9, f"({g[1]:.2f})")
g = layout.pan_gains(90.0, angles)
check("hard-right source lands right", g[2] > 0.9, f"({g[2]:.2f})")
g = layout.pan_gains(-90.0, angles)
check("hard-left source lands left", g[0] > 0.9, f"({g[0]:.2f})")
g = layout.pan_gains(60.0, angles)
check("between speakers keeps unit power", abs(sum(x * x for x in g) - 1.0) < 1e-6,
      f"(power {sum(x * x for x in g):.3f})")
check("between speakers favours the nearer one", g[2] > g[1] > 0.0,
      f"({g[1]:.2f} / {g[2]:.2f})")

# --- mode application -------------------------------------------------
c = room()
c.sinks = [SinkConfig(role="left", x=0.5, y=0.5),
           SinkConfig(role="right", x=3.5, y=0.5),
           SinkConfig(role="center", x=2.0, y=0.5),
           SinkConfig(role="surround_l", x=0.5, y=3.0),
           SinkConfig(role="surround_r", x=3.5, y=3.0)]

c.mode = "stereo"
layout.apply(c)
check("stereo: sink0 = L only", (c.sinks[0].mix_l, c.sinks[0].mix_r) == (1.0, 0.0))
check("stereo: sink1 = R only", (c.sinks[1].mix_l, c.sinks[1].mix_r) == (0.0, 1.0))
check("stereo: extra speakers silent",
      c.sinks[2].mix_l == 0.0 and c.sinks[2].mix_r == 0.0)

c.mode = "surround"
layout.apply(c)
check("surround: centre is L+R", abs(c.sinks[2].mix_l - 0.7071) < 1e-3)
check("surround: rear is L-R", abs(c.sinks[3].mix_l - 0.5) < 1e-6
      and abs(c.sinks[3].mix_r + 0.5) < 1e-6)

c.mode = "party"
layout.apply(c)
check("party: everyone full stereo",
      all(not s.use_matrix and s.source == "stereo" for s in c.sinks))

c.mode = "spatial"
c.source_angle = 0.0
layout.apply(c)
front_energy = c.sinks[2].mix_l + c.sinks[2].mix_r
check("spatial: source in front favours the centre speaker",
      front_energy > c.sinks[0].mix_l + c.sinks[0].mix_r,
      f"(centre {front_energy:.2f} vs left {c.sinks[0].mix_l + c.sinks[0].mix_r:.2f})")

c.source_angle = 90.0
layout.apply(c)
check("spatial: rotating right favours the right speaker",
      (c.sinks[1].mix_l + c.sinks[1].mix_r) > (c.sinks[0].mix_l + c.sinks[0].mix_r))

# --- every mode keeps energy sane ------------------------------------
for mode in layout.MODES:
    c.mode = mode
    layout.apply(c)
    for s in c.sinks:
        e = math.hypot(s.mix_l, s.mix_r) if s.use_matrix else 1.0
        assert e <= 1.5, (mode, s.mix_l, s.mix_r)
check("all modes stay within sane gain", True)

print("\nRESULT:", "ALL PASS" if ok else "FAILURES ABOVE")
raise SystemExit(0 if ok else 1)

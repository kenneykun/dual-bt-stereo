"""Quick DSP sanity checks (no audio devices involved).

    python dsp_selftest.py
"""
from __future__ import annotations

import sys

import numpy as np

sys.stdout.reconfigure(encoding="utf-8")

from stereobridge.dsp import Delay, Eq, VarRate, route

SR = 48000
ok = True


def check(name: str, cond: bool, detail: str = "") -> None:
    global ok
    ok = ok and cond
    print(f"{'PASS' if cond else 'FAIL'}  {name} {detail}")


# 1) VarRate at ratio 1.0 is transparent -------------------------------
rng = np.random.default_rng(0)
sig = (rng.standard_normal((4800 + 8, 2)) * 0.2).astype(np.float32)
vr = VarRate(2)
vr.feed(sig)
blocks = []
for _ in range(10):
    b = vr.produce(480, 1.0)
    if b is None:
        break
    blocks.append(b)
out = np.vstack(blocks)
err = float(np.abs(out - sig[:len(out)]).max())
check("VarRate ratio=1.0 is transparent", len(out) == 4800 and err < 1e-6,
      f"(max err {err:.2e})")

# 2) ratio > 1 consumes proportionally more input ---------------------
sig2 = (rng.standard_normal((7000, 2)) * 0.2).astype(np.float32)
vr = VarRate(2)
fed = 0
produced = 0
while produced < 4800:
    need = vr.needed(480, 1.005)
    if need:
        chunk = sig2[fed:fed + need]
        if len(chunk) < need:
            break
        vr.feed(chunk)
        fed += need
    if vr.produce(480, 1.005) is None:
        break
    produced += 480
expect = 4800 * 1.005
check("ratio 1.005 consumes ~0.5% extra input", abs(fed - expect) <= 8,
      f"(consumed {fed}, expected ~{expect:.0f})")

# 3) Delay by 100 ms shifts an impulse by 4800 frames ------------------
d = Delay(2, SR, 500.0)
d.set_ms(100.0)
d.cur = 100.0
imp = np.zeros((SR, 2), dtype=np.float32)
imp[100, :] = 1.0
y = np.vstack([d.process(imp[i:i + 480]) for i in range(0, SR, 480)])
peak = int(np.argmax(np.abs(y[:, 0])))
check("Delay 100 ms == 4800 frames", peak == 100 + 4800, f"(peak at {peak})")

# 4) High-pass removes DC, keeps 1 kHz ---------------------------------
n = 24000
t = np.arange(n) / SR
dc = np.ones((n, 2), dtype=np.float32)
tone = np.column_stack([np.sin(2 * np.pi * 1000 * t)] * 2).astype(np.float32)


def run_eq(x):
    eq = Eq(2, SR)
    eq.update(hpf_hz=200.0)
    return np.vstack([eq.process(x[i:i + 480]) for i in range(0, n, 480)])


dc_rms = float(np.sqrt((run_eq(dc)[-4800:] ** 2).mean()))
tone_rms = float(np.sqrt((run_eq(tone)[-4800:] ** 2).mean()))
check("HPF 200 Hz kills DC", dc_rms < 1e-3, f"(rms {dc_rms:.2e})")
check("HPF 200 Hz keeps 1 kHz", tone_rms > 0.6, f"(rms {tone_rms:.2f})")

# 5) EQ gain actually applied ------------------------------------------
eq = Eq(2, SR)
eq.update(mid_db=+6.0, mid_hz=1000.0, mid_q=1.0)
boosted = np.vstack([eq.process(tone[i:i + 480]) for i in range(0, n, 480)])
ratio = float(np.sqrt((boosted[-4800:] ** 2).mean()) / np.sqrt((tone[-4800:] ** 2).mean()))
check("+6 dB peaking ~ x2 at 1 kHz", 1.85 < ratio < 2.15, f"(x{ratio:.2f})")

# 6) routing ------------------------------------------------------------
x = np.column_stack([np.ones(4), np.full(4, 0.5)]).astype(np.float32)
check("route left duplicates L", np.allclose(route(x, "left")[0], [1.0, 1.0]))
check("route right duplicates R", np.allclose(route(x, "right")[0], [0.5, 0.5]))
check("route mono mixes", np.allclose(route(x, "mono")[0], [0.75, 0.75]))
check("route diff subtracts", np.allclose(route(x, "diff")[0], [0.25, 0.25]))
check("route stereo passes through", np.allclose(route(x, "stereo")[0], [1.0, 0.5]))

print("\nRESULT:", "ALL PASS" if ok else "FAILURES ABOVE")
raise SystemExit(0 if ok else 1)

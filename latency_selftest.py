"""Latency maths: synthetic taps with a known offset."""
from __future__ import annotations

import random
import sys

sys.stdout.reconfigure(encoding="utf-8")

from stereobridge import latency

ok = True


def check(name, cond, detail=""):
    global ok
    ok = ok and bool(cond)
    print(f"{'PASS' if cond else 'FAIL'}  {name} {detail}")


IV, BEATS = 0.6, 8
T0 = 1000.0


def taps(offset_ms, jitter_ms=0.0, n=BEATS, seed=1):
    rng = random.Random(seed)
    out = []
    for k in range(n):
        j = rng.uniform(-jitter_ms, jitter_ms) / 1000.0
        out.append(T0 + k * IV + offset_ms / 1000.0 + j)
    return out


res = latency.estimate_offset(taps(150.0), T0, IV, BEATS)
check("perfect taps -> exactly 150 ms", abs(res[0] - 150.0) < 0.01, f"({res[0]:.2f})")
check("perfect taps -> zero spread", res[1] < 0.01, f"(sd {res[1]:.2f})")

res = latency.estimate_offset(taps(150.0, jitter_ms=12.0), T0, IV, BEATS)
check("12 ms jitter -> mean still ~150", abs(res[0] - 150.0) < 6.0, f"({res[0]:.1f})")
check("jitter reported honestly", 5.0 < res[1] < 15.0, f"(sd {res[1]:.1f})")

wild = taps(150.0)
wild[3] += 0.55                    # one tap half a beat off
res = latency.estimate_offset(wild, T0, IV, BEATS)
check("outlier rejected", res is not None and abs(res[0] - 150.0) < 12.0,
      f"({res[0]:.0f} ms, n={res[2]})")
check("outlier dropped from count", res[2] <= BEATS, f"(n={res[2]})")

res = latency.estimate_offset(taps(20.0), T0, IV, BEATS)
check("early taps still measured", abs(res[0] - 20.0) < 0.01, f"({res[0]:.2f})")

check("too few taps -> None", latency.estimate_offset([T0 + 0.1, T0 + 0.2], T0, IV, BEATS) is None)
check("no anchor -> None", latency.estimate_offset(taps(150.0), None, IV, BEATS) is None)

# taps outside the beat window are ignored
stray = taps(150.0) + [T0 - 3.0, T0 + 30 * IV]
res = latency.estimate_offset(stray, T0, IV, BEATS)
check("taps outside the grid ignored", res is not None and abs(res[0] - 150.0) < 0.01,
      f"({res[0]:.2f})")

# -- alignment --------------------------------------------------------
a, b, _ = latency.alignment(300.0, 250.0)
check("A slower -> delay B only", (a, b) == (0.0, 50.0), f"({a}, {b})")
a, b, _ = latency.alignment(250.0, 300.0)
check("B slower -> delay A only", (a, b) == (50.0, 0.0), f"({a}, {b})")
a, b, _ = latency.alignment(200.0, 202.0)
check("within threshold -> no change", (a, b) == (0.0, 0.0), f"({a}, {b})")
a, b, _ = latency.alignment(100.0, 100.0)
check("identical -> no change", (a, b) == (0.0, 0.0))

# the user's own bias cancels: both passes +90 ms bias on top of real latency
bias = 90.0
a, b, _ = latency.alignment(300.0 + bias, 250.0 + bias)
check("human bias cancels in the difference", (a, b) == (0.0, 50.0), f"({a}, {b})")

print("\nRESULT:", "ALL PASS" if ok else "FAILURES ABOVE")
raise SystemExit(0 if ok else 1)

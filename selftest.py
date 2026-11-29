"""Dev wrapper:  python selftest.py

The real implementation lives in stereobridge/selftest.py so that it is
also available inside the frozen executable (--selftest).
"""
from __future__ import annotations

import sys

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

from stereobridge.selftest import run

if __name__ == "__main__":
    ok, _ = run(report=print)
    raise SystemExit(0 if ok else 2)

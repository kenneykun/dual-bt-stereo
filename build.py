"""Build a standalone Windows executable with PyInstaller.

    .venv\\Scripts\\python.exe build.py

Produces dist/双蓝牙立体声.exe (single file, no Python needed).
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD_NAME = "DualBTStereo"
FINAL_NAME = "双蓝牙立体声.exe"


def main() -> int:
    print("[1/3] icon ...")
    subprocess.run([sys.executable, str(ROOT / "make_icon.py")], check=True, cwd=ROOT)

    print("[2/3] pyinstaller ...")
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--onefile", "--windowed",
        "--name", BUILD_NAME,
        "--icon", str(ROOT / "assets" / "icon.ico"),
        "--add-data", f"{ROOT / 'assets'}{';'}assets",
        "--collect-all", "customtkinter",
        "--collect-submodules", "pystray",
        "--exclude-module", "matplotlib",
        "--exclude-module", "pandas",
        "--exclude-module", "PIL.ImageQt",
        "--exclude-module", "PyQt5",
        "--exclude-module", "PySide2",
        "--exclude-module", "IPython",
        "--exclude-module", "pytest",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
        str(ROOT / "run.py"),
    ]
    subprocess.run(args, check=True, cwd=ROOT)

    print("[3/3] rename ...")
    produced = ROOT / "dist" / f"{BUILD_NAME}.exe"
    if not produced.exists():
        print("!! build produced nothing")
        return 1
    final = ROOT / "dist" / FINAL_NAME
    shutil.copy2(produced, final)
    size = final.stat().st_size / (1024 * 1024)
    print(f"\nOK -> {final}  ({size:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

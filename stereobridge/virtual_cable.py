"""Install and remove the VB-CABLE virtual audio cable from inside the app.

Why a driver at all: the app has to capture the system mix, and the capture
source cannot be an endpoint it is also playing to (feedback).  A virtual
cable solves that permanently -- it is silent by design, never unplugs, and
does not cost a physical port.

Two rules this module follows:

* **never bundle** the installer.  VB-Audio allows free personal use but
  redistribution needs a licence, so the official package is downloaded at
  run time, from vb-audio.com, and only when the user asks for it;
* **always reversible**.  Both install and uninstall are a single elevated
  call with the vendor's own switches (``-i -h`` / ``-u -h``), and every step
  reports what it did so the UI can stay honest.
"""
from __future__ import annotations

import ctypes
import shutil
import subprocess
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

SETUP_NAME = "VBCABLE_Setup_x64.exe"

# versioned packs; fall back to the older one if the newest is unavailable
ZIP_URLS = [
    "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack45.zip",
    "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack43.zip",
]
VENDOR_PAGE = "https://vb-audio.com/Cable/"

INSTALL_DIRS = [
    Path(r"C:\Program Files\VB\CABLE"),
    Path(r"C:\Program Files (x86)\VB\CABLE"),
]

ERROR_NO_ADMIN = 1223          # ERROR_CANCELLED: the UAC prompt was declined


def cable_devices(devs=None) -> list:
    """Render endpoints that look like a virtual cable."""
    from . import devices as audio
    pool = devs if devs is not None else audio.list_render_devices()
    return [d for d in pool if getattr(d, "is_virtual_cable", False)]


def installed() -> bool:
    return bool(cable_devices())


def uac_enabled() -> bool:
    """Whether Windows will actually prompt for elevation.

    With UAC disabled (EnableLUA=0) ``runas`` runs silently, so the UI must
    not promise a prompt that will never appear.
    """
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System") as k:
            return bool(winreg.QueryValueEx(k, "EnableLUA")[0])
    except Exception:
        return True


def installed_setup() -> Path | None:
    """The vendor's setup exe that lives next to the installed driver."""
    for folder in INSTALL_DIRS:
        exe = folder / SETUP_NAME
        if exe.exists():
            return exe
    return None


def _run_elevated(exe: Path, args: str) -> tuple[bool, str]:
    """Run a command elevated; blocks until it returns."""
    shell32 = ctypes.windll.shell32
    rc = shell32.ShellExecuteW(None, "runas", str(exe), args, str(exe.parent), 1)
    if rc <= 32:
        if rc == ERROR_NO_ADMIN or rc == 5:
            return False, "cancelled"
        return False, f"ShellExecute failed ({rc})"
    return True, ""


def _wait_for(predicate, timeout: float = 40.0, step: float = 1.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(step)
    return False


def download(dest: Path | None = None) -> tuple[Path | None, str]:
    """Fetch the official package and return the path to the x64 setup exe."""
    dest = dest or Path(tempfile.gettempdir()) / "DualBTStereo" / "vbcable"
    dest.mkdir(parents=True, exist_ok=True)
    last = ""
    for url in ZIP_URLS:
        try:
            archive = dest / "pack.zip"
            urllib.request.urlretrieve(url, archive)
            with zipfile.ZipFile(archive) as zf:
                names = zf.namelist()
                if not any(n.lower().endswith(SETUP_NAME.lower()) for n in names):
                    last = "x64 setup missing from archive"
                    continue
                # the setup needs the .inf/.cat/.sys files next to it, so the
                # whole pack has to be extracted -- unpacking only the exe
                # makes the installer fail silently
                zf.extractall(dest)
            out = dest / SETUP_NAME
            if out.exists() and out.stat().st_size > 100_000:
                return out, ""
            last = "downloaded file looks wrong"
        except Exception as exc:
            last = f"{type(exc).__name__}: {exc}"
    return None, last


def install() -> tuple[bool, str]:
    """Download + install the cable, then verify the endpoint appeared."""
    if installed():
        return True, "already"
    exe, err = download()
    if exe is None:
        return False, f"download failed: {err}"
    ok, why = _run_elevated(exe, "-i -h")
    if not ok:
        return False, why
    if _wait_for(installed, timeout=45.0):
        return True, ""
    return False, "timeout"


def uninstall() -> tuple[bool, str]:
    """Run the vendor's uninstaller and verify the endpoint went away."""
    if not installed():
        return True, "absent"
    exe = installed_setup()
    if exe is None:
        exe, err = download()
        if exe is None:
            return False, f"download failed: {err}"
    ok, why = _run_elevated(exe, "-u -h")
    if not ok:
        return False, why
    if _wait_for(lambda: not installed(), timeout=45.0):
        return True, ""
    return False, "timeout"


def status() -> dict:
    """Everything the UI needs to describe the current state."""
    devs = cable_devices()
    setup = installed_setup()
    return {
        "uac": uac_enabled(),
        "installed": bool(devs),
        "device": devs[0].name if devs else "",
        "count": len(devs),
        "setup": str(setup) if setup else "",
    }

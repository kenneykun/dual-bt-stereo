"""Windows audio endpoint helpers.

IMPORTANT import order: pycaw/comtypes first (binds this thread to an STA
apartment), then soundcard.  soundcard asks for MTA, gets
RPC_E_CHANGED_MODE, and ignores it -- the two libraries then coexist.
"""
from __future__ import annotations

import ctypes
from dataclasses import dataclass

import comtypes  # noqa: F401  (must precede soundcard)
from pycaw.utils import AudioUtilities
import soundcard as sc
from .i18n import T

_ole32 = ctypes.WinDLL("ole32")
_ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_ulong]

COINIT_MULTITHREADED = 0x0

_DEVPKEY_ENUMERATOR = "{A45C254E-DF1C-4EFD-8020-67D146A850E0}"
_ENUMERATOR_PID = "24"
_DEVICE_DESC = "{A45C254E-DF1C-4EFD-8020-67D146A850E0}"
_DESC_PID = "2"

_BT_ENUMERATORS = {"BTHENUM", "BTHLE", "BTHHFENUM", "BLUETOOTH"}


def com_init() -> bool:
    """Initialise COM for the *current* thread (call at the top of a worker)."""
    hr = _ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
    return hr in (0, 1)  # S_OK / S_FALSE


def com_uninit() -> None:
    _ole32.CoUninitialize()


def _prop(props: dict, guid: str, pid: str):
    for k, v in props.items():
        s = str(k).rstrip(")").upper()
        if s.startswith(guid) and s.split()[-1] == pid:
            return v
    return None


@dataclass
class RenderDevice:
    id: str
    name: str
    enumerator: str = ""
    hardware: str = ""

    @property
    def is_bluetooth(self) -> bool:
        return self.enumerator.upper() in _BT_ENUMERATORS

    @property
    def is_stereo_bt(self) -> bool:
        """A2DP sink (as opposed to the mono hands-free channel)."""
        n = self.name.lower()
        return self.is_bluetooth and "hands-free" not in n and "ag audio" not in n

    @property
    def is_usb(self) -> bool:
        return self.enumerator.upper() == "USB"

    @property
    def is_virtual_cable(self) -> bool:
        """A loopback cable driver (VB-Cable, VoiceMeeter, VAC...).

        These make perfect tap devices: they never get unplugged, they are
        silent by nature, and they do not occupy a physical output.
        """
        low = self.name.lower()
        return any(k in low for k in ("cable input", "cable-a", "cable-b",
                                      "voicemeeter", "virtual audio",
                                      "virtual cable", "vb-audio"))

    @property
    def is_hands_free(self) -> bool:
        """The mono communications channel -- never a good stereo sink."""
        n = self.name.lower()
        return "hands-free" in n or "ag audio" in n

    @property
    def is_selectable(self) -> bool:
        """Any endpoint we can drive as a channel.

        This used to be "stereo Bluetooth only", which made USB and 3.5 mm
        outputs unselectable even though the engine handles any render
        endpoint identically.  Anything but the mono hands-free channel is
        fair game now.
        """
        return not self.is_hands_free

    @property
    def label(self) -> str:
        if self.is_hands_free:
            tag = T("蓝牙免提")
        elif self.is_bluetooth:
            tag = T("蓝牙")
        elif self.is_usb:
            tag = "USB"
        elif self.is_virtual_cable:
            tag = T("虚拟")
        else:
            tag = T("本地")
        return f"{self.name}  [{tag}]"


def _refresh_cache() -> dict[str, object]:
    out = {}
    for d in AudioUtilities.GetAllDevices(data_flow=0, device_state=1):
        try:
            out[d.id] = d
        except Exception:
            pass
    return out


_cache: dict[str, object] = {}


def list_render_devices(refresh: bool = True) -> list[RenderDevice]:
    global _cache
    if refresh or not _cache:
        _cache = _refresh_cache()
    devs = []
    for dev_id, d in _cache.items():
        try:
            name = d.FriendlyName
            props = d.properties
            enumerator = str(_prop(props, _DEVPKEY_ENUMERATOR, _ENUMERATOR_PID) or "")
            hardware = str(_prop(props, _DEVICE_DESC, _DESC_PID) or "")
        except Exception:
            continue
        devs.append(RenderDevice(dev_id, name, enumerator, hardware))
    devs.sort(key=lambda r: (not r.is_bluetooth, r.name.lower()))
    return devs


def find_render(name_or_id: str) -> RenderDevice | None:
    if not name_or_id:
        return None
    for d in list_render_devices():
        if d.id == name_or_id:
            return d
    for d in list_render_devices():
        if name_or_id in d.name:
            return d
    return None


def _device(dev_id: str):
    global _cache
    if not _cache:
        _cache = _refresh_cache()
    return _cache.get(dev_id)


def get_mute(dev_id: str) -> bool | None:
    d = _device(dev_id)
    if d is None:
        return None
    try:
        return bool(d.EndpointVolume.GetMute())
    except Exception:
        return None


def set_mute(dev_id: str, mute: bool) -> bool:
    d = _device(dev_id)
    if d is None:
        return False
    try:
        d.EndpointVolume.SetMute(1 if mute else 0, None)
        return True
    except Exception:
        return False


def get_volume(dev_id: str) -> float | None:
    d = _device(dev_id)
    if d is None:
        return None
    try:
        return float(d.EndpointVolume.GetMasterVolumeLevelScalar())
    except Exception:
        return None


def set_volume(dev_id: str, scalar: float) -> bool:
    d = _device(dev_id)
    if d is None:
        return False
    try:
        d.EndpointVolume.SetMasterVolumeLevelScalar(
            max(0.0, min(1.0, float(scalar))), None)
        return True
    except Exception:
        return False


def calibrate_tap(dev_id: str, samplerate: int = 48000) -> float | None:
    """Measure the gain the endpoint's volume stage applies to loopback.

    Windows' volume curve is per-device and decidedly non-linear: on the
    test machine 100 % measured +7 dB and 50 % measured -7 dB.  We render
    a -18 dBFS probe into the (muted, therefore inaudible) tap and compare
    what comes back, so the recorded level can be trimmed back to unity.
    """
    import math

    import numpy as np

    amp = 0.125                          # -18 dBFS
    n = int(samplerate * 0.5)
    t = np.arange(n) / samplerate
    tone = (amp * np.sin(2 * np.pi * 1000.0 * t)).astype(np.float32)
    stereo = np.column_stack([tone, tone])
    try:
        mic = sc.get_microphone(dev_id, include_loopback=True)
        with mic.recorder(samplerate=samplerate, channels=2,
                          blocksize=samplerate // 5) as rec:
            rec.record(numframes=samplerate // 10)
            with sc.get_speaker(dev_id).player(
                    samplerate=samplerate, channels=2,
                    blocksize=samplerate // 5) as p:
                p.play(stereo)
                data = rec.record(numframes=n * 2)
        peak = float(np.abs(data).max()) if len(data) else 0.0
        if peak < 1e-5:
            return None
        return round(20.0 * math.log10(amp / peak), 1)
    except Exception:
        return None


def get_default_render_id() -> str | None:
    try:
        return AudioUtilities.GetSpeakers().id
    except Exception:
        return None


def set_default_render(dev_id: str) -> bool:
    try:
        AudioUtilities.SetDefaultDevice(dev_id)
        return True
    except Exception:
        return False


def open_loopback(dev_id: str, samplerate: int, buffer_ms: float):
    """WASAPI loopback recorder for a *render* endpoint."""
    blocksize = max(256, int(samplerate * buffer_ms / 1000.0))
    mic = sc.get_microphone(dev_id, include_loopback=True)
    return mic.recorder(samplerate=samplerate, channels=2, blocksize=blocksize)


def open_player(dev_id: str, samplerate: int, buffer_ms: float):
    blocksize = max(256, int(samplerate * buffer_ms / 1000.0))
    spk = sc.get_speaker(dev_id)
    return spk.player(samplerate=samplerate, channels=2, blocksize=blocksize)


def play_tone(dev_id: str, freq: float = 660.0, seconds: float = 0.7,
              amp: float = 0.28, samplerate: int = 48000) -> None:
    """Short faded beep straight to one endpoint (used by the setup wizard)."""
    import numpy as np

    n = max(1, int(samplerate * seconds))
    t = np.arange(n) / samplerate
    fade = np.minimum(1.0, np.minimum(t * 60.0, (seconds - t) * 60.0))
    x = (amp * np.sin(2 * np.pi * freq * t) * np.clip(fade, 0.0, 1.0)).astype(np.float32)
    stereo = np.column_stack([x, x])
    with open_player(dev_id, samplerate, 300.0) as p:
        p.play(stereo)


def render_click_track(beats: int = 8, interval: float = 0.6,
                       samplerate: int = 48000, freq: float = 1500.0,
                       click_ms: float = 22.0, amp: float = 0.45,
                       lead_in: float = 0.0):
    """Metronome buffer -- percussive woodblock ticks, every 4th accented."""
    from . import testaudio

    return testaudio.render_click_track(beats, interval, samplerate,
                                       amp=0.55, lead_in=lead_in)


def play_clip(dev_id: str, clip, samplerate: int = 48000) -> None:
    """Play a ready-made (frames, 2) float32 block to one endpoint."""
    import numpy as np

    data = np.ascontiguousarray(clip, dtype=np.float32)
    with open_player(dev_id, samplerate, 400.0) as p:
        p.play(data)


def play_click_track(dev_id: str, beats: int = 8, interval: float = 0.6,
                     samplerate: int = 48000, on_anchor=None,
                     lead_in: float = 0.0) -> None:
    """Play the metronome; ``on_anchor(t0)`` fires as the first sample goes out.

    t0 (perf_counter) is the reference the caller correlates taps against.
    The whole track is a single buffer, so the spacing between beats is
    exact — only the absolute anchor is affected by device buffering, and
    that cancels out when two speakers are compared.
    """
    import time as _time

    buf = render_click_track(beats, interval, samplerate, lead_in=lead_in)
    with open_player(dev_id, samplerate, 400.0) as p:
        if on_anchor is not None:
            on_anchor(_time.perf_counter())
        p.play(buf)

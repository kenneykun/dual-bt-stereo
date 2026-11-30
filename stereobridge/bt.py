"""Bluetooth device control and connection diagnostics.

Windows exposes everything the Settings app uses through ``bthprops.cpl``:
enumerate radios, list paired devices, and enable/disable a service (which
is exactly what "Connect" does for an already-paired device).

Pairing a brand-new device is deliberately *not* reimplemented here -- the
Windows pairing flow handles SSP prompts, and getting it wrong is a fine way
to leave a half-paired device behind.  We surface the problem and open the
system page instead.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import subprocess
import uuid
from .i18n import T

bth = ctypes.WinDLL("bthprops.cpl", use_last_error=True)
advapi = ctypes.WinDLL("advapi32", use_last_error=True)

SERVICE_ENABLE = 0x00000001
SERVICE_DISABLE = 0x00000000

A2DP_SINK = "{0000110B-0000-1000-8000-00805F9B34FB}"      # AudioSink
AVRCP = "{0000110E-0000-1000-8000-00805F9B34FB}"         # A/V Remote Control
HFP = "{0000111E-0000-1000-8000-00805F9B34FB}"           # Hands-Free


class _BT_ADDR(ctypes.Structure):
    _fields_ = [("ullLong", ctypes.c_ulonglong)]


class _SYSTEMTIME(ctypes.Structure):
    _fields_ = [("wYear", ctypes.c_ushort), ("wMonth", ctypes.c_ushort),
                ("wDayOfWeek", ctypes.c_ushort), ("wDay", ctypes.c_ushort),
                ("wHour", ctypes.c_ushort), ("wMinute", ctypes.c_ushort),
                ("wSecond", ctypes.c_ushort), ("wMilliseconds", ctypes.c_ushort)]


class _DEVICE_INFO(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD),
                ("Address", _BT_ADDR),
                ("ulClassofDevice", wt.ULONG),
                ("fConnected", wt.BOOL),
                ("fRemembered", wt.BOOL),
                ("fAuthenticated", wt.BOOL),
                ("stLastSeen", _SYSTEMTIME),
                ("stLastUsed", _SYSTEMTIME),
                ("szName", ctypes.c_wchar * 248)]


class _SEARCH_PARAMS(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD),
                ("fReturnAuthenticated", wt.BOOL),
                ("fReturnRemembered", wt.BOOL),
                ("fReturnUnknown", wt.BOOL),
                ("fReturnConnected", wt.BOOL),
                ("fIssueInquiry", wt.BOOL),
                ("cTimeoutMultiplier", ctypes.c_ubyte),
                ("hRadio", wt.HANDLE)]


class _RADIO_PARAMS(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD)]


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


def _guid(text: str) -> _GUID:
    return _GUID.from_buffer_copy(uuid.UUID(text).bytes_le)


bth.BluetoothFindFirstDevice.argtypes = [ctypes.POINTER(_SEARCH_PARAMS),
                                         ctypes.POINTER(_DEVICE_INFO)]
bth.BluetoothFindFirstDevice.restype = wt.HANDLE
bth.BluetoothFindNextDevice.argtypes = [wt.HANDLE, ctypes.POINTER(_DEVICE_INFO)]
bth.BluetoothFindNextDevice.restype = wt.BOOL
bth.BluetoothFindDeviceClose.argtypes = [wt.HANDLE]
bth.BluetoothFindDeviceClose.restype = wt.BOOL
bth.BluetoothSetServiceState.argtypes = [wt.HANDLE, ctypes.POINTER(_DEVICE_INFO),
                                         ctypes.POINTER(_GUID), wt.DWORD]
bth.BluetoothSetServiceState.restype = wt.DWORD

bth.BluetoothFindFirstRadio.argtypes = [ctypes.POINTER(_RADIO_PARAMS),
                                        ctypes.POINTER(wt.HANDLE)]
bth.BluetoothFindFirstRadio.restype = wt.HANDLE
bth.BluetoothFindNextRadio.argtypes = [wt.HANDLE, ctypes.POINTER(wt.HANDLE)]
bth.BluetoothFindNextRadio.restype = wt.BOOL
bth.BluetoothFindRadioClose.argtypes = [wt.HANDLE]
bth.BluetoothFindRadioClose.restype = wt.BOOL

bth.BluetoothRemoveDevice.argtypes = [ctypes.POINTER(_BT_ADDR)]
bth.BluetoothRemoveDevice.restype = wt.DWORD

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CloseHandle.argtypes = [wt.HANDLE]

advapi.OpenSCManagerW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, wt.DWORD]
advapi.OpenSCManagerW.restype = wt.HANDLE
advapi.OpenServiceW.argtypes = [wt.HANDLE, wt.LPCWSTR, wt.DWORD]
advapi.OpenServiceW.restype = wt.HANDLE
advapi.QueryServiceStatus.argtypes = [wt.HANDLE, ctypes.c_void_p]
advapi.QueryServiceStatus.restype = wt.BOOL
advapi.CloseServiceHandle.argtypes = [wt.HANDLE]
advapi.CloseServiceHandle.restype = wt.BOOL


def _mac(address: int) -> str:
    return ":".join(f"{(address >> (8 * i)) & 0xFF:02X}" for i in range(5, -1, -1))


class BtDevice:
    def __init__(self, info: _DEVICE_INFO):
        self._info = info
        self.address = int(info.Address.ullLong)
        self.mac = _mac(self.address)
        self.name = info.szName or T("(未命名)")
        self.connected = bool(info.fConnected)
        self.remembered = bool(info.fRemembered)
        self.authenticated = bool(info.fAuthenticated)
        self.class_of_device = info.ulClassofDevice

    def __repr__(self) -> str:
        return f"<BtDevice {self.name} {self.mac} connected={self.connected}>"

    @property
    def is_audio(self) -> bool:
        major = (self.class_of_device >> 8) & 0x1F
        return major in (0x04, 0x0A)      # Audio/Video, Peripheral(speaker)


def list_devices(include_unknown: bool = False) -> list[BtDevice]:
    sp = _SEARCH_PARAMS()
    sp.dwSize = ctypes.sizeof(sp)
    sp.fReturnAuthenticated = True
    sp.fReturnRemembered = True
    sp.fReturnUnknown = bool(include_unknown)
    sp.fReturnConnected = True
    sp.fIssueInquiry = False
    sp.cTimeoutMultiplier = 2
    sp.hRadio = None

    info = _DEVICE_INFO()
    info.dwSize = ctypes.sizeof(info)
    out: list[BtDevice] = []
    handle = bth.BluetoothFindFirstDevice(ctypes.byref(sp), ctypes.byref(info))
    if not handle:
        return out
    try:
        while True:
            out.append(BtDevice(info))
            info = _DEVICE_INFO()
            info.dwSize = ctypes.sizeof(info)
            if not bth.BluetoothFindNextDevice(handle, ctypes.byref(info)):
                break
    finally:
        bth.BluetoothFindDeviceClose(handle)
    return out


def radios() -> int:
    """Number of usable local Bluetooth radios."""
    params = _RADIO_PARAMS()
    params.dwSize = ctypes.sizeof(params)
    handle = wt.HANDLE()
    find = bth.BluetoothFindFirstRadio(ctypes.byref(params), ctypes.byref(handle))
    if not find:
        return 0
    count = 0
    try:
        while True:
            count += 1
            kernel32.CloseHandle(handle)
            if not bth.BluetoothFindNextRadio(find, ctypes.byref(handle)):
                break
    finally:
        bth.BluetoothFindRadioClose(find)
    return count


ERROR_TEXT = {
    0: "成功",
    5: "拒绝访问（可能需要管理员权限，或设备被其它程序占用）",
    50: "设备不支持该服务",
    87: "参数无效",
    259: "没有更多项目",
    1167: "设备未连接",
    1168: "找不到设备——通常意味着它已不在配对列表里，或不在范围内",
    1231: "网络不可用",
    1237: "操作未完成——设备没有响应",
    1260: "拒绝访问（组策略限制）",
}


def _err(code: int) -> str:
    text = ERROR_TEXT.get(code)
    if text is None:
        return f"{T('Win32 错误 ')}{code}"
    return T(text)


def _first_radio():
    """(find_handle, radio_handle) for the first local radio, or (None, None)."""
    params = _RADIO_PARAMS()
    params.dwSize = ctypes.sizeof(params)
    handle = wt.HANDLE()
    find = bth.BluetoothFindFirstRadio(ctypes.byref(params), ctypes.byref(handle))
    if not find:
        return None, None
    return find, handle


def _set_services(device: BtDevice, services: tuple, flag: int) -> list[tuple[str, int]]:
    labels = {A2DP_SINK: T("A2DP 音频"), AVRCP: T("AVRCP 控制"), HFP: T("免提")}
    find, radio = _first_radio()
    if find is None:
        return [(T("没有可用的蓝牙适配器"), -1)]
    out: list[tuple[str, int]] = []
    try:
        for svc in services:
            rc = bth.BluetoothSetServiceState(
                radio, ctypes.byref(device._info), ctypes.byref(_guid(svc)), flag)
            out.append((labels.get(svc, svc), rc))
    finally:
        kernel32.CloseHandle(radio)
        bth.BluetoothFindRadioClose(find)
    return out


# Windows returns ERROR_INVALID_PARAMETER (87) when you ask for a service
# state it is already in -- observed on both enable and disable.  Treat it
# as "no change needed" and judge the outcome by re-reading the device.
CODE_ALREADY = 87
CODE_OK = 0


def _fmt(label: str, rc: int) -> str:
    if rc == CODE_OK:
        return f"{label}{T('：已切换')}"
    if rc == CODE_ALREADY:
        return f"{label}{T('：本来就是这个状态')}"
    if rc == 1060:
        return f"{label}{T('：这只设备没有该服务（忽略）')}"
    if rc == 1168:
        return f"{label}{T('：本来就没连上')}"
    return f"{label}：{_err(rc)}"


def audio_endpoint_active(device: BtDevice) -> bool:
    """Is there an *active* audio endpoint for this device right now?

    The Bluetooth layer can honestly report "connected" while the A2DP
    channel is not up -- the endpoint then sits in state ``Unplugged`` and
    no application can use the speaker.  This is the only check that
    actually reflects "it can play sound".
    """
    try:
        from . import devices as audio
        key = device.name[:6]
        return any(key and key in d.name for d in audio.list_render_devices())
    except Exception:
        return False


def connect(device: BtDevice, wait: float = 4.0) -> tuple[bool, list[str]]:
    """Bring up the audio path and verify it by looking for the endpoint.

    Order matters: AVRCP has to be connected *first*.  Enabling A2DP on its
    own returns success but leaves the endpoint Unplugged; once the control
    channel is up, Windows negotiates A2DP properly and the endpoint goes
    Active.  Learned the hard way on a device whose radio had been swapped.
    """
    import time

    if not device.authenticated:
        return False, [f"{device.name}{T(' 还没配对 —— 先在系统设置里配对它')}"]

    log: list[str] = []
    if audio_endpoint_active(device):
        log.append(T("音频端点已经是活动状态"))
        return True, log

    # start from a clean slate: a stale half-open A2DP link blocks re-negotiation
    log += [_fmt(label, rc) for label, rc in
            _set_services(device, (A2DP_SINK, AVRCP, HFP), SERVICE_DISABLE)]
    time.sleep(1.5)

    for svc, pause in ((AVRCP, 1.0), (A2DP_SINK, 1.5)):
        log += [_fmt(label, rc) for label, rc in
                _set_services(device, (svc,), SERVICE_ENABLE)]
        time.sleep(pause)

    deadline = time.time() + wait
    while time.time() < deadline:
        if audio_endpoint_active(device):
            log.append(T("音频端点已激活"))
            return True, log
        time.sleep(0.5)

    log.append(T("音频端点仍未出现 —— 试试把音箱关机再开机"))
    return False, log


def disconnect(device: BtDevice, wait: float = 2.0) -> tuple[bool, list[str]]:
    import time

    codes = _set_services(device, (HFP, AVRCP, A2DP_SINK), SERVICE_DISABLE)
    log = [_fmt(label, rc) for label, rc in codes]
    time.sleep(wait)
    after = next((d for d in list_devices() if d.mac == device.mac), None)
    still = bool(after and after.connected)
    log.append(T("系统报告：仍处于连接") if still else T("系统报告：已断开"))
    return not still, log


# -- diagnostics -------------------------------------------------------
def service_running(name: str) -> tuple[bool | None, str]:
    """Query a Windows service without shelling out."""
    SC_MANAGER_CONNECT = 0x0001
    SERVICE_QUERY_STATUS = 0x0004
    scm = advapi.OpenSCManagerW(None, None, SC_MANAGER_CONNECT)
    if not scm:
        return None, f"{T('无法访问服务管理器（错误 ')}{ctypes.get_last_error()}）"
    try:
        h = advapi.OpenServiceW(scm, name, SERVICE_QUERY_STATUS)
        if not h:
            return None, f"{T('找不到服务 ')}{name}"
        try:
            buf = ctypes.create_string_buffer(36)
            if not advapi.QueryServiceStatus(h, buf):
                return None, f"{T('查询 ')}{name}{T(' 失败')}"
            state = ctypes.cast(buf, ctypes.POINTER(wt.DWORD))[1]
            running = state == 4      # SERVICE_RUNNING
            labels = {1: T("已停止"), 2: T("启动中"), 3: T("停止中"), 4: T("运行中"),
                      5: T("继续挂起"), 6: T("暂停挂起"), 7: T("已暂停")}
            return running, labels.get(state, f"{T('状态 ')}{state}")
        finally:
            advapi.CloseServiceHandle(h)
    finally:
        advapi.CloseServiceHandle(scm)


def diagnose(device: BtDevice | None = None) -> list[tuple[str, str]]:
    """Return [(level, text)] — level is 'ok' / 'warn' / 'bad'."""
    from . import devices as audio

    out: list[tuple[str, str]] = []

    ok, text = service_running("bthserv")
    if ok is None:
        out.append(("warn", f"{T('蓝牙支持服务：')}{text}"))
    elif ok:
        out.append(("ok", T("蓝牙支持服务 bthserv：运行中")))
    else:
        out.append(("bad", f"{T('蓝牙支持服务 bthserv：')}{text}{T(' —— 连接蓝牙必须有它')}"))

    n = radios()
    if n == 0:
        out.append(("bad", T("没有可用的蓝牙适配器（USB 适配器被拔出，或驱动异常）")))
    elif n == 1:
        out.append(("ok", T("蓝牙适配器：1 个可用")))
    else:
        out.append(("warn", f"{T('蓝牙适配器：')}{n}{T(' 个同时可用，多适配器容易互相抢占设备')}"))

    if device is not None:
        if not device.authenticated:
            out.append(("bad", f"{device.name}{T(' 未完成配对 —— 请先在系统设置里配对')}"))
        else:
            out.append(("ok", f"{device.name}{T(' 已配对')}"))

        if device.connected:
            out.append(("ok", T("系统报告：已连接")))
        else:
            out.append(("warn", T("系统报告：未连接 —— 可以点「连接」试试")))

        try:
            endpoints = audio.list_render_devices()
            hit = [d for d in endpoints
                   if device.name[:6] and device.name[:6] in d.name]
            if hit:
                out.append(("ok", f"{T('音频端点已出现：')}{hit[0].name}"))
            else:
                out.append(("bad", T("系统里没有对应的音频端点 —— "
                                   "蓝牙连上了但 A2DP 服务没起来")))
        except Exception as exc:
            out.append(("warn", f"{T('枚举音频端点失败：')}{exc}"))

    return out


def radio_address(device: BtDevice) -> str | None:
    """Which local radio holds this device's pairing (for diagnostics)."""
    try:
        import subprocess
        out = subprocess.run(
            ["reg", "query",
             rf"HKLM\SYSTEM\CurrentControlSet\Services\BTHPORT\Parameters\Devices\{device.mac.replace(':', '').lower()}"],
            capture_output=True, text=True, timeout=10).stdout
        for line in out.splitlines():
            line = line.strip()
            if line.lower().startswith("servicesfor"):
                return line[len("ServicesFor"):].upper()
    except Exception:
        pass
    return None


def _delete_pairing_key(mac: str) -> tuple[bool, str]:
    """Recursively delete the registry pairing record (needs admin)."""
    import winreg

    base = r"SYSTEM\CurrentControlSet\Services\BTHPORT\Parameters\Devices"
    path = f"{base}\\{mac.replace(':', '').lower()}"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0,
                            winreg.KEY_READ | winreg.KEY_WRITE) as key:
            while True:
                try:
                    child = winreg.EnumKey(key, 0)
                except OSError:
                    break
                winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE, f"{path}\\{child}")
        winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE, path)
        return True, T("已删除配对记录（注册表）")
    except FileNotFoundError:
        return True, T("本来就没有配对记录")
    except PermissionError:
        return False, T("需要管理员权限才能删除")
    except OSError as exc:
        return False, f"{T('删除失败：')}{exc}"


def remove_pairing(device: BtDevice) -> tuple[bool, str]:
    """Force-remove a pairing, including ones bound to a missing radio.

    ``BluetoothRemoveDevice`` only knows about the *current* radio, so a
    device paired to an adapter that is no longer present returns 1168 and
    Settings can neither connect nor delete it.  That is the case where we
    fall back to removing the registry record.
    """
    addr = _BT_ADDR()
    addr.ullLong = device.address
    rc = bth.BluetoothRemoveDevice(ctypes.byref(addr))
    if rc == 0:
        return True, f"{T('已解除 ')}{device.name}{T(' 的配对')}"
    if rc == 1168:
        ok, msg = _delete_pairing_key(device.mac)
        return ok, f"{device.name}：{msg}"
    return False, f"{device.name}：{_err(rc)}"


def open_settings() -> None:
    try:
        subprocess.Popen(["cmd", "/c", "start", "", "ms-settings:bluetooth"],
                         shell=False)
    except Exception:
        pass

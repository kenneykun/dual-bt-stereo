"""System tray icon.

The tray lives on its own thread (pystray runs a Win32 message loop), so
every callback hops back to the Tk thread with ``app.after`` before it
touches a widget.
"""
from __future__ import annotations

import threading
from pathlib import Path

from PIL import Image
import pystray
from .i18n import T
from pystray import Menu, MenuItem


class Tray:
    def __init__(self, app, icon_path: Path):
        self.app = app
        self.icon_path = icon_path
        self._icon: pystray.Icon | None = None
        self._thread: threading.Thread | None = None
        self.error = ""

    # -- lifecycle -------------------------------------------------------
    def start(self) -> bool:
        if self._icon is not None:
            return True
        try:
            image = Image.open(self.icon_path).convert("RGBA")
            image = image.resize((64, 64), Image.LANCZOS)
        except Exception as exc:                     # no icon -> still usable
            self.error = f"icon: {exc}"
            image = Image.new("RGBA", (64, 64), (61, 125, 250, 255))

        menu = Menu(
            MenuItem(T("显示主界面"), self._show, default=True),
            MenuItem(self._engine_label, self._toggle),
            Menu.SEPARATOR,
            MenuItem(T("声场布局"), self._layout),
            MenuItem(T("高级设置"), self._advanced),
            Menu.SEPARATOR,
            MenuItem(T("退出"), self._quit),
        )
        try:
            self._icon = pystray.Icon("dual_bt_stereo", image, T("双蓝牙立体声"), menu)
            self._thread = threading.Thread(target=self._run, name="tray", daemon=True)
            self._thread.start()
            return True
        except Exception as exc:
            self.error = f"tray: {exc}"
            self._icon = None
            return False

    def _run(self) -> None:
        try:
            self._icon.run()
        except Exception as exc:
            self.error = f"tray run: {exc}"

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None

    def refresh(self) -> None:
        """Re-evaluate dynamic menu labels (call after start/stop)."""
        if self._icon is not None:
            try:
                self._icon.update_menu()
            except Exception:
                pass

    def notify(self, title: str, message: str) -> None:
        if self._icon is not None:
            try:
                self._icon.notify(message, title)
            except Exception:
                pass

    # -- menu ------------------------------------------------------------
    def _engine_label(self, item) -> str:
        running = getattr(self.app.bridge, "running", False)
        return T("停止音频桥") if running else T("启动音频桥")

    def _in_tk(self, fn) -> None:
        try:
            self.app.after(0, fn)
        except Exception:
            pass

    def _show(self, icon=None, item=None) -> None:
        self._in_tk(self.app.show_window)

    def _toggle(self, icon=None, item=None) -> None:
        def go():
            self.app.toggle()
            self.refresh()
        self._in_tk(go)

    def _layout(self, icon=None, item=None) -> None:
        def go():
            self.app.show_window()
            self.app.open_layout()
        self._in_tk(go)

    def _advanced(self, icon=None, item=None) -> None:
        def go():
            self.app.show_window()
            self.app.open_advanced()
        self._in_tk(go)

    def _quit(self, icon=None, item=None) -> None:
        self._in_tk(self.app.quit_app)

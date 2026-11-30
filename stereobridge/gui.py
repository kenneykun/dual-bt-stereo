"""Modern (CustomTkinter) control surface.

Main window stays deliberately shallow: pick devices, pick a tone preset,
set the two volumes, press start.  Everything fine-grained lives in a
separate Advanced window so the daily screen never becomes a mixer desk.
"""
from __future__ import annotations

import atexit
import math

import numpy as np
import time
import tkinter as tk
import threading
import traceback

import customtkinter as ctk
from PIL import Image, ImageTk

from . import bt as bt_mod
from . import config, devices, measure, presets
from . import layout as layout_mod
from .engine import Bridge
from .theme import (ACCENT, ACCENT_H, BG, CARD, CARD_HI, DANGER, FAMILY, F, LINE,
                    MUTED, OK, TEXT, WARN, center)
from .tray import Tray
from . import i18n
from . import virtual_cable
from .i18n import T


class SliderRow:
    """label + slider + live value, on one grid line."""

    def __init__(self, parent, row: int, label: str, lo: float, hi: float,
                 value: float, fmt, on_change, step: float | None = None):
        self.fmt = fmt
        self.on_change = on_change
        self.step = step
        ctk.CTkLabel(parent, text=label, font=F(13), text_color=MUTED,
                     width=64, anchor="w").grid(row=row, column=0, sticky="w", pady=6)
        self.var = ctk.DoubleVar(value=value)
        self.slider = ctk.CTkSlider(
            parent, from_=lo, to=hi, variable=self.var, command=self._moved,
            height=16, corner_radius=8, button_color=ACCENT,
            button_hover_color=ACCENT_H, progress_color=ACCENT, fg_color=CARD_HI,
            number_of_steps=0 if step is None else int((hi - lo) / step))
        self.slider.grid(row=row, column=1, sticky="ew", padx=12, pady=6)
        self.value = ctk.CTkLabel(parent, text=fmt(value), font=F(13, "bold"),
                                  text_color=TEXT, width=88, anchor="e")
        self.value.grid(row=row, column=2, sticky="e", pady=6)

    def _moved(self, v):
        self.value.configure(text=self.fmt(float(v)))
        self.on_change(float(v))

    def set(self, v: float) -> None:
        self.var.set(v)
        self.slider.set(v)
        self.value.configure(text=self.fmt(float(v)))


class AdvancedWindow(ctk.CTkToplevel):
    def __init__(self, app: "App"):
        super().__init__(app)
        self.app = app
        self.title(T("高级设置"))
        self.configure(fg_color=BG)
        center(self, 1040, 850)
        self.transient(app)
        self.after(120, self.lift)

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=24, pady=(20, 8))
        ctk.CTkLabel(head, text=T("高级设置"), font=F(20, "bold"),
                     text_color=TEXT).pack(side="left")
        ctk.CTkLabel(head, text=T("这里才是混音台；主界面日常用不着"),
                     font=F(12), text_color=MUTED).pack(side="left", padx=12)
        ctk.CTkButton(head, text=T("重新引导"), width=96, height=32, corner_radius=10,
                      font=F(13), fg_color=CARD_HI, hover_color=LINE,
                      text_color=TEXT, command=self._run_wizard).pack(side="right", padx=(0, 8))
        ctk.CTkButton(head, text=T("虚拟声卡"), width=96, height=32,
                      corner_radius=10, font=F(13), fg_color=CARD_HI,
                      hover_color=LINE, text_color=TEXT,
                      command=self.app.open_cable).pack(side="right", padx=(0, 8))
        ctk.CTkButton(head, text=T("恢复默认"), width=96, height=32, corner_radius=10,
                      font=F(13), fg_color=CARD_HI, hover_color=LINE,
                      text_color=TEXT, command=self._reset).pack(side="right")
        self.lang_menu = ctk.CTkOptionMenu(
            head, values=["自动 / Auto", "中文", "English"], width=112, height=32,
            font=F(12), fg_color=CARD_HI, button_color=CARD_HI,
            button_hover_color=LINE, dropdown_fg_color=CARD, text_color=TEXT,
            command=self._language_changed)
        self.lang_menu.set({"zh": "中文", "en": "English"}.get(
            self.app.cfg.language, "自动 / Auto"))
        self.lang_menu.pack(side="right", padx=(0, 8))
        ctk.CTkLabel(head, text="🌐", font=F(13), text_color=MUTED
                     ).pack(side="right", padx=(0, 4))

        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=18, pady=(0, 18))
        body.columnconfigure(0, weight=1, uniform="c")
        body.columnconfigure(1, weight=1, uniform="c")

        self.editors = [self._side(body, 0), self._side(body, 1)]
        self._global(body)

    # -- per side --------------------------------------------------------
    def _side(self, parent, idx: int) -> dict:
        cfg = self.app.cfg.sinks[idx]
        card = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=16)
        card.grid(row=0, column=idx, sticky="new", padx=6, pady=6)
        card.columnconfigure(1, weight=1)

        title = T("左声道") if idx == 0 else T("右声道")
        ctk.CTkLabel(card, text=title, font=F(15, "bold"),
                     text_color=TEXT).grid(row=0, column=0, columnspan=3,
                                           sticky="w", padx=18, pady=(16, 2))
        self._name_lbl = ctk.CTkLabel(
            card, text=self.app.cfg.sinks[idx].device_name or T("未选择"),
            font=F(12), text_color=MUTED)
        self._name_lbl.grid(row=1, column=0, columnspan=3, sticky="w", padx=18)

        rows: dict = {}
        r = 2

        def push(_=None):
            self.app.push()

        def manual_delay(v):
            # touching the delay slider means the user takes manual control
            cfg.auto_delay = False
            self.app.cfg.auto_delay = False
            cfg.delay_ms = round(v, 0)
            push()

        rows["gain"] = SliderRow(card, r, T("音量"), -40, 12, cfg.gain_db,
                                 lambda v: f"{v:+.1f} dB", lambda v: (setattr(cfg, "gain_db", round(v, 2)), push()), 0.5)
        r += 1
        rows["delay"] = SliderRow(card, r, T("延迟"), 0, 500, cfg.delay_ms,
                                  lambda v: f"{v:.0f} ms", manual_delay, 1)
        r += 1
        rows["target"] = SliderRow(card, r, T("缓冲"), 40, 400, cfg.target_ms,
                                   lambda v: f"{v:.0f} ms", lambda v: (setattr(cfg, "target_ms", round(v, 0)), push()), 10)
        r += 1
        rows["hpf"] = SliderRow(card, r, T("高通"), 0, 300, cfg.hpf_hz,
                                lambda v: (T("关") if v < 15 else f"{v:.0f} Hz"),
                                lambda v: (setattr(cfg, "hpf_hz", round(v, 0)), push(), self._mark_custom(idx)), 1)
        r += 1
        rows["low"] = SliderRow(card, r, T("低音"), -12, 12, cfg.low_db,
                                lambda v: f"{v:+.1f} dB", lambda v: (setattr(cfg, "low_db", round(v, 2)), push(), self._mark_custom(idx)), 0.5)
        r += 1
        rows["mid"] = SliderRow(card, r, T("中音"), -12, 12, cfg.mid_db,
                                lambda v: f"{v:+.1f} dB", lambda v: (setattr(cfg, "mid_db", round(v, 2)), push(), self._mark_custom(idx)), 0.5)
        r += 1
        rows["high"] = SliderRow(card, r, T("高音"), -12, 12, cfg.high_db,
                                 lambda v: f"{v:+.1f} dB", lambda v: (setattr(cfg, "high_db", round(v, 2)), push(), self._mark_custom(idx)), 0.5)
        r += 1

        switches = ctk.CTkFrame(card, fg_color="transparent")
        switches.grid(row=r, column=0, columnspan=3, sticky="w", padx=18, pady=(10, 6))
        rows["mute"] = ctk.BooleanVar(value=cfg.mute)
        rows["invert"] = ctk.BooleanVar(value=cfg.invert)
        ctk.CTkSwitch(switches, text=T("静音"), variable=rows["mute"], font=F(13),
                      progress_color=ACCENT, width=90,
                      command=lambda: (setattr(cfg, "mute", bool(rows["mute"].get())), push())
                      ).pack(side="left", padx=(0, 20))
        ctk.CTkSwitch(switches, text=T("反相"), variable=rows["invert"], font=F(13),
                      progress_color=ACCENT, width=90,
                      command=lambda: (setattr(cfg, "invert", bool(rows["invert"].get())), push())
                      ).pack(side="left")
        r += 1

        rows["status"] = ctk.CTkLabel(card, text=T("未启动"), font=F(12),
                                      text_color=MUTED, justify="left")
        rows["status"].grid(row=r, column=0, columnspan=3, sticky="w",
                            padx=18, pady=(6, 16))
        return {"card": card, "rows": rows, "index": idx}

    def _mark_custom(self, idx: int) -> None:
        self.app.cfg.sinks[idx].preset = "custom"
        self.app.sync_chips()

    # -- global ----------------------------------------------------------
    def _global(self, parent) -> None:
        card = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=16)
        card.grid(row=1, column=0, columnspan=2, sticky="ew", padx=6, pady=6)
        card.columnconfigure(1, weight=1)

        ctk.CTkLabel(card, text=T("全局"), font=F(15, "bold"), text_color=TEXT
                     ).grid(row=0, column=0, columnspan=3, sticky="w",
                            padx=18, pady=(16, 8))

        g = self.app.cfg
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.grid(row=1, column=0, columnspan=3, sticky="w", padx=18, pady=(0, 6))

        ctk.CTkLabel(row, text=T("采样率"), font=F(13), text_color=MUTED
                     ).pack(side="left")
        self.sr_menu = ctk.CTkOptionMenu(
            row, values=["44100", "48000", "96000"], width=110, height=32,
            font=F(13), fg_color=CARD_HI, button_color=CARD_HI,
            button_hover_color=LINE, dropdown_fg_color=CARD,
            text_color=TEXT,
            command=lambda v: self._set_global("sample_rate", int(v)))
        self.sr_menu.set(str(g.sample_rate))
        self.sr_menu.pack(side="left", padx=(8, 26))

        ctk.CTkLabel(row, text=T("块大小"), font=F(13), text_color=MUTED
                     ).pack(side="left")
        self.blk_menu = ctk.CTkOptionMenu(
            row, values=["240", "480", "960"], width=90, height=32,
            font=F(13), fg_color=CARD_HI, button_color=CARD_HI,
            button_hover_color=LINE, dropdown_fg_color=CARD,
            text_color=TEXT,
            command=lambda v: self._set_global("block_frames", int(v)))
        self.blk_menu.set(str(g.block_frames))
        self.blk_menu.pack(side="left", padx=(8, 0))

        self.drift_row = SliderRow(
            card, 2, T("最大漂移"), 0.05, 2.0, g.max_drift_pct,
            lambda v: f"{v:.2f} %",
            lambda v: self._set_global("max_drift_pct", round(v, 2)), 0.05)

        self.trim_row = SliderRow(
            card, 3, T("输入增益"), -24.0, 24.0, g.tap_trim_db,
            lambda v: ("0 dB" if abs(v) < 0.05 else f"{v:+.1f} dB"),
            lambda v: self._set_global("tap_trim_db", round(v, 1)), 0.5)

        ctk.CTkLabel(card, text=T("漂移补偿上限越大越不容易断音，但变调越明显；"
                                  "输入增益用于修正监听源的采集电平差异"),
                     font=F(11), text_color=MUTED
                     ).grid(row=4, column=0, columnspan=3, sticky="w",
                            padx=18, pady=(0, 10))

        # -- 配置存档 ---------------------------------------------------
        prof = ctk.CTkFrame(card, fg_color="transparent")
        prof.grid(row=5, column=0, columnspan=3, sticky="ew", padx=18,
                  pady=(0, 16))
        ctk.CTkLabel(prof, text=T("配置存档"), font=F(13), text_color=MUTED,
                     width=64, anchor="w").pack(side="left")
        self.profile_menu = ctk.CTkOptionMenu(
            prof, values=[T("（无）")], width=180, height=32, font=F(12),
            fg_color=CARD_HI, button_color=CARD_HI, button_hover_color=LINE,
            dropdown_fg_color=CARD, text_color=TEXT)
        self.profile_menu.pack(side="left", padx=(6, 10))
        ctk.CTkButton(prof, text=T("保存为…"), width=84, height=32, corner_radius=9,
                      font=F(12), fg_color=CARD_HI, hover_color=LINE,
                      text_color=TEXT, command=self._save_profile
                      ).pack(side="left")
        ctk.CTkButton(prof, text=T("载入"), width=64, height=32, corner_radius=9,
                      font=F(12), fg_color=CARD_HI, hover_color=LINE,
                      text_color=TEXT, command=self._load_profile
                      ).pack(side="left", padx=6)
        ctk.CTkButton(prof, text=T("删除"), width=64, height=32, corner_radius=9,
                      font=F(12), fg_color="#3a2226", hover_color="#4d2b31",
                      text_color="#e8a0a8", command=self._delete_profile
                      ).pack(side="left")
        self.profile_note = ctk.CTkLabel(card, text="", font=F(11),
                                         text_color=MUTED, anchor="w",
                                         justify="left", wraplength=680)
        self.profile_note.grid(row=6, column=0, columnspan=3, sticky="w",
                               padx=18, pady=(0, 12))
        msg = getattr(self.app, "pending_note", "")
        if msg:
            self.profile_note.configure(text=msg, text_color=OK)
            self.app.pending_note = ""
        self._refresh_profiles()


    def _language_changed(self, label: str) -> None:
        setting = {"中文": "zh", "English": "en"}.get(label, "auto")
        self.app.cfg.language = setting
        i18n.set_language(i18n.resolve(setting))
        try:
            config.save(self.app.cfg)
        except Exception:
            pass
        # this window rebuilds so the change is visible immediately; the main
        # window keeps its language until the next launch
        self.app.pending_note = T("语言已切换，主界面重启后生效")
        self.after(150, self.app._refresh_advanced)

    def _refresh_cable(self) -> None:
        info = virtual_cable.status()
        try:
            if info["installed"]:
                self.cable_status.configure(
                    text=f"{T('已安装')} · {info['device']}", text_color=OK)
                self.btn_cable_install.configure(state="disabled")
                self.btn_cable_remove.configure(state="normal")
            else:
                self.cable_status.configure(
                    text=T("未安装"), text_color=MUTED)
                self.btn_cable_install.configure(state="normal")
                self.btn_cable_remove.configure(state="disabled")
        except Exception:
            pass

    def _install_cable(self) -> None:
        self.btn_cable_install.configure(state="disabled")
        self.cable_status.configure(text=T("正在下载并安装…（请在 UAC 窗口确认）"),
                                    text_color=WARN)

        def done(ok: bool, msg: str) -> None:
            self._refresh_cable()
            if ok:
                self.cable_note.configure(
                    text=T("已安装。向导里选它作为监听源即可。"), text_color=OK)
            else:
                self.cable_note.configure(
                    text=f"{T('安装未完成：')}{msg}", text_color=DANGER)

        self.app.install_cable(done)

    def _remove_cable(self) -> None:
        self.btn_cable_remove.configure(state="disabled")
        self.cable_status.configure(text=T("正在卸载…（请在 UAC 窗口确认）"),
                                    text_color=WARN)

        def done(ok: bool, msg: str) -> None:
            self._refresh_cable()
            if ok:
                self.cable_note.configure(text=T("已卸载。"), text_color=OK)
            else:
                self.cable_note.configure(
                    text=f"{T('卸载未完成：')}{msg}", text_color=DANGER)

        self.app.remove_cable(done)

    def _refresh_profiles(self) -> None:
        names = config.list_profiles()
        try:
            self.profile_menu.configure(values=names or [T("（无）")])
            if names and self.profile_menu.get() not in names:
                self.profile_menu.set(names[0])
            elif not names:
                self.profile_menu.set(T("（无）"))
        except Exception:
            pass

    def _profile_name(self) -> str:
        try:
            name = self.profile_menu.get()
        except Exception:
            return ""
        return "" if name == T("（无）") else name

    def _save_profile(self) -> None:
        dlg = ctk.CTkInputDialog(text=T("给这套配置起个名字（例如：客厅双箱）："),
                                 title=T("保存配置"))
        name = (dlg.get_input() or "").strip()
        if not name:
            return
        try:
            path = config.save_named(self.app.cfg, name)
            self._refresh_profiles()
            self.profile_menu.set(config.list_profiles() and name or name)
            self.profile_note.configure(
                text=f"{T('已保存为「')}{name}」→ {path.name}", text_color=OK)
        except Exception as exc:
            self.profile_note.configure(text=f"{T('保存失败：')}{exc}", text_color=DANGER)

    def _load_profile(self) -> None:
        name = self._profile_name()
        if not name:
            self.profile_note.configure(text=T("还没有可载入的配置"),
                                        text_color=WARN)
            return
        new = config.load_named(name)
        if new is None:
            self.profile_note.configure(text=f"{T('读不到「')}{name}」", text_color=DANGER)
            return
        self.app.apply_config(new)
        self.app.pending_note = f"{T('已载入配置「')}{name}」"
        # rebuilding the window from inside its own callback is fragile;
        # let the event loop do it after this handler returns
        self.after(80, self.app._refresh_advanced)

    def _delete_profile(self) -> None:
        name = self._profile_name()
        if not name:
            return
        try:
            (config.CONFIG_DIR / f"{name}.json").unlink(missing_ok=True)
            self._refresh_profiles()
            self.profile_note.configure(text=f"{T('已删除「')}{name}」", text_color=WARN)
        except Exception as exc:
            self.profile_note.configure(text=f"{T('删除失败：')}{exc}", text_color=DANGER)

    def _set_global(self, field: str, value) -> None:
        setattr(self.app.cfg, field, value)
        self.app.push()

    def _reset(self) -> None:
        for i in (0, 1):
            s = self.app.cfg.sinks[i]
            s.gain_db = 0.0
            s.delay_ms = 0.0
            s.target_ms = 120.0
            s.mute = False
            s.invert = False
            presets.apply(s, "flat")
        self.app.cfg.max_drift_pct = 0.6
        for ed in self.editors:
            rows = ed["rows"]
            s = self.app.cfg.sinks[ed["index"]]
            rows["gain"].set(s.gain_db)
            rows["delay"].set(s.delay_ms)
            rows["target"].set(s.target_ms)
            rows["hpf"].set(s.hpf_hz)
            rows["low"].set(s.low_db)
            rows["mid"].set(s.mid_db)
            rows["high"].set(s.high_db)
            rows["mute"].set(False)
            rows["invert"].set(False)
        self.drift_row.set(0.6)
        self.app.sync_chips()
        self.app.sync_volumes()
        self.app.push()

    def _run_wizard(self) -> None:
        self.destroy()
        self.app.after(60, self.app.open_wizard)

    def refresh_status(self, stats: dict | None) -> None:
        for ed in self.editors:
            idx = ed["index"]
            lbl = ed["rows"]["status"]
            if not stats:
                lbl.configure(text=T("未启动"), text_color=MUTED)
                continue
            s = stats["sinks"][idx]
            if not s["connected"]:
                lbl.configure(text=T("设备未连接，重试中…"), text_color=DANGER)
            else:
                lbl.configure(
                    text=(f"{T('缓冲 ')}{s['fill_ms']:.0f}" + T(" ms   ·   漂移 ")
                           + f"{s['ratio_ppm']:+.0f}" + T(" ppm   ·   欠载 ")
                           + f"{s['underruns']}" + T("   丢块 ")
                           + f"{s['skips']}"),
                    text_color=OK if s["underruns"] == 0 else WARN)


class LayoutWindow(ctk.CTkToplevel):
    """Drag speakers around a room; the app works out delays, levels and pans."""

    CW, CH = 620, 500
    MARGIN = 26

    def __init__(self, app: "App"):
        super().__init__(app)
        self.app = app
        self.title(T("声场布局"))
        self.configure(fg_color=BG)
        center(self, 1120, 780)
        self.transient(app)
        self.after(120, self.lift)
        self.sel = 0
        self._drag: tuple[str, int] | None = None
        self._closing = False

        left = ctk.CTkFrame(self, fg_color=CARD, corner_radius=16)
        left.pack(side="left", fill="both", expand=True, padx=(20, 10), pady=20)
        ctk.CTkLabel(left, text=T("房间"), font=F(15, "bold"), text_color=TEXT
                     ).pack(anchor="w", padx=18, pady=(14, 2))
        ctk.CTkLabel(left, text=T("拖动音箱摆位，拖动十字标记设定听音点"),
                     font=F(11), text_color=MUTED).pack(anchor="w", padx=18)

        self.canvas = tk.Canvas(left, width=self.CW, height=self.CH, bg=BG,
                                highlightthickness=0, cursor="hand2")
        self.canvas.pack(padx=14, pady=12)
        self.canvas.bind("<Button-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)

        right = ctk.CTkFrame(self, fg_color=CARD, corner_radius=16, width=380)
        right.pack(side="left", fill="y", padx=(10, 20), pady=20)
        right.pack_propagate(False)

        ctk.CTkLabel(right, text=T("模式"), font=F(15, "bold"), text_color=TEXT
                     ).pack(anchor="w", padx=18, pady=(16, 4))
        self.mode_menu = ctk.CTkOptionMenu(
            right, values=[T(layout_mod.MODES[k]) for k in layout_mod.MODES],
            height=34, font=F(13), fg_color=CARD_HI, button_color=CARD_HI,
            button_hover_color=LINE, dropdown_fg_color=CARD, text_color=TEXT,
            command=self._mode_changed)
        self.mode_menu.set(T(layout_mod.MODES[self.app.cfg.mode]))
        self.mode_menu.pack(fill="x", padx=18)

        self.auto_delay = ctk.BooleanVar(value=self.app.cfg.auto_delay)
        self.auto_level = ctk.BooleanVar(value=self.app.cfg.auto_level)
        self.orbit = ctk.BooleanVar(value=self.app.cfg.orbit)
        for text, var, slot in ((T("按距离自动对齐"), self.auto_delay, self._toggles),
                                (T("距离远近音量补偿"), self.auto_level, self._toggles),
                                (T("声源自动环绕"), self.orbit, self._toggles)):
            ctk.CTkSwitch(right, text=text, variable=var, font=F(12),
                          progress_color=ACCENT, text_color=MUTED,
                          command=slot).pack(anchor="w", padx=18, pady=4)

        ctk.CTkLabel(right, text=T("音箱"), font=F(15, "bold"), text_color=TEXT
                     ).pack(anchor="w", padx=18, pady=(12, 2))
        self.list_box = ctk.CTkScrollableFrame(right, fg_color="transparent",
                                               height=170)
        self.list_box.pack(fill="x", padx=10, pady=(0, 4))

        ctk.CTkButton(right, text=T("＋ 添加音箱"), height=34, corner_radius=10,
                      font=F(13), fg_color=CARD_HI, hover_color=LINE,
                      text_color=TEXT, command=self._add).pack(fill="x", padx=18,
                                                               pady=(4, 10))

        ctk.CTkLabel(right, text=T("选中音箱"), font=F(13, "bold"), text_color=TEXT
                     ).pack(anchor="w", padx=18)
        self.dev_menu = ctk.CTkOptionMenu(
            right, values=["—"], height=34, font=F(12), fg_color=CARD_HI,
            button_color=CARD_HI, button_hover_color=LINE,
            dropdown_fg_color=CARD, text_color=TEXT, command=self._device_changed)
        self.dev_menu.pack(fill="x", padx=18, pady=(4, 6))

        row = ctk.CTkFrame(right, fg_color="transparent")
        row.pack(fill="x", padx=18)
        ctk.CTkLabel(row, text=T("角色"), font=F(12), text_color=MUTED
                     ).pack(side="left")
        self.role_menu = ctk.CTkOptionMenu(
            row, values=[layout_mod.ROLES[k] for k in layout_mod.ROLES],
            width=110, height=30, font=F(12), fg_color=CARD_HI,
            button_color=CARD_HI, button_hover_color=LINE,
            dropdown_fg_color=CARD, text_color=TEXT, command=self._role_changed)
        self.role_menu.pack(side="right")

        self.info = ctk.CTkLabel(right, text="", font=F(11), text_color=MUTED,
                                 justify="left")
        self.info.pack(anchor="w", padx=18, pady=(8, 4))

        self.btn_del = ctk.CTkButton(right, text=T("删除这只音箱"), height=32,
                                     corner_radius=10, font=F(12),
                                     fg_color="#3a2226", hover_color="#4d2b31",
                                     text_color="#e8a0a8", command=self._remove)
        self.btn_del.pack(fill="x", padx=18, pady=(6, 4))
        self.note = ctk.CTkLabel(right, text="", font=F(11), text_color=WARN,
                                 wraplength=300, justify="left", anchor="w")
        self.note.pack(fill="x", padx=18, pady=(0, 10))

        self._refresh_list()
        self._sync_editor()
        self.redraw()
        self._tick()

    # -- coordinate helpers ---------------------------------------------
    def _scale(self) -> float:
        cfg = self.app.cfg
        return min((self.CW - 2 * self.MARGIN) / max(cfg.room_w, 0.5),
                   (self.CH - 2 * self.MARGIN) / max(cfg.room_h, 0.5))

    def _to_px(self, x: float, y: float) -> tuple[float, float]:
        s = self._scale()
        return self.MARGIN + x * s, self.MARGIN + y * s

    def _to_m(self, px: float, py: float) -> tuple[float, float]:
        s = self._scale()
        cfg = self.app.cfg
        x = (px - self.MARGIN) / s
        y = (py - self.MARGIN) / s
        return (max(0.0, min(cfg.room_w, x)), max(0.0, min(cfg.room_h, y)))

    # -- drawing ---------------------------------------------------------
    def redraw(self) -> None:
        c = self.canvas
        c.delete("all")
        cfg = self.app.cfg
        x0, y0 = self._to_px(0, 0)
        x1, y1 = self._to_px(cfg.room_w, cfg.room_h)
        c.create_rectangle(x0, y0, x1, y1, outline=LINE, width=2, fill="#101318")
        c.create_text((x0 + x1) / 2, y0 - 10, text=T("前（屏幕/舞台）"),
                      fill=MUTED, font=(FAMILY, 10))
        c.create_text((x0 + x1) / 2, y1 + 12, text=T("后"),
                      fill=MUTED, font=(FAMILY, 10))

        lx, ly = self._to_px(cfg.listen_x, cfg.listen_y)
        c.create_line(lx - 9, ly, lx + 9, ly, fill=WARN, width=2)
        c.create_line(lx, ly - 9, lx, ly + 9, fill=WARN, width=2)
        c.create_text(lx, ly + 20, text=T("听音点"), fill=WARN, font=(FAMILY, 10))

        if cfg.mode == "spatial":
            self._draw_source()

        for i, s in enumerate(cfg.sinks):
            px, py = self._to_px(s.x, s.y)
            r = 15 if i == self.sel else 13
            colour = ACCENT if i == self.sel else CARD_HI
            c.create_oval(px - r, py - r, px + r, py + r, fill=colour,
                          outline=ACCENT_H if i == self.sel else LINE, width=2)
            c.create_text(px, py, text=str(i + 1), fill="#ffffff",
                          font=(FAMILY, 11, "bold"))
            label = layout_mod.ROLES.get(s.role, s.role)
            c.create_text(px, py - r - 9, text=label, fill=TEXT,
                          font=(FAMILY, 10))

    def _draw_source(self) -> None:
        cfg = self.app.cfg
        lx, ly = self._to_px(cfg.listen_x, cfg.listen_y)
        s = self._scale()
        a = math.radians(cfg.source_angle)
        sx = lx + math.sin(a) * 0.9 * s
        sy = ly - math.cos(a) * 0.9 * s
        self.canvas.create_line(lx, ly, sx, sy, fill=ACCENT, width=2,
                                dash=(6, 4))
        self.canvas.create_oval(sx - 8, sy - 8, sx + 8, sy + 8,
                                fill=ACCENT, outline="#ffffff", width=1)
        self.canvas.create_text(sx, sy - 16, text=T("声源"), fill=ACCENT,
                                font=(FAMILY, 10, "bold"))

    # -- interaction -----------------------------------------------------
    def _hit(self, px, py):
        cfg = self.app.cfg
        for i, s in enumerate(cfg.sinks):
            sx, sy = self._to_px(s.x, s.y)
            if (px - sx) ** 2 + (py - sy) ** 2 <= 20 ** 2:
                return ("sink", i)
        if cfg.mode == "spatial":
            lx, ly = self._to_px(cfg.listen_x, cfg.listen_y)
            sc = self._scale()
            a = math.radians(cfg.source_angle)
            ax = lx + math.sin(a) * 0.9 * sc
            ay = ly - math.cos(a) * 0.9 * sc
            if (px - ax) ** 2 + (py - ay) ** 2 <= 18 ** 2:
                return ("source", -1)
        lx, ly = self._to_px(cfg.listen_x, cfg.listen_y)
        if (px - lx) ** 2 + (py - ly) ** 2 <= 16 ** 2:
            return ("listen", -1)
        return None

    def _press(self, e) -> None:
        self._drag = self._hit(e.x, e.y)
        if self._drag and self._drag[0] == "sink":
            self.sel = self._drag[1]
            self._refresh_list()
            self._sync_editor()
        self.redraw()

    def _motion(self, e) -> None:
        if not self._drag:
            return
        kind, idx = self._drag
        cfg = self.app.cfg
        x, y = self._to_m(e.x, e.y)
        if kind == "sink":
            cfg.sinks[idx].x, cfg.sinks[idx].y = round(x, 2), round(y, 2)
        elif kind == "listen":
            cfg.listen_x, cfg.listen_y = round(x, 2), round(y, 2)
        else:
            lx, ly = self._to_px(cfg.listen_x, cfg.listen_y)
            cfg.source_angle = round(math.degrees(math.atan2(e.x - lx,
                                                             ly - e.y)), 1)
        layout_mod.apply(cfg)
        self.app.push()
        self.redraw()
        self._sync_editor()

    def _release(self, e) -> None:
        self._drag = None

    # -- controls --------------------------------------------------------
    def _mode_changed(self, label: str) -> None:
        for key, name in layout_mod.MODES.items():
            if T(name) == label:
                self.app.cfg.mode = key
                break
        layout_mod.apply(self.app.cfg)
        self.app.push()
        self.redraw()
        self._sync_editor()

    def _toggles(self) -> None:
        cfg = self.app.cfg
        cfg.auto_delay = bool(self.auto_delay.get())
        cfg.auto_level = bool(self.auto_level.get())
        cfg.orbit = bool(self.orbit.get())
        layout_mod.apply(cfg)
        self.app.push()
        self._sync_editor()

    def _device_changed(self, label: str) -> None:
        dev_id = self.app.label_to_id.get(label)
        dev = next((d for d in self.app.devices if d.id == dev_id), None)
        if dev and self.sel < len(self.app.cfg.sinks):
            self.app.cfg.sinks[self.sel].device_id = dev.id
            self.app.cfg.sinks[self.sel].device_name = dev.name
            self.app.push()
            self._refresh_list()

    def _role_changed(self, label: str) -> None:
        if self.sel >= len(self.app.cfg.sinks):
            return
        for key, name in layout_mod.ROLES.items():
            if name == label:
                self.app.cfg.sinks[self.sel].role = key
                break
        layout_mod.apply(self.app.cfg)
        self.app.push()
        self.redraw()

    def _add(self) -> None:
        if len(self.app.cfg.sinks) >= 8:
            self.note.configure(text=T("最多 8 路输出。"))
            return
        self.note.configure(text="")
        layout_mod.add_sink(self.app.cfg)
        self.sel = len(self.app.cfg.sinks) - 1
        layout_mod.apply(self.app.cfg)
        self.app.push()
        self._refresh_list()
        self._sync_editor()
        self.redraw()

    def _remove(self) -> None:
        if len(self.app.cfg.sinks) <= 2:
            self.note.configure(
                text=T("至少要保留两只音箱——想换掉就改选上面那台设备。\n"
                       "此处只从布局移除，不会解绑 Windows 配对。"))
            return
        self.note.configure(text="")
        del self.app.cfg.sinks[self.sel]
        self.sel = max(0, self.sel - 1)
        layout_mod.apply(self.app.cfg)
        self.app.push()
        self._refresh_list()
        self._sync_editor()
        self.redraw()

    def _refresh_list(self) -> None:
        for w in self.list_box.winfo_children():
            w.destroy()
        for i, s in enumerate(self.app.cfg.sinks):
            name = s.device_name or T("未选择设备")
            btn = ctk.CTkButton(
                self.list_box, text=f"{i + 1}. {name}", anchor="w", height=30,
                font=F(12), corner_radius=8,
                fg_color=ACCENT if i == self.sel else CARD_HI,
                hover_color=ACCENT_H if i == self.sel else LINE,
                text_color="#ffffff" if i == self.sel else MUTED,
                command=lambda k=i: self._select(k))
            btn.pack(fill="x", pady=2)

    def _select(self, i: int) -> None:
        self.sel = i
        self._refresh_list()
        self._sync_editor()
        self.redraw()

    def _sync_editor(self) -> None:
        cfg = self.app.cfg
        if self.sel >= len(cfg.sinks):
            self.sel = 0
        s = cfg.sinks[self.sel]
        labels = [d.label for d in self.app.devices]
        if labels:
            self.dev_menu.configure(values=labels)
            dev = next((d for d in self.app.devices if d.id == s.device_id), None)
            self.dev_menu.set(dev.label if dev else labels[0])
        self.role_menu.set(layout_mod.ROLES.get(s.role, T("全频")))
        dist = layout_mod.distance(cfg, s)
        self.info.configure(
            text=(f"{T('距离 ')}{dist:.2f}" + T(" m    延迟 ")
                  + f"{s.delay_ms:.1f}" + T(" ms    补偿 ")
                  + f"{s.trim_db:+.1f}" + T(" dB\n混合 L ")
                  + f"{s.mix_l:.2f} / R {s.mix_r:.2f}"))

    def _tick(self) -> None:
        if self._closing:
            return
        cfg = self.app.cfg
        if cfg.orbit and cfg.mode == "spatial":
            cfg.source_angle = (cfg.source_angle + 5.0) % 360.0
            layout_mod.apply(cfg)
            self.app.push()
            self.redraw()
            self._sync_editor()
        self.after(120, self._tick)

    def destroy(self) -> None:
        self._closing = True
        super().destroy()


class BluetoothWindow(ctk.CTkToplevel):
    """Paired Bluetooth devices: connect, disconnect, and explain failures."""

    def __init__(self, app: "App"):
        super().__init__(app)
        self.app = app
        self.title(T("蓝牙设备"))
        self.configure(fg_color=BG)
        center(self, 760, 720)
        self.transient(app)
        self.after(120, self.lift)
        self.devices: list = []
        self.sel = 0
        self._busy = False
        self._result: tuple | None = None

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=24, pady=(18, 6))
        ctk.CTkLabel(head, text=T("蓝牙设备"), font=F(20, "bold"),
                     text_color=TEXT).pack(side="left")
        self.lbl_status = ctk.CTkLabel(head, text="", font=F(12), text_color=MUTED)
        self.lbl_status.pack(side="left", padx=12)

        self.list_box = ctk.CTkScrollableFrame(self, fg_color=CARD, corner_radius=14,
                                               height=124)
        self.list_box.pack(fill="x", padx=24, pady=(4, 10))

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=24)
        self.btn_connect = ctk.CTkButton(bar, text=T("连接"), width=100, height=34,
                                         corner_radius=10, font=F(13),
                                         fg_color=ACCENT, hover_color=ACCENT_H,
                                         command=lambda: self._act("connect"))
        self.btn_connect.pack(side="left")
        self.btn_disconnect = ctk.CTkButton(bar, text=T("断开"), width=100, height=34,
                                            corner_radius=10, font=F(13),
                                            fg_color=CARD_HI, hover_color=LINE,
                                            text_color=TEXT,
                                            command=lambda: self._act("disconnect"))
        self.btn_disconnect.pack(side="left", padx=8)
        ctk.CTkButton(bar, text=T("诊断原因"), width=110, height=34, corner_radius=10,
                      font=F(13), fg_color=CARD_HI, hover_color=LINE,
                      text_color=TEXT, command=self._diagnose).pack(side="left")
        self.btn_unpair = ctk.CTkButton(bar, text=T("解除配对"), width=100, height=34,
                                        corner_radius=10, font=F(13),
                                        fg_color="#3a2226", hover_color="#4d2b31",
                                        text_color="#e8a0a8",
                                        command=self._unpair)
        self.btn_unpair.pack(side="left", padx=8)
        self._unpair_armed = False
        ctk.CTkButton(bar, text=T("刷新"), width=80, height=34, corner_radius=10,
                      font=F(13), fg_color=CARD_HI, hover_color=LINE,
                      text_color=TEXT, command=self.refresh).pack(side="right")
        ctk.CTkButton(bar, text=T("系统蓝牙设置"), width=120, height=34,
                      corner_radius=10, font=F(13), fg_color=CARD_HI,
                      hover_color=LINE, text_color=TEXT,
                      command=bt_mod.open_settings).pack(side="right", padx=8)

        ctk.CTkLabel(self, text=T("诊断"), font=F(15, "bold"), text_color=TEXT
                     ).pack(anchor="w", padx=24, pady=(14, 2))
        self.diag = ctk.CTkScrollableFrame(self, fg_color=CARD, corner_radius=14,
                                           height=190)
        self.diag.pack(fill="both", expand=True, padx=24, pady=(2, 18))

        self.refresh()
        self._poll()

    # -- list ------------------------------------------------------------
    def refresh(self) -> None:
        try:
            self.devices = bt_mod.list_devices()
            n_radio = bt_mod.radios()
            running, state = bt_mod.service_running("bthserv")
            self.lbl_status.configure(
                text=f"{T('适配器 ')}{n_radio}{T(' 个 · bthserv ')}{state}",
                text_color=OK if (n_radio and running) else WARN)
        except Exception as exc:
            self.lbl_status.configure(text=f"{T('枚举失败：')}{exc}", text_color=DANGER)
            self.devices = []

        for w in self.list_box.winfo_children():
            w.destroy()
        if not self.devices:
            ctk.CTkLabel(self.list_box,
                         text=T("没有已配对的设备。\n先在「系统蓝牙设置」里配对，再回来连接。"),
                         font=F(12), text_color=MUTED, justify="left"
                         ).pack(anchor="w", padx=12, pady=12)
            return
        self.sel = min(self.sel, len(self.devices) - 1)
        for i, d in enumerate(self.devices):
            dot = "●" if d.connected else "○"
            text = f"{dot}  {d.name}    {d.mac}"
            if not d.authenticated:
                text += T("   （未配对）")
            ctk.CTkButton(
                self.list_box, text=text, anchor="w", height=34, font=F(13),
                corner_radius=8,
                fg_color=ACCENT if i == self.sel else CARD_HI,
                hover_color=ACCENT_H if i == self.sel else LINE,
                text_color="#ffffff" if i == self.sel else
                (MUTED if d.connected else TEXT),
                command=lambda k=i: self._select(k)).pack(fill="x", pady=2, padx=4)

    def _select(self, i: int) -> None:
        self.sel = i
        self.refresh()

    # -- actions ---------------------------------------------------------
    def _current(self):
        if not self.devices:
            return None
        return self.devices[min(self.sel, len(self.devices) - 1)]

    def _act(self, kind: str) -> None:
        dev = self._current()
        if dev is None or self._busy:
            return
        self._busy = True
        self._result = None
        for b in (self.btn_connect, self.btn_disconnect):
            b.configure(state="disabled")
        self._diag_clear()
        verb = T("正在连接 ") if kind == "connect" else T("正在断开 ")
        self._diag_line("warn", f"{T(verb)}{dev.name} …")

        def work():
            try:
                if kind == "connect":
                    ok, log = bt_mod.connect(dev)
                else:
                    ok, log = bt_mod.disconnect(dev)
                self._result = (ok, log)
            except Exception as exc:
                self._result = (False, [f"{T('调用失败：')}{exc}"])

        threading.Thread(target=work, daemon=True).start()

    def _poll(self) -> None:
        try:
            if (self._busy and getattr(self, "_deadline", 0)
                    and time.time() > self._deadline):
                self._busy = False
                self._deadline = 0
                self._refresh()
                self.progress.configure(
                    text=T("等了太久，可能仍在后台执行。可以关闭本窗口后再试一次。"),
                    text_color=WARN)
            if self._result is not None:
                ok, log = self._result
                self._result = None
                self._busy = False
                self.btn_connect.configure(state="normal")
                self.btn_disconnect.configure(state="normal")
                self._diag_clear()
                for line in log:
                    self._diag_line("ok" if ok else "bad", line)
                self.refresh()
        except Exception:
            pass
        try:
            self.after(200, self._poll)
        except Exception:
            pass

    def _unpair(self) -> None:
        """Two-step: the first click arms it, the second really removes it."""
        dev = self._current()
        if dev is None:
            return
        if not self._unpair_armed:
            self._unpair_armed = True
            self.btn_unpair.configure(text=T("再点一次确认"))
            self._diag_clear()
            self._diag_line("warn", f"{T('再点一次就会解除 ')}{dev.name}"
                                    + T(" 的配对。之后需要在系统蓝牙设置里重新配对。"))
            self.after(6000, self._unpair_reset)
            return
        self._unpair_reset()
        ok, msg = bt_mod.remove_pairing(dev)
        self._diag_clear()
        self._diag_line("ok" if ok else "bad", msg)
        self.refresh()

    def _unpair_reset(self) -> None:
        self._unpair_armed = False
        try:
            self.btn_unpair.configure(text=T("解除配对"))
        except Exception:
            pass

    def _diagnose(self) -> None:
        dev = self._current()
        self._diag_clear()
        for level, text in bt_mod.diagnose(dev):
            self._diag_line(level, text)

    def _diag_clear(self) -> None:
        for w in self.diag.winfo_children():
            w.destroy()

    def _diag_line(self, level: str, text: str) -> None:
        colour = {"ok": OK, "warn": WARN, "bad": DANGER}.get(level, MUTED)
        mark = {"ok": "✓", "warn": "!", "bad": "✕"}.get(level, "·")
        ctk.CTkLabel(self.diag, text=f"{mark}  {text}", font=F(12),
                     text_color=colour, justify="left", anchor="w",
                     wraplength=640).pack(anchor="w", padx=10, pady=2)


class VirtualCableWindow(ctk.CTkToplevel):
    """Install / remove the VB-CABLE driver, with the licence caveat spelled out."""

    def __init__(self, app: "App"):
        super().__init__(app)
        self.app = app
        self.title(T("虚拟声卡"))
        self.configure(fg_color=BG)
        center(self, 620, 460)
        self.transient(app)
        self.after(120, self.lift)

        ctk.CTkLabel(self, text=T("虚拟声卡"), font=F(20, "bold"),
                     text_color=TEXT).pack(anchor="w", padx=24, pady=(20, 4))
        ctk.CTkLabel(self, text=T("装一次虚拟声卡，就再也不需要占用一个真实输出当监听源；"
                                  "它不会被拔掉，也不会因为显示器休眠而消失。"),
                     font=F(12), text_color=MUTED, wraplength=560,
                     justify="left").pack(anchor="w", padx=24, pady=(0, 14))

        self.status = ctk.CTkLabel(self, text="", font=F(15, "bold"),
                                   text_color=TEXT)
        self.status.pack(anchor="w", padx=24, pady=(0, 10))

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=24)
        self.btn_install = ctk.CTkButton(
            bar, text=T("安装虚拟声卡"), width=130, height=36, corner_radius=10,
            font=F(13), fg_color=ACCENT, hover_color=ACCENT_H,
            command=self._install)
        self.btn_install.pack(side="left")
        self.btn_remove = ctk.CTkButton(
            bar, text=T("卸载"), width=90, height=36, corner_radius=10,
            font=F(13), fg_color="#3a2226", hover_color="#4d2b31",
            text_color="#e8a0a8", command=self._remove)
        self.btn_remove.pack(side="left", padx=8)

        self.note = ctk.CTkLabel(
            self, text=T("安装包从 vb-audio.com 官方下载（约 1 MB），"
                         "使用 VB-CABLE 自带的 -i/-u 参数以管理员权限执行，"
                         "过程中会弹 UAC。个人使用免费；本程序不打包、不分发该驱动。"),
            font=F(11), text_color=MUTED, wraplength=560, justify="left")
        self.note.pack(anchor="w", padx=24, pady=(14, 6))
        self.progress = ctk.CTkLabel(self, text="", font=F(12), text_color=MUTED,
                                     wraplength=560, justify="left")
        self.progress.pack(anchor="w", padx=24, pady=(0, 10))

        self._refresh()
        self._poll()

    def _refresh(self) -> None:
        info = virtual_cable.status()
        self.installed = info["installed"]
        if self.installed:
            self.status.configure(text=f"{T('已安装')} · {info['device']}",
                                  text_color=OK)
            self.btn_install.configure(state="disabled")
            self.btn_remove.configure(state="normal")
        else:
            self.status.configure(text=T("未安装"), text_color=MUTED)
            self.btn_install.configure(state="normal")
            self.btn_remove.configure(state="disabled")

    def _arm_watchdog(self, seconds: float) -> None:
        self._deadline = time.time() + seconds

    def _install(self) -> None:
        self._busy = True
        self.btn_install.configure(state="disabled")
        self.progress.configure(text=T("正在下载并安装…（请在 UAC 窗口确认）"),
                                text_color=WARN)
        self._arm_watchdog(150.0)
        self.app.install_cable(lambda ok, msg: setattr(self, "_result", (ok, msg)))

    def _remove(self) -> None:
        self._busy = True
        self.btn_remove.configure(state="disabled")
        self.progress.configure(text=T("正在卸载…（请在 UAC 窗口确认）"),
                                text_color=WARN)
        self._arm_watchdog(150.0)
        self.app.remove_cable(lambda ok, msg: setattr(self, "_result", (ok, msg)))

    _result = None

    def _poll(self) -> None:
        try:
            if self._result is not None:
                ok, msg = self._result
                self._result = None
                self._busy = False
                self._refresh()
                if ok:
                    self.progress.configure(
                        text=T("完成。回到向导里选它作为监听源即可。"), text_color=OK)
                elif msg == "cancelled":
                    self.progress.configure(text=T("已取消。"), text_color=WARN)
                else:
                    self.progress.configure(
                        text=f"{T('未完成：')}{msg}", text_color=DANGER)
            self.after(250, self._poll)
        except Exception:
            pass


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.cfg = config.load()
        i18n.set_language(i18n.resolve(self.cfg.language))
        self.bridge: Bridge | None = None
        self.devices: list[devices.RenderDevice] = []
        self.label_to_id: dict[str, str] = {}
        self._orig_tap_mute: bool | None = None
        self._orig_tap_volume: float | None = None
        self._orig_default = ""
        self._default_switched = False
        self._atexit_done = False
        self.advanced: AdvancedWindow | None = None
        self.layout_win: LayoutWindow | None = None
        self.bt_win: BluetoothWindow | None = None
        self.wizard: object | None = None
        self.tray: Tray | None = None
        self._tray_notice = False
        self._chip_buttons: list[dict] = [{}, {}]

        self.title(T("双蓝牙立体声"))
        self.configure(fg_color=BG)
        center(self, 900, 800)
        self.minsize(860, 760)
        self._set_icon()

        self._build_header()
        self._build_global_volume()
        self._build_pager()
        self._build_devices(self.page_control)
        self._build_presets(self.page_control)
        self._build_volumes(self.page_control)
        self._build_monitor()
        self._build_footer()
        self.show_page("monitor")

        self.refresh_devices()
        self._start_tray()
        self._poll()
        if not self.cfg.setup_complete:
            self.after(600, self.open_wizard)

    # -- tray / window lifetime ------------------------------------------
    def _start_tray(self) -> None:
        if not self.cfg.minimize_to_tray:
            return
        try:
            from .paths import resource
            tray = Tray(self, resource("assets/icon.png"))
            if tray.start():
                self.tray = tray
                self.after(1500, self._log_tray_state)
            else:
                self.log_error(f"{T('托盘不可用：')}{tray.error}")
        except Exception as exc:
            self.tray = None
            self.log_error(f"{T('托盘初始化失败：')}{exc}")

    def _log_tray_state(self) -> None:
        """Write the Shell_NotifyIcon outcome to app.log (support-friendly)."""
        try:
            icon = getattr(self.tray, "_icon", None)
            state = {
                "icon_created": icon is not None,
                "shell_visible": bool(getattr(icon, "visible", False)),
                "error": getattr(self.tray, "error", "") or "",
            }
            with (config.CONFIG_DIR / "app.log").open("a", encoding="utf-8") as fh:
                fh.write(f"[{time.strftime('%H:%M:%S')}] tray {state}\n")
        except Exception:
            pass

    def show_window(self) -> None:
        try:
            self.deiconify()
            self.lift()
            self.focus_force()
        except Exception:
            pass

    def hide_window(self) -> None:
        if self.tray is None:
            self.iconify()
            return
        self.withdraw()
        if not self._tray_notice:
            self._tray_notice = True
            self.tray.notify(T("双蓝牙立体声"),
                             T("已最小化到托盘，音频桥继续运行。右键图标可以退出。"))

    def on_close(self) -> None:
        """X button: hide to the tray while the bridge keeps running."""
        if self.tray is not None and self.cfg.minimize_to_tray:
            self.hide_window()
            return
        self.quit_app()

    def quit_app(self) -> None:
        try:
            self.stop()
        except Exception:
            pass
        try:
            if self._default_switched and self._orig_default:
                devices.set_default_render(self._orig_default)
        except Exception:
            pass
        try:
            config.save(self.cfg)
        except Exception:
            pass
        try:
            if self.tray is not None:
                self.tray.stop()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass

    # -- header ----------------------------------------------------------
    def _set_icon(self) -> None:
        try:
            import tkinter as tk
            from .paths import resource
            path = resource("assets/icon.png")
            if path.exists():
                self._icon_img = tk.PhotoImage(file=str(path))
                self.iconphoto(True, self._icon_img)
        except Exception:
            pass

    # -- pages -----------------------------------------------------------
    # -- global volume ---------------------------------------------------
    def _build_global_volume(self) -> None:
        """One volume for the whole app, bound to the system volume of the tap.

        It lives outside the pages because it applies to everything: the tap
        endpoint is the device the keyboard volume keys move, so binding these
        two together is what makes the keys work at all.
        """
        bar = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14)
        bar.pack(fill="x", padx=26, pady=(8, 2))
        ctk.CTkLabel(bar, text=T("音量"), font=F(13), text_color=MUTED,
                     width=44, anchor="w").pack(side="left", padx=(16, 4))
        start = int(getattr(self.cfg, "volume_pct", 100) or 100)
        self._vol_ready = False
        self._vol_syncing = False

        self.gvol = ctk.CTkSlider(
            bar, from_=0, to=100, height=16, corner_radius=8,
            button_color=ACCENT, button_hover_color=ACCENT_H,
            progress_color=ACCENT, fg_color=CARD_HI,
            command=self._on_volume)
        self.gvol.set(start)
        self.gvol.pack(side="left", fill="x", expand=True, padx=(6, 10), pady=12)
        self.gvol_label = ctk.CTkLabel(bar, text=f"{start}%", font=F(13, "bold"),
                                       text_color=TEXT, width=52, anchor="e")
        self.gvol_label.pack(side="left", padx=(0, 8))
        self.gvol_note = ctk.CTkLabel(bar, text=T("音量键也能用"), font=F(10),
                                      text_color=MUTED, width=86, anchor="w")
        self.gvol_note.pack(side="left", padx=(0, 14))
        self._vol_at = 0.0
        self._vol_sync_at = 0.0
        self._vol_ready = True

    def _on_volume(self, value: float) -> None:
        """Slider moved: apply the app-side gain (no endpoint writes)."""
        pct = max(0, min(100, int(round(float(value)))))
        self.gvol_label.configure(text=f"{pct}%")
        if not getattr(self, "_vol_ready", False):
            return
        self.cfg.volume_pct = pct
        if self.bridge is not None and self.bridge.running:
            try:
                self.bridge.set_volume_pct(float(pct))
            except Exception:
                pass
        self._save_volume()

    def _poll_tap_volume(self) -> None:
        """Treat the tap's endpoint volume as a volume *input*.

        The tap is held at 100 % so the capture level stays repeatable, which
        would make the keyboard keys do nothing.  So instead: watch for a
        change, adopt it as the app volume, and put the endpoint straight back.
        """
        tap = self.cfg.tap_device_id
        if not tap or not (self.bridge and self.bridge.running):
            return
        vol = devices.get_volume(tap)
        if vol is None:
            return
        if abs(float(vol) - 1.0) <= 0.03:
            return
        pct = int(round(float(vol) * 100.0))
        self._set_volume_pct(pct)
        try:
            devices.set_volume(tap, 1.0)      # restore the stable capture level
        except Exception:
            pass

    def _set_volume_pct(self, pct: int) -> None:
        pct = max(0, min(100, int(pct)))
        self.cfg.volume_pct = pct
        self._vol_ready = False
        try:
            self.gvol.set(pct)
        finally:
            self._vol_ready = True
        self.gvol_label.configure(text=f"{pct}%")
        if self.bridge is not None and self.bridge.running:
            try:
                self.bridge.set_volume_pct(float(pct))
            except Exception:
                pass
        self._save_volume()

    def _save_volume(self) -> None:
        try:
            config.save(self.cfg)
        except Exception:
            pass

    def _build_pager(self) -> None:
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=26, pady=(2, 0))
        self.page_switch = ctk.CTkSegmentedButton(
            bar, values=[T("监听"), T("控制")], height=30,
            font=F(13), command=self._on_page,
            fg_color=CARD, selected_color=ACCENT, selected_hover_color=ACCENT_H,
            unselected_color=CARD, unselected_hover_color=CARD_HI,
            text_color=TEXT)
        self.page_switch.pack(side="left")
        # a fixed host keeps the pages above the footer whatever order they
        # are packed in
        self.page_host = ctk.CTkFrame(self, fg_color="transparent")
        self.page_host.pack(fill="both", expand=True)
        self.page_monitor = ctk.CTkFrame(self.page_host, fg_color="transparent")
        self.page_control = ctk.CTkFrame(self.page_host, fg_color="transparent")

    def _on_page(self, label: str) -> None:
        self.show_page("monitor" if label == T("监听") else "control")

    def show_page(self, name: str) -> None:
        for frame in (self.page_monitor, self.page_control):
            frame.pack_forget()
        target = self.page_monitor if name == "monitor" else self.page_control
        target.pack(fill="both", expand=True)
        try:
            self.page_switch.set(T("监听") if name == "monitor" else T("控制"))
        except Exception:
            pass

    # -- monitor page: scrolling waterfall ---------------------------------
    _VIZ_COLS = 320            # time slices kept in history
    _DB_FLOOR = -78.0
    _DB_CEIL = -12.0

    def _build_monitor(self) -> None:
        page = self.page_monitor
        card = ctk.CTkFrame(page, fg_color=CARD, corner_radius=18)
        card.pack(fill="both", expand=True, padx=26, pady=9)

        head = ctk.CTkFrame(card, fg_color="transparent")
        head.pack(fill="x", padx=20, pady=(16, 4))
        ctk.CTkLabel(head, text=T("采集频谱"), font=F(15, "bold"),
                     text_color=TEXT).pack(side="left")
        self.spec_peak = ctk.CTkLabel(head, text="", font=F(12), text_color=MUTED)
        self.spec_peak.pack(side="right")

        self.viz = tk.Canvas(card, bg=CARD, highlightthickness=0, height=420)
        self.viz.pack(fill="both", expand=True, padx=16, pady=(2, 6))
        self.viz.bind("<Configure>", self._viz_resize)

        self.spec_status = ctk.CTkLabel(card, text="", font=F(11),
                                        text_color=MUTED, anchor="w")
        self.spec_status.pack(anchor="w", padx=20, pady=(0, 14))

        self._viz_lut = self._make_lut()
        self._viz_hist = np.full((bridge_bins := 64, self._VIZ_COLS),
                                 self._DB_FLOOR, dtype=np.float32)
        self._viz_photo = None
        self._viz_size = (0, 0)
        self._viz_tick()

    @staticmethod
    def _make_lut() -> np.ndarray:
        """Dark blue -> teal -> amber ramp, the usual waterfall palette."""
        stops = ((0.00, (8, 10, 20)), (0.20, (20, 40, 110)),
                 (0.42, (0, 110, 170)), (0.62, (40, 190, 150)),
                 (0.80, (250, 190, 60)), (1.00, (255, 245, 210)))
        lut = np.zeros((256, 3), dtype=np.uint8)
        for i in range(256):
            t = i / 255.0
            for k in range(len(stops) - 1):
                t0, c0 = stops[k]
                t1, c1 = stops[k + 1]
                if t0 <= t <= t1:
                    f = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
                    lut[i] = [int(c0[j] + (c1[j] - c0[j]) * f) for j in range(3)]
                    break
        return lut

    def _viz_resize(self, event=None) -> None:
        if event is not None:
            self._viz_size = (max(64, event.width), max(64, event.height))
        self._viz_photo = None
        self._draw_freq_labels()

    def _draw_freq_labels(self) -> None:
        c = getattr(self, "viz", None)
        if c is None:
            return
        w, h = self._viz_size
        if w < 32 or h < 32:
            return
        c.delete("grid")
        for freq in (60, 250, 1000, 4000, 16000):
            t = (np.log10(freq) - np.log10(40)) / (np.log10(16000) - np.log10(40))
            y = h - 6 - t * (h - 12)
            c.create_line(0, y, w, y, fill="#2a2f3a", tags="grid")
            label_y = min(max(y - 8, 10), h - 10)
            c.create_text(6, label_y, anchor="w", text=f"{freq} Hz",
                          fill="#8d97a8", font=(FAMILY, 9), tags="grid")

    def _viz_tick(self) -> None:
        try:
            running = self.bridge is not None and self.bridge.running
            spectrum = None
            peak = 0.0
            if running:
                cap = self.bridge.stats()["capture"]
                if cap.get("connected"):
                    spectrum = cap.get("spectrum")
                    peak = float(cap.get("peak") or 0.0)
            if spectrum is None:
                spectrum = [self._DB_FLOOR] * 64

            # scroll one column left and append the newest slice
            self._viz_hist[:, :-1] = self._viz_hist[:, 1:]
            self._viz_hist[:, -1] = np.clip(spectrum, self._DB_FLOOR, self._DB_CEIL)
            self._render_waterfall()

            if hasattr(self, "spec_peak"):
                if running:
                    self.spec_peak.configure(text=f"{T('输入峰值 ')}{peak:.2f}",
                                             text_color=MUTED)
                    self.spec_status.configure(
                        text=f"{T('监听源  ')}{self.cfg.tap_device_name}")
                else:
                    self.spec_peak.configure(text=T("未启动"), text_color=WARN)
                    self.spec_status.configure(text="")
        except Exception:
            pass
        try:
            self.after(40, self._viz_tick)
        except Exception:
            pass

    def _render_waterfall(self) -> None:
        c = getattr(self, "viz", None)
        if c is None:
            return
        w, h = self._viz_size
        if w < 32 or h < 32:
            return
        span = self._DB_CEIL - self._DB_FLOOR
        idx = ((self._viz_hist - self._DB_FLOOR) / span * 255.0)
        idx = np.clip(idx, 0, 255).astype(np.uint8)
        # rows are frequency (bass at the bottom after the flip), columns time
        rgb = self._viz_lut[idx[::-1]]              # (64 rows, cols, 3)
        img = Image.fromarray(np.ascontiguousarray(rgb)).resize(
            (w, h), Image.BILINEAR)
        if self._viz_photo is None:
            self._viz_photo = ImageTk.PhotoImage(img)
            c.delete("water")
            c.create_image(0, 0, anchor="nw", image=self._viz_photo,
                           tags="water")
            c.tag_lower("water")
        else:
            self._viz_photo.paste(img)

    def _build_header(self) -> None:
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=26, pady=(22, 12))

        left = ctk.CTkFrame(head, fg_color="transparent")
        left.pack(side="left")
        ctk.CTkLabel(left, text=T("双蓝牙立体声"), font=F(24, "bold"),
                     text_color=TEXT).pack(anchor="w")
        ctk.CTkLabel(left, text=T("把两只音箱变成一对真正的左右声道（蓝牙 / USB / 3.5mm）"),
                     font=F(12), text_color=MUTED).pack(anchor="w", pady=(2, 0))

        right = ctk.CTkFrame(head, fg_color="transparent")
        right.pack(side="right")
        self.pill = ctk.CTkLabel(right, text=T("已停止"), font=F(12, "bold"),
                                 text_color=MUTED, fg_color=CARD_HI,
                                 corner_radius=13, width=84, height=28)
        self.pill.pack(side="left", padx=(0, 12))
        self.btn_run = ctk.CTkButton(right, text=T("启动"), width=124, height=42,
                                     corner_radius=13, font=F(15, "bold"),
                                     fg_color=ACCENT, hover_color=ACCENT_H,
                                     text_color="#ffffff", command=self.toggle)
        self.btn_run.pack(side="left")

    # -- devices ---------------------------------------------------------
    def _build_devices(self, parent=None) -> None:
        host = parent or self
        card = ctk.CTkFrame(host, fg_color=CARD, corner_radius=18)
        card.pack(fill="x", padx=26, pady=9)
        card.columnconfigure(1, weight=1)

        ctk.CTkLabel(card, text=T("设备"), font=F(15, "bold"), text_color=TEXT
                     ).grid(row=0, column=0, columnspan=3, sticky="w",
                            padx=20, pady=(16, 6))

        self.tap_menu = self._device_row(card, 1, T("监听源"), self._on_tap)
        self.btn_default = ctk.CTkButton(
            card, text=T("设为默认输出"), width=118, height=34, corner_radius=10,
            font=F(12), fg_color=CARD_HI, hover_color=LINE, text_color=TEXT,
            command=self.switch_default)
        self.btn_default.grid(row=1, column=2, padx=(8, 20), pady=5)

        self.sink_menus = [
            self._device_row(card, 2, T("左声道"), lambda v, i=0: self._on_sink(i, v)),
            self._device_row(card, 3, T("右声道"), lambda v, i=1: self._on_sink(i, v)),
        ]

        ctk.CTkLabel(card, text=T("声音先进入监听源（会被静音），再由程序按声道分发"),
                     font=F(11), text_color=MUTED
                     ).grid(row=4, column=0, columnspan=2, sticky="w",
                            padx=20, pady=(2, 16))
        ctk.CTkButton(card, text=T("蓝牙设备…"), width=104, height=30,
                      corner_radius=9, font=F(12), fg_color=CARD_HI,
                      hover_color=LINE, text_color=TEXT,
                      command=self.open_bt
                      ).grid(row=4, column=2, sticky="e", padx=(0, 20),
                             pady=(2, 16))

    def _device_row(self, parent, row: int, label: str, cmd) -> ctk.CTkOptionMenu:
        ctk.CTkLabel(parent, text=label, font=F(13), text_color=MUTED,
                     width=58, anchor="w").grid(row=row, column=0, sticky="w",
                                                padx=(20, 10), pady=5)
        menu = ctk.CTkOptionMenu(
            parent, values=["—"], width=430, height=36, font=F(13),
            fg_color=CARD_HI, button_color=CARD_HI, button_hover_color=LINE,
            dropdown_fg_color=CARD, dropdown_hover_color=CARD_HI,
            text_color=TEXT, anchor="w", command=cmd)
        menu.grid(row=row, column=1, sticky="ew", pady=5)
        return menu

    # -- presets ---------------------------------------------------------
    def _build_presets(self, parent=None) -> None:
        host = parent or self
        card = ctk.CTkFrame(host, fg_color=CARD, corner_radius=18)
        card.pack(fill="x", padx=26, pady=9)

        top = ctk.CTkFrame(card, fg_color="transparent")
        top.pack(fill="x", padx=20, pady=(16, 4))
        ctk.CTkLabel(top, text=T("音色预设"), font=F(15, "bold"),
                     text_color=TEXT).pack(side="left")
        ctk.CTkLabel(top, text=T("点一下就应用"), font=F(11), text_color=MUTED
                     ).pack(side="left", padx=10)
        self.link_var = ctk.BooleanVar(value=True)
        ctk.CTkSwitch(top, text=T("左右联动"), variable=self.link_var, font=F(12),
                      progress_color=ACCENT, width=96,
                      text_color=MUTED).pack(side="right")

        self.preset_rows = []
        for i, side in enumerate((T("左"), T("右"))):
            row = ctk.CTkFrame(card, fg_color="transparent")
            row.pack(fill="x", padx=20, pady=(4, 4 if i == 0 else 16))
            ctk.CTkLabel(row, text=side, font=F(13, "bold"), text_color=MUTED,
                         width=22).pack(side="left", padx=(0, 8))
            for p in presets.PRESETS:
                btn = ctk.CTkButton(
                    row, text=T(p.name), width=88, height=34, corner_radius=17,
                    font=F(13), fg_color=CARD_HI, hover_color=LINE,
                    text_color=MUTED,
                    command=lambda k=p.key, idx=i: self.choose_preset(idx, k))
                btn.pack(side="left", padx=4)
                self._chip_buttons[i][p.key] = btn
            self.preset_rows.append(row)

    def choose_preset(self, idx: int, key: str) -> None:
        presets.apply(self.cfg.sinks[idx], key)
        if self.link_var.get():
            other = 1 - idx
            presets.apply(self.cfg.sinks[other], key)
        self.sync_chips()
        self._refresh_advanced()
        self.push()

    def sync_chips(self) -> None:
        for i in (0, 1):
            current = presets.match(self.cfg.sinks[i])
            for key, btn in self._chip_buttons[i].items():
                if key == current:
                    btn.configure(fg_color=ACCENT, text_color="#ffffff",
                                  hover_color=ACCENT_H)
                else:
                    btn.configure(fg_color=CARD_HI, text_color=MUTED,
                                  hover_color=LINE)

    # -- volumes ---------------------------------------------------------
    def _build_volumes(self, parent=None) -> None:
        host = parent or self
        card = ctk.CTkFrame(host, fg_color=CARD, corner_radius=18)
        card.pack(fill="x", padx=26, pady=9)
        card.columnconfigure(1, weight=1)

        top = ctk.CTkFrame(card, fg_color="transparent")
        top.grid(row=0, column=0, columnspan=3, sticky="ew", padx=20, pady=(16, 2))
        ctk.CTkLabel(top, text=T("音量与对齐"), font=F(15, "bold"),
                     text_color=TEXT).pack(side="left")
        self.align_btn = ctk.CTkButton(
            top, text=T("对齐校准"), width=112, height=32, corner_radius=10,
            font=F(13, "bold"), fg_color=ACCENT, hover_color=ACCENT_H,
            command=self.align_everything)
        self.align_btn.pack(side="right")

        self.balance_note = ctk.CTkLabel(
            card, text=T("一次校准左右声道的时间差和响度差：会播放两遍小星星（最多两轮），"
                         "然后自动补偿。只往安静的一侧看齐，不会突然变响。"),
            font=F(11), text_color=MUTED, anchor="w", justify="left",
            wraplength=620)
        self.balance_note.grid(row=1, column=0, columnspan=3, sticky="w",
                               padx=20, pady=(10, 14))

    def align_everything(self) -> None:
        """One button: measure the latency difference and the level difference."""
        cfg = self.cfg
        if not cfg.tap_device_id or not cfg.sinks[0].device_id or not cfg.sinks[1].device_id:
            self.balance_note.configure(text=T("先把监听源和两只音箱选好"),
                                        text_color=WARN)
            return
        mics = measure.microphones()
        if not mics:
            # no microphone: fall back to the click test the user can judge by ear
            self.balance_note.configure(
                text=T("没有麦克风，改用耳朵听：两只音箱会各响一下，听到两声就拖延迟。"),
                text_color=WARN)
            self.click_test()
            return
        if not (self.bridge and self.bridge.running):
            self.balance_note.configure(text=T("先启动音频桥"), text_color=WARN)
            return

        mic_id = mics[0][0]
        for mid, name in mics:
            if "realtek" in name.lower() or "麦克风" in name:
                mic_id = mid
                break

        self._align_busy = True
        self._align_result = None
        self.align_btn.configure(state="disabled", text=T("测量中…"))
        self.balance_note.configure(
            text=T("正在测量：播放两遍小星星并录音（最多两轮）…"), text_color=WARN)

        def progress(round_no: int, total: int) -> None:
            try:
                self.after(0, lambda: self.balance_note.configure(
                    text=f"{T('正在测量（第 ')}{round_no}{T(' 轮 / 共 ')}"
                         f"{total}{T(' 轮）…')}", text_color=WARN))
            except Exception:
                pass

        def work() -> None:
            devices.com_init()
            try:
                result = measure.measure(cfg.tap_device_id, cfg.sinks[0].device_id,
                                         cfg.sinks[1].device_id, mic_id,
                                         max_runs=2, on_progress=progress)
            except Exception as exc:
                result = {"error": str(exc)}
            finally:
                devices.com_uninit()
            self._align_result = result
            try:
                self.after(0, self._align_done)
            except Exception:
                pass

        threading.Thread(target=work, daemon=True).start()

    def _align_done(self) -> None:
        result = self._align_result or {}
        self._align_result = None
        self._align_busy = False
        self.align_btn.configure(state="normal", text=T("对齐校准"))
        if result.get("error") or result.get("delta_ms") is None:
            reason = result.get("error") or ""
            self.balance_note.configure(
                text=f"{T('没测准：')}{self._measure_reason(reason)}", text_color=DANGER)
            return

        cfg = self.cfg
        delta = float(result["delta_ms"])
        measure.apply(cfg, delta)

        peaks = result.get("peaks") or [0.0, 0.0]
        level_msg = ""
        if peaks[0] > 0 and peaks[1] > 0:
            delta_db = 20.0 * math.log10(peaks[0] / peaks[1])
            if abs(delta_db) >= 1.0:
                if delta_db > 0:
                    cfg.sinks[0].gain_db = round(max(-40.0, cfg.sinks[0].gain_db - delta_db), 2)
                else:
                    cfg.sinks[1].gain_db = round(max(-40.0, cfg.sinks[1].gain_db + delta_db), 2)
                level_msg = f"，{T('响度修正 ')}{abs(delta_db):.1f}{T(' dB')}"
        self.push()

        side = T("右声道慢 ") if delta >= 0 else T("左声道慢 ")
        caveat = T("，结果有波动") if result.get("uncertain") else ""
        self.balance_note.configure(
            text=(f"{T('已完成：')}{side}{abs(delta):.0f}{T(' ms')}{level_msg}"
                  f"（{T('离散 ')}±{float(result.get('spread_ms') or 0):.1f} ms{caveat}）"),
            text_color=OK)

    def _measure_reason(self, code: str) -> str:
        if code == "unstable":
            return T("两次结果对不上，环境噪声可能太大，可以重试")
        if code == "clicks not detected":
            return T("没听到拍点，确认两只音箱在响、麦克风能收到")
        return code or T("未知原因")

    def sync_volumes(self) -> None:
        """The global volume bar is driven by the system volume, not here."""
        pass

    # -- footer ----------------------------------------------------------
    def _build_footer(self) -> None:
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=26, pady=(6, 20))

        info = ctk.CTkFrame(bar, fg_color="transparent")
        info.pack(side="left", fill="x", expand=True)

        self.lbl_cap = ctk.CTkLabel(info, text=T("采集  —"), font=F(12),
                                    text_color=MUTED, anchor="w")
        self.lbl_cap.pack(anchor="w")
        self.meter = ctk.CTkProgressBar(info, height=5, corner_radius=3,
                                        progress_color=OK, fg_color=CARD_HI,
                                        width=260)
        self.meter.set(0)
        self.meter.pack(anchor="w", pady=(6, 8))

        self.lbl_state = ctk.CTkLabel(info, text=T("未启动"), font=F(12),
                                      text_color=MUTED, anchor="w")
        self.lbl_state.pack(anchor="w")

        ctk.CTkButton(bar, text=T("高级设置"), width=112, height=38, corner_radius=10,
                      font=F(13), fg_color=CARD_HI, hover_color=LINE,
                      text_color=TEXT, command=self.open_advanced).pack(side="right")
        ctk.CTkButton(bar, text=T("声场布局"), width=112, height=38, corner_radius=10,
                      font=F(13), fg_color=CARD_HI, hover_color=LINE,
                      text_color=TEXT, command=self.open_layout
                      ).pack(side="right", padx=(0, 10))

    # -- device plumbing -------------------------------------------------
    def refresh_devices(self) -> None:
        try:
            self.devices = devices.list_render_devices()
        except Exception as exc:
            self.log_error(f"{T('枚举设备失败: ')}{exc}")
            return
        labels = [d.label for d in self.devices]
        sink_labels = [d.label for d in self.devices if not d.is_virtual_cable]
        self.label_to_id = {d.label: d.id for d in self.devices}
        if not labels:
            return

        self.tap_menu.configure(values=labels)
        for menu in self.sink_menus:
            menu.configure(values=sink_labels)

        tap = next((d for d in self.devices if d.id == self.cfg.tap_device_id), None)
        if tap is None:
            sink_ids = {s.device_id for s in self.cfg.sinks if s.device_id}
            tap = (next((d for d in self.devices
                         if d.is_virtual_cable and d.id not in sink_ids), None)
                   or next((d for d in self.devices if d.id not in sink_ids),
                           self.devices[0]))
        self._select_tap(tap)

        candidates = [d for d in self.devices
                      if d.is_selectable and not d.is_virtual_cable]
        used: set[str] = set()
        for i, menu in enumerate(self.sink_menus):
            cur = next((d for d in self.devices if d.id == self.cfg.sinks[i].device_id), None)
            if cur is None or cur.id in used:
                cur = next((d for d in candidates if d.id not in used), None)
            if cur is not None:
                used.add(cur.id)
                self._select_sink(i, cur)

        self.sync_chips()
        self.sync_volumes()

    def _select_tap(self, dev: devices.RenderDevice) -> None:
        self.cfg.tap_device_id = dev.id
        self.cfg.tap_device_name = dev.name
        self.tap_menu.set(dev.label)

    def _select_sink(self, idx: int, dev: devices.RenderDevice) -> None:
        self.cfg.sinks[idx].device_id = dev.id
        self.cfg.sinks[idx].device_name = dev.name
        self.sink_menus[idx].set(dev.label)

    def _on_tap(self, label: str) -> None:
        dev_id = self.label_to_id.get(label)
        dev = next((d for d in self.devices if d.id == dev_id), None)
        if dev:
            self._select_tap(dev)
            self.push()

    def _on_sink(self, idx: int, label: str) -> None:
        dev_id = self.label_to_id.get(label)
        dev = next((d for d in self.devices if d.id == dev_id), None)
        if dev:
            self._select_sink(idx, dev)
            self._refresh_advanced()
            self.push()

    # -- run control -----------------------------------------------------
    def push(self) -> None:
        if self.bridge is not None:
            try:
                self.bridge.apply(self.cfg)
            except Exception as exc:
                self.log_error(f"{T('应用配置失败: ')}{exc}")

    def toggle(self) -> None:
        if self.bridge is not None and self.bridge.running:
            self.stop()
        else:
            self.start()

    def start(self) -> None:
        if not self.cfg.tap_device_id:
            self.log_error(T("请先选择监听源设备"))
            return
        a, b = self.cfg.sinks[0], self.cfg.sinks[1]
        used = [s.device_id for s in self.cfg.sinks if s.device_id]
        if len(set(used)) != len(used):
            self.log_error(T("有两只音箱选了同一个设备"))
            return
        self._apply_tap_mute()
        if not self._atexit_done:
            atexit.register(self._emergency_restore)
            self._atexit_done = True
        try:
            self.bridge = Bridge(self.cfg)
            self.bridge.set_volume_pct(float(getattr(self.cfg, "volume_pct", 100)))
            self.bridge.start()
        except Exception:
            self.log_error(T("启动失败：\n") + traceback.format_exc(limit=3))
            return
        self.btn_run.configure(text=T("停止"), fg_color=CARD_HI, hover_color=LINE,
                               text_color=TEXT)
        self.pill.configure(text=T("运行中"), text_color=OK)
        self.lbl_state.configure(text=T("运行中"), text_color=OK)
        if self.tray is not None:
            self.tray.refresh()

    def stop(self) -> None:
        if self.bridge is not None:
            self.bridge.stop()
        self.btn_run.configure(text=T("启动"), fg_color=ACCENT,
                               hover_color=ACCENT_H, text_color="#ffffff")
        self.pill.configure(text=T("已停止"), text_color=MUTED)
        self.lbl_state.configure(text=T("已停止"), text_color=MUTED)
        self.meter.set(0)
        self._restore_tap()
        if self.tray is not None:
            self.tray.refresh()

    def _apply_tap_mute(self) -> None:
        if not self.cfg.tap_device_id:
            return
        self._orig_tap_mute = devices.get_mute(self.cfg.tap_device_id)
        devices.set_mute(self.cfg.tap_device_id, True)
        if self.cfg.tap_volume_lock:
            if self._orig_tap_volume is None:
                self._orig_tap_volume = devices.get_volume(self.cfg.tap_device_id)
            devices.set_volume(self.cfg.tap_device_id, 1.0)

    def _restore_tap(self) -> None:
        dev = self.cfg.tap_device_id
        if not dev:
            return
        if self._orig_tap_volume is not None:
            devices.set_volume(dev, self._orig_tap_volume)
            self._orig_tap_volume = None
        if self._orig_tap_mute is not None:
            devices.set_mute(dev, bool(self._orig_tap_mute))
            self._orig_tap_mute = None

    def _emergency_restore(self) -> None:
        try:
            self._restore_tap()
            if self._default_switched and self._orig_default:
                devices.set_default_render(self._orig_default)
        except Exception:
            pass

    def switch_default(self) -> None:
        if not self.cfg.tap_device_id:
            return
        if not self._default_switched:
            self._orig_default = devices.get_default_render_id() or ""
        self._default_switched = devices.set_default_render(self.cfg.tap_device_id)
        if self._default_switched:
            self.btn_default.configure(text=T("已切换"), fg_color=CARD, text_color=OK)

    def click_test(self) -> None:
        if self.bridge is not None and self.bridge.running:
            self.bridge.fire_click()

    # -- advanced window -------------------------------------------------
    def open_advanced(self) -> None:
        if self.advanced is not None and self.advanced.winfo_exists():
            self.advanced.lift()
            return
        self.advanced = AdvancedWindow(self)

    def _refresh_advanced(self) -> None:
        if self.advanced is not None and self.advanced.winfo_exists():
            self.advanced.destroy()
            self.advanced = AdvancedWindow(self)

    def open_layout(self) -> None:
        if self.layout_win is not None and self.layout_win.winfo_exists():
            self.layout_win.lift()
            return
        self.layout_win = LayoutWindow(self)

    def apply_config(self, new: config.BridgeConfig) -> None:
        """Copy a loaded profile into the live config, in place.

        Mutating in place matters: widget callbacks captured the old
        SinkConfig objects, and the engine keeps references too.
        """
        import dataclasses
        old = self.cfg
        for f in dataclasses.fields(config.BridgeConfig):
            if f.name == "sinks":
                continue
            setattr(old, f.name, getattr(new, f.name))
        if len(old.sinks) == len(new.sinks):
            for a, b in zip(old.sinks, new.sinks):
                for f in dataclasses.fields(config.SinkConfig):
                    setattr(a, f.name, getattr(b, f.name))
        else:
            old.sinks = new.sinks
        try:
            self.refresh_devices()
            self.sync_chips()
            self.sync_volumes()
            self.push()
        except Exception:
            pass

    # -- 虚拟声卡管理 ----------------------------------------------------
    def install_cable(self, done=None) -> None:
        """Download + install VB-CABLE after an explicit confirmation."""
        from tkinter import messagebox

        if virtual_cable.installed():
            if done:
                done(True, "already")
            return
        if not messagebox.askyesno(
                T("安装虚拟声卡"),
                T("将从 vb-audio.com 下载 VB-CABLE（约 1 MB 的第三方驱动，个人使用免费），"
                  "并以管理员权限运行它的安装程序。\n\n"
                  "过程中会弹出 Windows 的 UAC 授权窗口——这是安装驱动必需的。\n"
                  "安装完成后可以随时在本程序里卸载。\n\n确定继续吗？")):
            if done:
                done(False, "cancelled")
            return

        def work() -> None:
            # pycaw/soundcard need COM on this thread; without it the device
            # scan raises and the UI would sit on "installing" forever
            devices.com_init()
            try:
                ok, msg = virtual_cable.install()
            except Exception as exc:
                ok, msg = False, f"{type(exc).__name__}: {exc}"
            finally:
                devices.com_uninit()
            try:
                self.after(0, lambda: (self.refresh_devices(),
                                       done and done(ok, msg)))
            except Exception:
                pass

        threading.Thread(target=work, daemon=True).start()

    def remove_cable(self, done=None) -> None:
        from tkinter import messagebox

        if not virtual_cable.installed():
            if done:
                done(True, "absent")
            return
        if not messagebox.askyesno(
                T("卸载虚拟声卡"),
                T("将运行 VB-CABLE 自带的卸载程序（同样会弹 UAC）。\n\n"
                  "如果你正在用它当监听源，卸载后需要重新选一个监听源。\n\n确定继续吗？")):
            if done:
                done(False, "cancelled")
            return

        def work() -> None:
            devices.com_init()
            try:
                ok, msg = virtual_cable.uninstall()
            except Exception as exc:
                ok, msg = False, f"{type(exc).__name__}: {exc}"
            finally:
                devices.com_uninit()
            try:
                self.after(0, lambda: (self.refresh_devices(),
                                       done and done(ok, msg)))
            except Exception:
                pass

        threading.Thread(target=work, daemon=True).start()

    def open_cable(self) -> None:
        if getattr(self, "cable_win", None) is not None and self.cable_win.winfo_exists():
            self.cable_win.lift()
            return
        self.cable_win = VirtualCableWindow(self)

    def open_bt(self) -> None:
        if self.bt_win is not None and self.bt_win.winfo_exists():
            self.bt_win.lift()
            return
        self.bt_win = BluetoothWindow(self)

    def open_wizard(self) -> None:
        from .wizard import Wizard
        try:
            if self.wizard is not None and self.wizard.winfo_exists():
                self.wizard.lift()
                return
        except Exception:
            pass
        self.wizard = Wizard(self)
        self.show_window()

    # -- misc ------------------------------------------------------------
    def log_error(self, msg: str) -> None:
        try:
            (config.CONFIG_DIR / "app.log").open("a", encoding="utf-8").write(
                f"[{time.strftime('%H:%M:%S')}] {msg}\n")
        except Exception:
            pass
        self.lbl_state.configure(text=msg.splitlines()[0][:70], text_color=DANGER)

    def _poll(self) -> None:
        try:
            running = self.bridge is not None and self.bridge.running
            st = self.bridge.stats() if running else None
            bands = None
            if st and st["capture"]["connected"]:
                peak = st["capture"]["peak"]
                bands = st["capture"].get("bands") or [-90.0, -90.0, -90.0]
                self.lbl_cap.configure(
                    text=f"{T('采集  ')}{self.cfg.tap_device_name}{T('   输入峰值 ')}{peak:.2f}")
                self.meter.set(min(1.0, peak * 1.6))
                if hasattr(self, "spec_status"):
                    self.spec_status.configure(
                        text=f"{T('监听源  ')}{self.cfg.tap_device_name}"
                             f"   ·   {T('输入峰值 ')}{peak:.2f}")
            elif running:
                self.lbl_cap.configure(text=T("采集  未连接，重试中…"))
                self.meter.set(0)
            else:
                self.lbl_cap.configure(text=T("采集  —"))
                self.meter.set(0)

            if running and st:
                parts = []
                for i, s in enumerate(st["sinks"]):
                    side = T("左") if i == 0 else (T("右") if i == 1 else f"#{i + 1}")
                    if not s["connected"]:
                        parts.append(f"{side}{T(' 未连接')}")
                    else:
                        parts.append(f"{side} {s['fill_ms']:.0f}ms / "
                                     f"{s['ratio_ppm']:+.0f}ppm")
                self.lbl_state.configure(text="   ·   ".join(parts), text_color=MUTED)

            self._poll_tap_volume()

            if self.advanced is not None and self.advanced.winfo_exists():
                self.advanced.refresh_status(st if running else None)
        except Exception:
            pass
        self.after(160, self._poll)


def run(autostart: bool = False, open_layout: bool = False,
        open_wizard: bool = False) -> int:
    ctk.set_appearance_mode("dark")
    app = App()
    app.protocol("WM_DELETE_WINDOW", app.on_close)
    if open_layout:
        app.after(600, app.open_layout)
    if open_wizard:
        app.after(400, app.open_wizard)
    if autostart:
        app.after(900, app.start)
    app.mainloop()
    return 0

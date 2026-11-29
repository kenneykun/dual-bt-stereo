"""First-run setup wizard: pick the tap, pick two speakers, verify by ear."""
from __future__ import annotations

import threading

import customtkinter as ctk

from . import config, devices
from .theme import (ACCENT, ACCENT_H, BG, CARD, CARD_HI, DANGER, F, LINE,
                    MUTED, OK, TEXT, center)


def _tone_worker(dev_id: str, freq: float, seconds: float = 0.65) -> None:
    if not dev_id:
        return
    devices.com_init()
    try:
        devices.play_tone(dev_id, freq=freq, seconds=seconds)
    except Exception:
        pass
    finally:
        devices.com_uninit()


class Wizard(ctk.CTkToplevel):
    STEPS = [
        ("欢迎", "三分钟把两只蓝牙音箱配成左右声道"),
        ("监听源", "让声音先流进一个本地输出，程序才能抓到"),
        ("两只音箱", "指定哪只是左、哪只是右"),
        ("试音校准", "确认两边都出声，并把响度调平"),
        ("完成", "就绪"),
    ]

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("初次设置")
        self.configure(fg_color=BG)
        center(self, 760, 560)
        self.transient(app)
        self.after(120, self.lift)
        self.step = 0
        self._err = ctk.StringVar(value="")
        self._sliders: list = []

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=28, pady=(22, 0))
        self.lbl_title = ctk.CTkLabel(head, text="", font=F(21, "bold"),
                                      text_color=TEXT, anchor="w")
        self.lbl_title.pack(anchor="w")
        self.lbl_sub = ctk.CTkLabel(head, text="", font=F(12), text_color=MUTED,
                                    anchor="w")
        self.lbl_sub.pack(anchor="w", pady=(2, 0))

        self.bar = ctk.CTkProgressBar(self, height=4, corner_radius=2,
                                      progress_color=ACCENT, fg_color=CARD_HI)
        self.bar.pack(fill="x", padx=28, pady=(12, 14))

        self.body = ctk.CTkFrame(self, fg_color=CARD, corner_radius=16)
        self.body.pack(fill="both", expand=True, padx=28, pady=(0, 10))

        foot = ctk.CTkFrame(self, fg_color="transparent")
        foot.pack(fill="x", padx=28, pady=(0, 20))
        ctk.CTkLabel(foot, textvariable=self._err, font=F(12),
                     text_color=DANGER).pack(side="left")
        self.btn_next = ctk.CTkButton(foot, text="下一步", width=128, height=38,
                                      corner_radius=10, font=F(14, "bold"),
                                      fg_color=ACCENT, hover_color=ACCENT_H,
                                      command=self.next)
        self.btn_next.pack(side="right")
        self.btn_back = ctk.CTkButton(foot, text="上一步", width=100, height=38,
                                      corner_radius=10, font=F(13),
                                      fg_color=CARD_HI, hover_color=LINE,
                                      text_color=TEXT, command=self.back)
        self.btn_back.pack(side="right", padx=(0, 10))

        self.protocol("WM_DELETE_WINDOW", self._skip)
        self.goto(0)

    # -- navigation ------------------------------------------------------
    def goto(self, i: int) -> None:
        self.step = max(0, min(len(self.STEPS) - 1, i))
        for w in self.body.winfo_children():
            w.destroy()
        self._sliders = []
        self._err.set("")
        title, sub = self.STEPS[self.step]
        self.lbl_title.configure(text=title)
        self.lbl_sub.configure(text=sub)
        self.bar.set((self.step + 1) / len(self.STEPS))
        self.btn_back.configure(state="normal" if self.step > 0 else "disabled")
        last = self.step == len(self.STEPS) - 1
        self.btn_next.configure(text="完成并启动" if last else "下一步")
        [self._s_welcome, self._s_tap, self._s_sinks,
         self._s_calibrate, self._s_done][self.step](self.body)

    def next(self) -> None:
        problem = self._validate()
        if problem:
            self._err.set(problem)
            return
        if self.step == len(self.STEPS) - 1:
            self._finish()
            return
        self.goto(self.step + 1)

    def back(self) -> None:
        self.goto(self.step - 1)

    def _validate(self) -> str:
        cfg = self.app.cfg
        if self.step == 1 and not cfg.tap_device_id:
            return "请先选择一个监听源"
        if self.step == 2:
            a, b = cfg.sinks[0], cfg.sinks[1]
            if not a.device_id or not b.device_id:
                return "左右声道都要选设备"
            if a.device_id == b.device_id:
                return "左右声道不能是同一个设备"
        return ""

    def _skip(self) -> None:
        """Closing the wizard early leaves setup_complete False and just closes."""
        self.destroy()

    def _finish(self) -> None:
        cfg = self.app.cfg
        cfg.setup_complete = True
        try:
            cfg.minimize_to_tray = bool(self.tray_var.get())
        except Exception:
            pass
        config.save(cfg)
        self.destroy()
        if not (self.app.bridge and self.app.bridge.running):
            self.app.start()
        if cfg.minimize_to_tray and getattr(self.app, "tray", None) is not None:
            self.app.after(1200, self.app.hide_window)

    # -- helpers ---------------------------------------------------------
    def _text(self, parent, text: str, size: int = 13, colour=MUTED,
              weight: str = "normal", pady=(0, 0)):
        lbl = ctk.CTkLabel(parent, text=text, font=F(size, weight),
                           text_color=colour, justify="left", anchor="w",
                           wraplength=640)
        lbl.pack(anchor="w", padx=24, pady=pady)
        return lbl

    def _option_row(self, parent, label: str, values: list[str],
                    current: str, callback):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=24, pady=6)
        ctk.CTkLabel(row, text=label, font=F(13), text_color=MUTED,
                     width=70, anchor="w").pack(side="left")
        menu = ctk.CTkOptionMenu(
            row, values=values or ["—"], width=430, height=36, font=F(13),
            fg_color=CARD_HI, button_color=CARD_HI, button_hover_color=LINE,
            dropdown_fg_color=CARD, text_color=TEXT, anchor="w",
            command=callback)
        menu.set(current if current in values else (values[0] if values else "—"))
        menu.pack(side="left")
        return menu

    def _play(self, idx: int, freq: float) -> None:
        dev_id = self.app.cfg.sinks[idx].device_id
        if not dev_id:
            self._err.set("这只音箱还没选设备")
            return
        threading.Thread(target=_tone_worker, args=(dev_id, freq),
                         daemon=True).start()

    def _alternate(self) -> None:
        def run():
            for _ in range(2):
                for idx in (0, 1):
                    dev_id = self.app.cfg.sinks[idx].device_id
                    if dev_id:
                        _tone_worker(dev_id, 660.0, 0.55)

        threading.Thread(target=run, daemon=True).start()

    def _swap(self) -> None:
        cfg = self.app.cfg
        cfg.sinks[0], cfg.sinks[1] = cfg.sinks[1], cfg.sinks[0]
        self.goto(self.step)

    # -- steps -----------------------------------------------------------
    def _s_welcome(self, parent) -> None:
        bt = [d for d in self.app.devices if d.is_stereo_bt]
        self._text(parent, "这个程序把两只蓝牙音箱拆成真正的左右声道："
                           "左声道只给 A，右声道只给 B。", 14, TEXT, "bold",
                   (22, 6))
        self._text(parent, "开始之前请确认：", 13, TEXT, "bold", (10, 4))
        for line in ("两只音箱都已经和这台电脑配对过（Windows 设置 → 蓝牙）",
                     "它们现在没有在播放别的音频",
                     "电脑上有一个本地输出可以当「监听源」（板载声卡或显示器 HDMI）"):
            self._text(parent, f"·  {line}", 13, MUTED, "normal", (3, 0))
        found = f"已检测到 {len(bt)} 只蓝牙立体声设备" if bt else "还没检测到蓝牙音箱"
        self._text(parent, found, 13, OK if len(bt) >= 2 else DANGER, "bold",
                   (18, 0))
        self._text(parent, "随时可以按窗口右上角关闭，之后从「高级设置 → 重新引导」再打开。",
                   11, MUTED, "normal", (10, 0))

    def _s_tap(self, parent) -> None:
        cfg = self.app.cfg
        self._text(parent, "程序不能直接抓蓝牙设备的声音，只能抓某个输出设备的混音。"
                           "所以需要一个「监听源」：所有应用的声音先流进它，程序从那里取。",
                   13, TEXT, "normal", (22, 8))
        self._text(parent, "建议选板载声卡或显示器 HDMI。程序运行时会把它静音，"
                           "所以不会真的从那里发出声音。", 12, MUTED, "normal",
                   (0, 12))
        labels = [d.label for d in self.app.devices]
        devs = self.app.devices
        preferred = next((d for d in devs if not d.is_bluetooth), None)
        current = next((d.label for d in devs if d.id == cfg.tap_device_id),
                       preferred.label if preferred else "")

        def changed(label: str) -> None:
            dev = next((d for d in devs if d.label == label), None)
            if dev:
                cfg.tap_device_id = dev.id
                cfg.tap_device_name = dev.name
                self._err.set("")

        self._option_row(parent, "监听源", labels, current, changed)
        if preferred and not cfg.tap_device_id:
            cfg.tap_device_id = preferred.id
            cfg.tap_device_name = preferred.name
        self._text(parent, "选好之后，主界面右上角有个「设为默认输出」按钮，"
                           "点一下才会把系统默认设备切过来。", 11, MUTED,
                   "normal", (14, 0))

    def _s_sinks(self, parent) -> None:
        cfg = self.app.cfg
        bt = [d for d in self.app.devices if d.is_stereo_bt]
        labels = [d.label for d in self.app.devices]
        self._text(parent, "选两只音箱。左右可以随时互换，不影响其它设置。",
                   13, TEXT, "normal", (22, 10))

        for i, name in ((0, "左声道 A"), (1, "右声道 B")):
            current = cfg.sinks[i].device_name
            current_label = next((d.label for d in self.app.devices
                                  if d.id == cfg.sinks[i].device_id), "")
            if not current_label and i < len(bt):
                current_label = bt[i].label

            def changed(label: str, idx: int = i) -> None:
                dev = next((d for d in self.app.devices if d.label == label), None)
                if dev:
                    cfg.sinks[idx].device_id = dev.id
                    cfg.sinks[idx].device_name = dev.name
                    self._err.set("")

            self._option_row(parent, name, labels, current_label, changed)
            if not cfg.sinks[i].device_id and i < len(bt):
                cfg.sinks[i].device_id = bt[i].id
                cfg.sinks[i].device_name = bt[i].name
            _ = current

        ctk.CTkButton(parent, text="左右互换", width=110, height=32,
                      corner_radius=10, font=F(12), fg_color=CARD_HI,
                      hover_color=LINE, text_color=TEXT,
                      command=self._swap).pack(anchor="w", padx=24, pady=(14, 0))
        self._text(parent, "选 Bluetooth 的「Stereo」端点，别选 Hands-Free —— 那是免提单声道。",
                   11, MUTED, "normal", (12, 0))

    def _s_calibrate(self, parent) -> None:
        cfg = self.app.cfg
        self._text(parent, "点一下，对应那只音箱会响一声。两只都听得到就说明链路通了。",
                   13, TEXT, "normal", (22, 10))

        btns = ctk.CTkFrame(parent, fg_color="transparent")
        btns.pack(anchor="w", padx=24, pady=(0, 6))
        ctk.CTkButton(btns, text="♪  试听 左 A", width=130, height=34,
                      corner_radius=10, font=F(13), fg_color=ACCENT,
                      hover_color=ACCENT_H,
                      command=lambda: self._play(0, 520.0)).pack(side="left", padx=(0, 8))
        ctk.CTkButton(btns, text="♪  试听 右 B", width=130, height=34,
                      corner_radius=10, font=F(13), fg_color=ACCENT,
                      hover_color=ACCENT_H,
                      command=lambda: self._play(1, 780.0)).pack(side="left", padx=(0, 8))
        ctk.CTkButton(btns, text="交替试听", width=100, height=34,
                      corner_radius=10, font=F(13), fg_color=CARD_HI,
                      hover_color=LINE, text_color=TEXT,
                      command=self._alternate).pack(side="left")

        self._text(parent, "把两只音箱的响度调平（交替播放时会更容易听出差别）：",
                   12, MUTED, "normal", (18, 4))
        for i, label in enumerate(("左 A 音量", "右 B 音量")):
            row = ctk.CTkFrame(parent, fg_color="transparent")
            row.pack(fill="x", padx=24, pady=2)
            ctk.CTkLabel(row, text=label, font=F(12), text_color=MUTED,
                         width=80, anchor="w").pack(side="left")
            var = ctk.DoubleVar(value=cfg.sinks[i].gain_db)
            val = ctk.CTkLabel(row, text=f"{var.get():+.1f} dB", font=F(12, "bold"),
                               text_color=TEXT, width=70, anchor="e")
            val.pack(side="right")

            def moved(v, idx=i, lbl=val):
                cfg.sinks[i].gain_db = round(float(v), 2)
                lbl.configure(text=f"{cfg.sinks[i].gain_db:+.1f} dB")

            ctk.CTkSlider(row, from_=-24, to=12, variable=var, command=moved,
                          height=16, corner_radius=8, button_color=ACCENT,
                          button_hover_color=ACCENT_H, progress_color=ACCENT,
                          fg_color=CARD_HI).pack(side="left", fill="x", expand=True,
                                                 padx=10)

        ctk.CTkButton(parent, text="声音反了？左右互换", width=180, height=32,
                      corner_radius=10, font=F(12), fg_color=CARD_HI,
                      hover_color=LINE, text_color=TEXT,
                      command=self._swap).pack(anchor="w", padx=24, pady=(14, 0))

    def _s_done(self, parent) -> None:
        cfg = self.app.cfg
        self.tray_var = ctk.BooleanVar(value=cfg.minimize_to_tray)
        a = cfg.sinks[0].device_name or "未选"
        b = cfg.sinks[1].device_name or "未选"
        self._text(parent, "配置完成", 16, OK, "bold", (22, 6))
        self._text(parent, f"监听源   {cfg.tap_device_name or '未选'}", 12, MUTED,
                   "normal", (6, 2))
        self._text(parent, f"左声道   {a}", 12, MUTED, "normal", (0, 2))
        self._text(parent, f"右声道   {b}", 12, MUTED, "normal", (0, 10))
        ctk.CTkSwitch(parent, text="启动后最小化到托盘", variable=self.tray_var,
                      font=F(13), progress_color=ACCENT, text_color=TEXT
                      ).pack(anchor="w", padx=24, pady=(6, 12))
        self._text(parent, "点「完成并启动」后音频桥会立刻开始工作。"
                           "别忘了在主界面点一次「设为默认输出」。",
                   11, MUTED, "normal", (10, 0))

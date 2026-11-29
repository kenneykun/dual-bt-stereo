"""First-run setup wizard: pick the tap, pick two speakers, verify by ear."""
from __future__ import annotations

import threading
import time
import tkinter as tk

import customtkinter as ctk

from . import config, devices, latency, testaudio
from .dsp import db_to_gain, soft_clip
from .theme import (ACCENT, ACCENT_H, BG, CARD, CARD_HI, DANGER, FAMILY, F, LINE,
                    MUTED, OK, TEXT, WARN, center)

BEATS = 6
INTERVAL = 1.0          # 60 BPM -- must stay above 2x the round-trip delay
LEAD = 0.9              # seconds a beat dot travels before hitting the line
LEAD_IN = 1.2           # count-in so the first beat is predictable


def _clip_worker(dev_id: str, clip) -> None:
    if not dev_id or clip is None or len(clip) == 0:
        return
    devices.com_init()
    try:
        devices.play_clip(dev_id, clip)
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
        ("延迟校准", "跟着节拍敲几下，量出两只音箱的延迟差"),
        ("完成", "就绪"),
    ]

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("初次设置")
        self.configure(fg_color=BG)
        center(self, 760, 640)
        self.transient(app)
        self.after(120, self.lift)
        self.step = 0
        self._err = ctk.StringVar(value="")
        self._sliders: list = []
        self._taps: list[float] = []
        self._t0: float | None = None
        self._track_done = True
        self._lat_busy = False
        self._lat_active = 0
        self._lat_results: dict[int, tuple] = {}
        self._lat_error = ""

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
        self._lat_abort()
        try:
            self.unbind("<space>")
        except Exception:
            pass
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
         self._s_calibrate, self._s_latency, self._s_done][self.step](self.body)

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

    def _music(self):
        if getattr(self, "_music_cache", None) is None:
            self._music_cache = testaudio.test_music()
        return self._music_cache

    def _scaled_clip(self, idx: int, seconds: float):
        """Music snippet with this speaker's volume already applied.

        The test tone goes straight to the endpoint, bypassing the engine,
        so ``gain_db`` has to be baked into the samples here -- otherwise
        the volume slider in this step does nothing audible.
        """
        clip = self._music()[: int(48000 * seconds)]
        gain = db_to_gain(self.app.cfg.sinks[idx].gain_db)
        if gain != 1.0:
            clip = soft_clip(clip * gain)
        return clip

    def _play_music(self, idx: int, seconds: float = 4.8) -> None:
        dev_id = self.app.cfg.sinks[idx].device_id
        if not dev_id:
            self._err.set("这只音箱还没选设备")
            return
        clip = self._scaled_clip(idx, seconds)
        threading.Thread(target=_clip_worker, args=(dev_id, clip),
                         daemon=True).start()

    def _alternate(self) -> None:
        a = self.app.cfg.sinks[0].device_id
        b = self.app.cfg.sinks[1].device_id
        chunk_a = self._scaled_clip(0, 1.5)
        chunk_b = self._scaled_clip(1, 1.5)

        def run():
            for _ in range(2):
                if a:
                    _clip_worker(a, chunk_a)
                if b:
                    _clip_worker(b, chunk_b)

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
        self._text(parent, "点一下，对应那只音箱会放一段音乐。听声音是从哪只音箱出来的。",
                   13, TEXT, "normal", (22, 10))

        btns = ctk.CTkFrame(parent, fg_color="transparent")
        btns.pack(anchor="w", padx=24, pady=(0, 6))
        ctk.CTkButton(btns, text="▶  试听 左 A", width=130, height=34,
                      corner_radius=10, font=F(13), fg_color=ACCENT,
                      hover_color=ACCENT_H,
                      command=lambda: self._play_music(0)).pack(side="left", padx=(0, 8))
        ctk.CTkButton(btns, text="▶  试听 右 B", width=130, height=34,
                      corner_radius=10, font=F(13), fg_color=ACCENT,
                      hover_color=ACCENT_H,
                      command=lambda: self._play_music(1)).pack(side="left", padx=(0, 8))
        ctk.CTkButton(btns, text="交替试听", width=100, height=34,
                      corner_radius=10, font=F(13), fg_color=CARD_HI,
                      hover_color=LINE, text_color=TEXT,
                      command=self._alternate).pack(side="left")

        self._text(parent, "把两只音箱的响度调平（交替播放更容易听出差别）。"
                           "这里调的就是主界面上那两路音量，会保存下来：",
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

    # -- latency calibration ---------------------------------------------
    def _lat_abort(self) -> None:
        if getattr(self, "_lat_busy", False):
            self._lat_busy = False
            try:
                for s in self.app.cfg.sinks:
                    s.mute = False
                self.app.push()
            except Exception:
                pass

    def _s_latency(self, parent) -> None:
        self._taps = []
        self._t0 = None
        self._track_done = True
        self._lat_results = {}
        self._flash_until = 0.0
        self._flash_k = -99
        self._tap_count = 0

        self._text(parent, "拍点会从左边滑到竖线，滑到线的那一刻就是一拍。跟着它敲空格，或点下面的按钮。",
                   13, TEXT, "normal", (22, 4))
        self._text(parent, "先量左声道再量右声道。人的反应偏差两轮相同，相减抵消，剩下的才是两只音箱的真实差值。",
                   11, MUTED, "normal", (0, 10))

        self._lane = tk.Canvas(parent, width=640, height=92, bg=CARD,
                               highlightthickness=0)
        self._lane.pack(padx=24, pady=(0, 6))
        self._lane_ready_text = "点「开始校准」后，拍点会出现在这里"

        self._lat_status = ctk.CTkLabel(parent, text="准备好了就点开始",
                                        font=F(13, "bold"), text_color=MUTED,
                                        justify="left", anchor="w")
        self._lat_status.pack(anchor="w", padx=24, pady=(2, 6))

        self._tap_btn = ctk.CTkButton(
            parent, text="开始校准", height=46, corner_radius=12,
            font=F(15, "bold"), fg_color=ACCENT, hover_color=ACCENT_H,
            command=self._lat_tap_or_start)
        self._tap_btn.pack(fill="x", padx=24, pady=(0, 8))

        self._lat_a = ctk.CTkLabel(parent, text="左 A： —", font=F(12),
                                   text_color=MUTED, anchor="w")
        self._lat_a.pack(anchor="w", padx=24)
        self._lat_b = ctk.CTkLabel(parent, text="右 B： —", font=F(12),
                                   text_color=MUTED, anchor="w")
        self._lat_b.pack(anchor="w", padx=24)
        self._lat_verdict = ctk.CTkLabel(parent, text="", font=F(12, "bold"),
                                         text_color=OK, justify="left", anchor="w",
                                         wraplength=640)
        self._lat_verdict.pack(anchor="w", padx=24, pady=(6, 0))

        self.bind("<space>", self._lat_tap)
        self.focus_force()
        self._lane_tick()

    # -- visual metronome ------------------------------------------------
    def _lane_tick(self) -> None:
        try:
            if not self._lane.winfo_exists() or self.step != 4:
                return
        except Exception:
            return
        try:
            self._lane_draw()
        except Exception:
            pass
        self.after(16, self._lane_tick)

    def _lane_draw(self) -> None:
        c = self._lane
        c.delete("all")
        w, h = 640, 92
        ty = 58
        tx = 452
        c.create_line(16, ty, w - 16, ty, fill=LINE, width=2)
        c.create_line(tx, ty - 26, tx, ty + 26, fill=MUTED, width=2)

        now = time.perf_counter()
        t0 = self._t0
        running = t0 is not None and not self._track_done

        if running:
            k_now = int((now - t0) // INTERVAL)
            if k_now != self._flash_k and k_now >= 0:
                self._flash_k = k_now
                self._flash_until = now + 0.14
            for k in range(BEATS + 1):
                dt = (t0 + k * INTERVAL) - now
                if dt > LEAD or dt < -0.22:
                    continue
                x = tx - (dt / LEAD) * (tx - 20)
                near = max(0.0, 1.0 - abs(dt) / 0.3)
                r = 8 + 4 * near
                past = dt < 0
                c.create_oval(x - r, ty - r, x + r, ty + r,
                              fill=CARD_HI if past else ACCENT,
                              outline=LINE if past else ACCENT_H, width=2)
            if now < self._flash_until:
                c.create_oval(tx - 20, ty - 20, tx + 20, ty + 20,
                              outline=OK, width=3)
            c.create_text(24, 18, anchor="w",
                          text=f"已敲 {self._tap_count} / {BEATS}",
                          fill=OK if self._tap_count else MUTED,
                          font=(FAMILY, 11, "bold"))
        else:
            c.create_text(w // 2, ty - 24, text=self._lane_ready_text,
                          fill=MUTED, font=(FAMILY, 11))

    # button doubles as "start" and as the tap pad
    def _lat_tap_or_start(self) -> None:
        if self._lat_active_ready():
            self._lat_tap()
        else:
            self._lat_go()

    def _lat_active_ready(self) -> bool:
        return (self._lat_busy and self._t0 is not None
                and not self._track_done)

    def _lat_go(self) -> None:
        if self._lat_busy:
            return
        cfg = self.app.cfg
        if not cfg.tap_device_id or not cfg.sinks[0].device_id or not cfg.sinks[1].device_id:
            self._err.set("先选好监听源和两只音箱")
            return
        self._err.set("")
        self._lat_busy = True
        if not (self.app.bridge and self.app.bridge.running):
            self._lat_status.configure(text="正在启动音频桥…", text_color=MUTED)
            self.app.start()
            self.after(2600, lambda: self._lat_begin(0))
        else:
            self._lat_begin(0)

    def _lat_begin(self, idx: int) -> None:
        cfg = self.app.cfg
        for i, s in enumerate(cfg.sinks):
            s.mute = (i != idx)
        self.app.push()
        self._lat_active = idx
        self._lat_busy = True
        self._taps = []
        self._t0 = None
        self._track_done = False
        self._lat_error = ""
        self._tap_count = 0
        self._flash_k = -99
        self._flash_until = 0.0
        side = "左 A" if idx == 0 else "右 B"
        self._lat_status.configure(text=f"{side} 正在打拍子 —— 跟着敲！",
                                   text_color=WARN)
        self._tap_btn.configure(text="敲这里（或按空格）", fg_color=ACCENT_H)

        tap_id = cfg.tap_device_id

        def worker() -> None:
            devices.com_init()
            try:
                devices.play_click_track(tap_id, BEATS, INTERVAL,
                                         on_anchor=self._lat_anchor,
                                         lead_in=LEAD_IN)
            except Exception as exc:
                self._lat_error = str(exc)
            finally:
                devices.com_uninit()
                self._track_done = True

        threading.Thread(target=worker, daemon=True).start()
        self.after(150, self._lat_wait)

    def _lat_anchor(self, t: float) -> None:
        self._t0 = t + LEAD_IN

    def _lat_tap(self, event=None) -> None:
        if self._t0 is None or self._track_done:
            return
        self._taps.append(time.perf_counter())
        self._tap_count = len(self._taps)

    def _lat_wait(self) -> None:
        if not self._track_done:
            self.after(120, self._lat_wait)
            return
        res = self._lat_stats()
        if res is None:
            self._lat_fail()
            return
        mean, sd, n = res
        self._lat_results[self._lat_active] = res
        label = self._lat_a if self._lat_active == 0 else self._lat_b
        name = "左 A" if self._lat_active == 0 else "右 B"
        label.configure(text=f"{name}： 约 {mean:.0f} ms   （{n} 次有效，抖动 ±{sd:.0f} ms）",
                        text_color=TEXT)
        if self._lat_active == 0:
            self._lat_status.configure(text="左声道完成，稍等换右声道…",
                                       text_color=MUTED)
            self.after(1300, lambda: self._lat_begin(1))
        else:
            self._lat_apply()

    def _lat_stats(self):
        return latency.estimate_offset(self._taps, self._t0, INTERVAL, BEATS)

    def _lat_fail(self) -> None:
        self._lat_busy = False
        for s in self.app.cfg.sinks:
            s.mute = False
        self.app.push()
        msg = "有效敲击太少，重来一次"
        if self._lat_error:
            msg = f"播放失败：{self._lat_error}"
        self._lat_status.configure(text=msg, text_color=DANGER)
        self._tap_btn.configure(text="重新校准", fg_color=ACCENT, hover_color=ACCENT_H)

    def _lat_apply(self) -> None:
        cfg = self.app.cfg
        for s in cfg.sinks:
            s.mute = False
        a = self._lat_results[0][0]
        b = self._lat_results[1][0]
        delay_a, delay_b, verdict = latency.alignment(a, b)
        warn = ""
        for i in (0, 1):
            if abs(self._lat_results[i][0]) > 0.38 * INTERVAL * 1000.0:
                warn = "\n（敲击落在拍点边界附近，结果可能不准，建议点「再校准一次」）"
        cfg.auto_delay = False
        cfg.sinks[0].delay_ms = delay_a
        cfg.sinks[1].delay_ms = delay_b
        self.app.push()
        self._lat_verdict.configure(text=verdict + warn,
                                    text_color=WARN if warn else OK)
        self._lat_status.configure(text="校准完成", text_color=OK)
        self._lane_ready_text = "校准完成 · 想重测就点「再校准一次」"
        self._tap_btn.configure(text="再校准一次", fg_color=CARD_HI,
                                hover_color=LINE, text_color=TEXT)
        self._lat_busy = False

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

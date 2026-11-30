"""First-run setup wizard: pick the tap, pick two speakers, verify by ear."""
from __future__ import annotations

import threading
import time
import tkinter as tk

import customtkinter as ctk

from . import config, devices, latency, measure, testaudio
from .dsp import db_to_gain, soft_clip
from .theme import (ACCENT, ACCENT_H, BG, CARD, CARD_HI, DANGER, FAMILY, F, LINE,
                    MUTED, OK, TEXT, WARN, center)
from .i18n import T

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
        ("欢迎", "三分钟把两只音箱配成左右声道"),
        ("监听源", "让声音先流进一个本地输出，程序才能抓到"),
        ("两只音箱", "指定哪只是左、哪只是右"),
        ("试音校准", "确认两边都出声，并把响度调平"),
        ("延迟校准", "量出两只音箱的延迟差并补偿"),
        ("完成", "就绪"),
    ]

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title(T("初次设置"))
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
        self.btn_next = ctk.CTkButton(foot, text=T("下一步"), width=128, height=38,
                                      corner_radius=10, font=F(14, "bold"),
                                      fg_color=ACCENT, hover_color=ACCENT_H,
                                      command=self.next)
        self.btn_next.pack(side="right")
        self.btn_back = ctk.CTkButton(foot, text=T("上一步"), width=100, height=38,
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
        title, sub = (T(x) for x in self.STEPS[self.step])
        self.lbl_title.configure(text=title)
        self.lbl_sub.configure(text=sub)
        self.bar.set((self.step + 1) / len(self.STEPS))
        self.btn_back.configure(state="normal" if self.step > 0 else "disabled")
        last = self.step == len(self.STEPS) - 1
        self.btn_next.configure(text=T("完成并启动") if last else T("下一步"))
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
            return T("请先选择一个监听源")
        if self.step == 2:
            a, b = cfg.sinks[0], cfg.sinks[1]
            if not a.device_id or not b.device_id:
                return T("左右声道都要选设备")
            if a.device_id == b.device_id:
                return T("左右声道不能是同一个设备")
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
            self._err.set(T("这只音箱还没选设备"))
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
        usable = [d for d in self.app.devices if d.is_selectable]
        self._text(parent, T("这个程序把两只音箱拆成真正的左右声道："
                             "左声道只给 A，右声道只给 B。"), 14, TEXT, "bold",
                   (22, 6))
        self._text(parent, T("开始之前请确认："), 13, TEXT, "bold", (10, 4))
        for line in (T("两只音箱都已经被这台电脑识别（蓝牙设备需先在系统设置里配对）"),
                     T("它们现在没有在播放别的音频"),
                     T("电脑上有一个本地输出可以当「监听源」（板载声卡或显示器 HDMI）")):
            self._text(parent, f"·  {line}", 13, MUTED, "normal", (3, 0))
        found = (f"{T('已检测到 ')}{len(usable)}{T(' 个可用输出')}" if usable
                 else T("还没检测到可用输出"))
        self._text(parent, found, 13, OK if len(usable) >= 2 else DANGER, "bold",
                   (18, 0))
        self._text(parent, T("随时可以按窗口右上角关闭，之后从「高级设置 → 重新引导」再打开。"),
                   11, MUTED, "normal", (10, 0))

    def _s_tap(self, parent) -> None:
        cfg = self.app.cfg
        self._text(parent, T("程序不能直接抓某个音箱的声音，只能抓某个输出设备的混音。"
                             "所以需要一个「监听源」：所有应用的声音先流进它，程序从那里取。"),
                   13, TEXT, "normal", (22, 8))
        self._text(parent, T("建议选板载声卡或显示器 HDMI。程序运行时会把它静音，"
                             "所以不会真的从那里发出声音。"), 12, MUTED, "normal",
                   (0, 12))
        labels = [d.label for d in self.app.devices]
        devs = self.app.devices
        # a virtual cable is the best tap: silent by design, never unplugged
        preferred = (next((d for d in devs if d.is_virtual_cable), None)
                     or next((d for d in devs if not d.is_bluetooth), None))
        spare = [d for d in devs if not d.is_bluetooth and not d.is_usb
                 and not d.is_virtual_cable]
        if not preferred or (not preferred.is_virtual_cable and len(spare) == 0):
            self._text(parent, T("没有空闲的输出可以当监听源。装一个虚拟声卡"
                                 "（如 VB-Cable）最省事：它会以「CABLE Input」"
                                 "出现在上面的列表里，选它即可，也不会占用真实接口。"),
                       11, WARN, "normal", (0, 8))
            ctk.CTkButton(parent, text=T("安装虚拟声卡…"), width=150, height=32,
                          corner_radius=10, font=F(12), fg_color=ACCENT,
                          hover_color=ACCENT_H,
                          command=self._install_cable_here
                          ).pack(anchor="w", padx=24, pady=(0, 10))
        current = next((d.label for d in devs if d.id == cfg.tap_device_id),
                       preferred.label if preferred else "")

        def changed(label: str) -> None:
            dev = next((d for d in devs if d.label == label), None)
            if dev:
                cfg.tap_device_id = dev.id
                cfg.tap_device_name = dev.name
                self._err.set("")

        self._option_row(parent, T("监听源"), labels, current, changed)
        if preferred and not cfg.tap_device_id:
            cfg.tap_device_id = preferred.id
            cfg.tap_device_name = preferred.name
        self._text(parent, T("选好之后，主界面右上角有个「设为默认输出」按钮，"
                             "点一下才会把系统默认设备切过来。"), 11, MUTED,
                   "normal", (14, 0))

    def _install_cable_here(self) -> None:
        """Install from the wizard, then rebuild this step with it selected."""
        def done(ok: bool, msg: str) -> None:
            try:
                self.app.refresh_devices()
                if ok:
                    cable = next((d for d in self.app.devices
                                  if d.is_virtual_cable), None)
                    if cable is not None:
                        self.app.cfg.tap_device_id = cable.id
                        self.app.cfg.tap_device_name = cable.name
                self.goto(1)
            except Exception:
                pass

        self.app.install_cable(done)

    def _s_sinks(self, parent) -> None:
        cfg = self.app.cfg
        usable = [d for d in self.app.devices
                  if d.is_selectable and not d.is_virtual_cable]
        labels = [d.label for d in self.app.devices
                  if not d.is_virtual_cable]
        self._text(parent, T("选两只音箱。左右可以随时互换，不影响其它设置。"),
                   13, TEXT, "normal", (22, 10))

        for i, name in ((0, T("左声道 A")), (1, T("右声道 B"))):
            current = cfg.sinks[i].device_name
            current_label = next((d.label for d in self.app.devices
                                  if d.id == cfg.sinks[i].device_id), "")
            if not current_label and i < len(usable):
                current_label = usable[i].label

            def changed(label: str, idx: int = i) -> None:
                dev = next((d for d in self.app.devices if d.label == label), None)
                if dev:
                    cfg.sinks[idx].device_id = dev.id
                    cfg.sinks[idx].device_name = dev.name
                    self._err.set("")

            self._option_row(parent, name, labels, current_label, changed)
            if not cfg.sinks[i].device_id and i < len(usable):
                cfg.sinks[i].device_id = usable[i].id
                cfg.sinks[i].device_name = usable[i].name
            _ = current

        ctk.CTkButton(parent, text=T("左右互换"), width=110, height=32,
                      corner_radius=10, font=F(12), fg_color=CARD_HI,
                      hover_color=LINE, text_color=TEXT,
                      command=self._swap).pack(anchor="w", padx=24, pady=(14, 0))
        self._text(parent, T("选 Bluetooth 的「Stereo」端点，别选 Hands-Free —— 那是免提单声道。"),
                   11, MUTED, "normal", (12, 0))

    def _s_calibrate(self, parent) -> None:
        cfg = self.app.cfg
        self._text(parent, T("点一下，对应那只音箱会放一段音乐。听声音是从哪只音箱出来的。"),
                   13, TEXT, "normal", (22, 10))

        btns = ctk.CTkFrame(parent, fg_color="transparent")
        btns.pack(anchor="w", padx=24, pady=(0, 6))
        ctk.CTkButton(btns, text=T("▶  试听 左 A"), width=130, height=34,
                      corner_radius=10, font=F(13), fg_color=ACCENT,
                      hover_color=ACCENT_H,
                      command=lambda: self._play_music(0)).pack(side="left", padx=(0, 8))
        ctk.CTkButton(btns, text=T("▶  试听 右 B"), width=130, height=34,
                      corner_radius=10, font=F(13), fg_color=ACCENT,
                      hover_color=ACCENT_H,
                      command=lambda: self._play_music(1)).pack(side="left", padx=(0, 8))
        ctk.CTkButton(btns, text=T("交替试听"), width=100, height=34,
                      corner_radius=10, font=F(13), fg_color=CARD_HI,
                      hover_color=LINE, text_color=TEXT,
                      command=self._alternate).pack(side="left")

        self._text(parent, T("把两只音箱的响度调平（交替播放更容易听出差别）。"
                           "这里调的就是主界面上那两路音量，会保存下来："),
                   12, MUTED, "normal", (18, 4))
        for i, label in enumerate((T("左 A 音量"), T("右 B 音量"))):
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

        ctk.CTkButton(parent, text=T("声音反了？左右互换"), width=180, height=32,
                      corner_radius=10, font=F(12), fg_color=CARD_HI,
                      hover_color=LINE, text_color=TEXT,
                      command=self._swap).pack(anchor="w", padx=24, pady=(14, 0))

    # -- 延迟校准 --------------------------------------------------------
    def _lat_abort(self) -> None:
        was_running = getattr(self, "_loop_mode", None) is not None
        self._stop_loop()
        if was_running:
            # the 4-beat track keeps draining into a muted sink; restore after
            self.after(5600, self._unmute_all)
        else:
            self._unmute_all()
        if getattr(self, "_lat_busy", False):
            self._lat_busy = False
            try:
                for s in self.app.cfg.sinks:
                    s.mute = False
                self.app.push()
            except Exception:
                pass

    def _align_value(self) -> float:
        s = self.app.cfg.sinks
        return float((s[1].delay_ms or 0) - (s[0].delay_ms or 0))

    def _align_text(self, v: float) -> str:
        if abs(v) < 0.5:
            return T("已对齐")
        return f"{T('B 晚 ')}{v:.0f} ms" if v > 0 else f"{T('A 晚 ')}{-v:.0f} ms"

    # -- 延迟校准：两种形态 ----------------------------------------------
    def _s_latency(self, parent) -> None:
        """Pick the simplest path that can actually work.

        A mic that sits on one of the speakers cannot measure that speaker:
        echo cancellation removes its own sound.  For the same device the
        mic/speaker pair has no transport delay anyway, so there is nothing
        to compensate on that side -- say so and use the listening test.
        """
        mics = measure.microphones()
        manual = getattr(self, "_lat_manual", False)
        # judge only the microphone that will actually be used: another mic
        # in the list belonging to a speaker must not force manual mode
        best = self._best_mic_index(mics) if mics else 0
        shared = self._mic_owner(mics[best][1]) if mics else ""
        if mics and not manual and not shared:
            self._s_latency_simple(parent, mics)
        else:
            self._s_latency_full(parent, mics, shared)

    def _mic_owner(self, mic_name: str) -> str:
        """Name of one of our speakers this microphone is attached to, or ''."""
        for s in self.app.cfg.sinks:
            name = s.device_name or ""
            key = name.split("(")[-1].rstrip(")") if "(" in name else name
            if key and len(key) >= 4 and key[:8] in mic_name:
                return name
        return ""

    def _best_mic_index(self, mics) -> int:
        """Prefer a mic that is NOT attached to one of the speakers.

        A speakerphone's own microphone runs echo cancellation and removes
        that speaker's sound, which is exactly the signal the measurement
        needs -- so a separate mic is always the better choice.
        """
        names = [n for _, n in mics]
        # compare only against the two speakers we are aligning: another
        # output on the same codec is irrelevant
        speaker_keys = []
        for s in self.app.cfg.sinks:
            name = s.device_name or ""
            key = name.split("(")[-1].rstrip(")") if "(" in name else name
            if key and len(key) >= 4:
                speaker_keys.append(key[:8])
        for i, n in enumerate(names):
            if not any(k in n for k in speaker_keys):
                return i
        return 0

    def _s_latency_simple(self, parent, mics) -> None:
        self._lat_simple = True
        self._mic_ids = [mid for mid, _ in mics]
        self._mic_index = self._best_mic_index(mics)
        self._measuring = False
        self._measure_result = None
        self._loop_mode = None
        self._loop_stop = threading.Event()

        box = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=16)
        box.pack(fill="x", padx=24, pady=(12, 8))
        ctk.CTkLabel(box, text=T("自动测量延迟"), font=F(19, "bold"),
                     text_color=TEXT).pack(pady=(22, 6))
        ctk.CTkLabel(box, text=T("用麦克风听两只音箱各自的拍点，自动算出差值。"
                                 "不用敲击，也不用靠耳朵判断。"),
                     font=F(12), text_color=MUTED, wraplength=520,
                     justify="center").pack(pady=(0, 18))
        self.big_btn = ctk.CTkButton(box, text=T("开始自动测量"), width=300, height=54,
                                     corner_radius=14, font=F(16, "bold"),
                                     fg_color=ACCENT, hover_color=ACCENT_H,
                                     command=self._mic_measure)
        self.big_btn.pack(pady=(0, 14))
        self.simple_status = ctk.CTkLabel(box, text="", font=F(12),
                                          text_color=MUTED, wraplength=520)
        self.simple_status.pack(pady=(0, 4))
        self.simple_result = ctk.CTkLabel(box, text="", font=F(22, "bold"),
                                          text_color=OK)
        self.simple_result.pack(pady=(0, 4))
        ctk.CTkLabel(box, text=T("波形：上=麦克风原始，中=A，下=B"),
                     font=F(10), text_color=MUTED).pack(pady=(6, 0))
        self.wave = tk.Canvas(box, width=560, height=108, bg=CARD_HI,
                              highlightthickness=0)
        self.wave.pack(pady=(2, 8))
        self._wave_hint = T("测一次后这里会显示麦克风实际录到的内容")
        self._draw_wave_empty()
        mic_name = mics[self._mic_index][1]
        shared = bool(self._mic_owner(mic_name))
        ctk.CTkLabel(box, text=f"{T('麦克风：')}{mic_name}",
                     font=F(11), text_color=MUTED).pack(pady=(0, 4))
        if shared:
            ctk.CTkLabel(box, text=T("这个麦克风属于音箱本身，回声消除可能让它测不准；"
                                     "有独立麦克风的话优先用那个。"),
                         font=F(10), text_color=WARN, wraplength=500,
                         justify="center").pack(pady=(0, 14))
        else:
            ctk.CTkLabel(box, text="").pack(pady=(0, 14))

        ctk.CTkButton(parent, text=T("改用听感手动校准"), width=170, height=28,
                      corner_radius=9, font=F(11), fg_color="transparent",
                      hover_color=CARD, text_color=MUTED,
                      command=self._lat_switch_manual).pack(pady=(2, 0))

    def _lat_switch_manual(self) -> None:
        self._stop_loop()
        self._lat_manual = True
        self.goto(4)

    def _lat_switch_auto(self) -> None:
        self._stop_loop()
        self._lat_manual = False
        self.goto(4)

    def _selected_mic_id(self) -> str:
        try:
            if getattr(self, "_lat_simple", False):
                return self._mic_ids[self._mic_index]
            idx = list(self.mic_menu.cget("values")).index(self.mic_menu.get())
            return self.mic_ids[idx]
        except Exception:
            return ""

    def _s_latency_full(self, parent, mics=None, shared="") -> None:
        self._lat_simple = False
        if shared:
            box = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=10)
            box.pack(fill="x", padx=24, pady=(8, 0))
            ctk.CTkLabel(
                box,
                text=(f"{T('麦克风在「')}{shared}"
                      f"{T('」上，回声消除听不到它。同一设备没有传输延迟，这一侧不用补偿；')}"
                      f"{T('另一只用下面的「双箱同步」对齐。')}"),
                font=F(11), text_color=WARN, wraplength=600,
                justify="left", anchor="w").pack(anchor="w", padx=12, pady=8)
        self._taps = []
        self._t0 = None
        self._track_done = True
        self._lat_results = {}
        self._lat_busy = False
        self._lat_error = ""
        self._loop_mode = None
        self._loop_stop = threading.Event()
        self._loop_thread = None
        self._flash_until = 0.0
        self._flash_k = -99
        self._tap_count = 0

        self._text(parent, T("先听，再调。拍点滑到竖线的那一刻，应该正好听到「嗒」。"
                           "对不上就拖「画面延迟」，直到眼睛和耳朵一致。"),
                   13, TEXT, "normal", (20, 3))
        self._text(parent, T("两只音箱同时响时，没对齐会听到「嗒嗒」两声。"
                             "拖「左右对齐」直到合成一声——不需要敲击。"),
                   11, MUTED, "normal", (0, 4))
        self._text(parent, T("蓝牙和 USB / 3.5mm 混用时差值可能超过 200 ms，"
                             "滑块范围是 ±500 ms。"),
                   11, MUTED, "normal", (0, 8))

        self._lane = tk.Canvas(parent, width=640, height=84, bg=CARD,
                               highlightthickness=0)
        self._lane.pack(padx=24, pady=(0, 4))

        self._lat_status = ctk.CTkLabel(parent, text=T("点「单箱节拍」开始"),
                                        font=F(12, "bold"), text_color=MUTED,
                                        justify="left", anchor="w")
        self._lat_status.pack(anchor="w", padx=24, pady=(0, 4))

        btns = ctk.CTkFrame(parent, fg_color="transparent")
        btns.pack(fill="x", padx=24, pady=(0, 6))
        self.btn_single = ctk.CTkButton(
            btns, text=T("▶ 单箱节拍"), width=116, height=34, corner_radius=10,
            font=F(13), fg_color=ACCENT, hover_color=ACCENT_H,
            command=lambda: self._toggle_loop("single"))
        self.btn_single.pack(side="left")
        self.btn_dual = ctk.CTkButton(
            btns, text=T("▶ 双箱同步"), width=116, height=34, corner_radius=10,
            font=F(13), fg_color=ACCENT, hover_color=ACCENT_H,
            command=lambda: self._toggle_loop("dual"))
        self.btn_dual.pack(side="left", padx=8)
        self.btn_auto = ctk.CTkButton(
            btns, text=T("自动估算"), width=96, height=34, corner_radius=10,
            font=F(12), fg_color=CARD_HI, hover_color=LINE, text_color=TEXT,
            command=self._lat_go)
        self.btn_auto.pack(side="left")

        # 画面延迟
        r1 = ctk.CTkFrame(parent, fg_color="transparent")
        r1.pack(fill="x", padx=24, pady=(4, 0))
        ctk.CTkLabel(r1, text=T("画面延迟"), font=F(12), text_color=MUTED,
                     width=64, anchor="w").pack(side="left")
        self.vis_lbl = ctk.CTkLabel(r1, text="", font=F(12, "bold"),
                                    text_color=TEXT, width=88, anchor="e")
        self.vis_lbl.pack(side="right")
        self.vis_var = ctk.DoubleVar(value=self.app.cfg.visual_delay_ms)
        ctk.CTkSlider(r1, from_=0, to=400, variable=self.vis_var,
                      command=self._vis_changed, height=16, corner_radius=8,
                      button_color=ACCENT, button_hover_color=ACCENT_H,
                      progress_color=ACCENT, fg_color=CARD_HI
                      ).pack(side="left", fill="x", expand=True, padx=10)
        self.vis_lbl.configure(text=f"{self.app.cfg.visual_delay_ms:.0f} ms")

        # 左右对齐
        r2 = ctk.CTkFrame(parent, fg_color="transparent")
        r2.pack(fill="x", padx=24, pady=(4, 0))
        ctk.CTkLabel(r2, text=T("左右对齐"), font=F(12), text_color=MUTED,
                     width=64, anchor="w").pack(side="left")
        self.al_lbl = ctk.CTkLabel(r2, text="", font=F(12, "bold"),
                                   text_color=TEXT, width=88, anchor="e")
        self.al_lbl.pack(side="right")
        self.al_var = ctk.DoubleVar(value=self._align_value())
        ctk.CTkSlider(r2, from_=-500, to=500, variable=self.al_var,
                      command=self._align_changed, height=16, corner_radius=8,
                      button_color=ACCENT, button_hover_color=ACCENT_H,
                      progress_color=ACCENT, fg_color=CARD_HI
                      ).pack(side="left", fill="x", expand=True, padx=10)
        self.al_lbl.configure(text=self._align_text(self._align_value()))

        self.al_abs = ctk.CTkLabel(parent, text="", font=F(11), text_color=MUTED,
                                   anchor="w")
        self.al_abs.pack(anchor="w", padx=24, pady=(2, 0))
        self._refresh_abs()

        # -- 麦克风自动测量 ------------------------------------------------
        r3 = ctk.CTkFrame(parent, fg_color="transparent")
        r3.pack(fill="x", padx=24, pady=(10, 0))
        ctk.CTkLabel(r3, text=T("麦克风"), font=F(12), text_color=MUTED,
                     width=64, anchor="w").pack(side="left")
        self.mic_ids = [mid for mid, _ in measure.microphones()]
        mic_names = [n for _, n in measure.microphones()] or ["—"]
        self.mic_menu = ctk.CTkOptionMenu(
            r3, values=mic_names, width=250, height=30, font=F(12),
            fg_color=CARD_HI, button_color=CARD_HI, button_hover_color=LINE,
            dropdown_fg_color=CARD, text_color=TEXT)
        self.mic_menu.pack(side="left", padx=(6, 10))
        self.btn_mic = ctk.CTkButton(
            r3, text=T("自动测量"), width=96, height=30, corner_radius=9,
            font=F(12), fg_color=ACCENT, hover_color=ACCENT_H,
            command=self._mic_measure)
        self.btn_mic.pack(side="left")
        self.mic_note = ctk.CTkLabel(parent, text=T("用麦克风听两只音箱各自的拍点，"
                                                    "自动算出延迟差——不用敲击。"),
                                     font=F(11), text_color=MUTED, anchor="w")
        self.mic_note.pack(anchor="w", padx=24, pady=(2, 0))
        if getattr(self, "_mic_ids", None):
            ctk.CTkButton(parent, text=T("用麦克风自动测量"), width=160, height=26,
                          corner_radius=9, font=F(11), fg_color="transparent",
                          hover_color=CARD, text_color=MUTED,
                          command=self._lat_switch_auto).pack(anchor="w", padx=24,
                                                              pady=(2, 0))

        self._lat_verdict = ctk.CTkLabel(parent, text="", font=F(12, "bold"),
                                         text_color=OK, justify="left", anchor="w",
                                         wraplength=640)
        self._lat_verdict.pack(anchor="w", padx=24, pady=(4, 0))

        self.bind("<space>", self._lat_tap)
        self.focus_force()
        self._lane_tick()

    # -- 滑块 ------------------------------------------------------------
    def _vis_changed(self, v) -> None:
        ms = round(float(v))
        self.app.cfg.visual_delay_ms = float(ms)
        try:
            self.vis_lbl.configure(text=f"{ms:.0f} ms")
        except Exception:
            pass

    def _refresh_abs(self) -> None:
        """Show the absolute per-sink delay, which is what mixed transports need."""
        try:
            a = self.app.cfg.sinks[0].delay_ms
            b = self.app.cfg.sinks[1].delay_ms
            self.al_abs.configure(text=f"A {a:.0f} ms  ·  B {b:.0f} ms")
        except Exception:
            pass

    def _align_changed(self, v) -> None:
        ms = round(float(v))
        a, b = self.app.cfg.sinks[0], self.app.cfg.sinks[1]
        a.delay_ms = float(max(0.0, -ms))
        b.delay_ms = float(max(0.0, ms))
        self.app.cfg.auto_delay = False
        try:
            self.al_lbl.configure(text=self._align_text(ms))
            self._refresh_abs()
        except Exception:
            pass
        self.app.push()

    # -- 持续试听 --------------------------------------------------------
    def _toggle_loop(self, mode: str) -> None:
        if self._loop_mode == mode:
            self._stop_loop()
            return
        self._stop_loop(mute=False)
        cfg = self.app.cfg
        if not cfg.tap_device_id:
            self._err.set(T("先选监听源"))
            return
        if not (self.app.bridge and self.app.bridge.running):
            self._lat_status.configure(text=T("正在启动音频桥…"), text_color=MUTED)
            self.app.start()
        # single: 只留 A；dual: 两只都响
        for i, s in enumerate(cfg.sinks):
            s.mute = (mode == "single" and i != 0)
        self.app.push()
        self._loop_mode = mode
        self._loop_stop = threading.Event()
        self._loop_thread = threading.Thread(target=self._loop_worker,
                                             args=(mode,), daemon=True)
        self._loop_thread.start()
        self.btn_single.configure(fg_color=ACCENT_H if mode == "single" else CARD_HI)
        self.btn_dual.configure(fg_color=ACCENT_H if mode == "dual" else CARD_HI)
        self._lat_status.configure(
            text=T("单箱节拍：现在调「画面延迟」") if mode == "single"
            else T("双箱同步：现在调「左右对齐」"), text_color=WARN)

    def _unmute_all(self) -> None:
        try:
            for s in self.app.cfg.sinks:
                s.mute = False
            self.app.push()
        except Exception:
            pass

    def _stop_loop(self, mute: bool = True) -> None:
        ev = getattr(self, "_loop_stop", None)
        if ev is not None:
            ev.set()
        # play_click_track blocks for the whole track; silence the tail now
        # instead of letting it finish audibly
        if mute:
            try:
                for s in self.app.cfg.sinks:
                    s.mute = True
                self.app.push()
            except Exception:
                pass
        self._loop_mode = None
        try:
            self.btn_single.configure(fg_color=ACCENT)
            self.btn_dual.configure(fg_color=ACCENT)
            if getattr(self, "_lat_status", None) is not None:
                self._lat_status.configure(text=T("已停止"), text_color=MUTED)
        except Exception:
            pass

    def _loop_worker(self, mode: str) -> None:
        """Keep feeding a long click train so the user can adjust while it plays."""
        devices.com_init()
        try:
            while not self._loop_stop.is_set():
                devices.play_click_track(self.app.cfg.tap_device_id,
                                         beats=4, interval=INTERVAL,
                                         on_anchor=self._lat_anchor,
                                         lead_in=LEAD_IN)
        except Exception as exc:
            self._lat_error = str(exc)
        finally:
            devices.com_uninit()

    def _lat_anchor(self, t: float) -> None:
        self._t0 = t + LEAD_IN

    # -- 麦克风自动测量 --------------------------------------------------
    def _unmute_sinks(self) -> None:
        """Make sure both channels are audible again after a measurement."""
        try:
            for s in self.app.cfg.sinks:
                s.mute = False
            self.app.push()
        except Exception:
            pass

    def _mic_measure(self) -> None:
        if getattr(self, "_measuring", False):
            return
        cfg = self.app.cfg
        if not (cfg.tap_device_id and cfg.sinks[0].device_id and cfg.sinks[1].device_id):
            self._err.set(T("先选好监听源和两只音箱"))
            return
        mic_id = self._selected_mic_id()
        if not mic_id:
            self._err.set(T("没有可用的麦克风"))
            return

        # stop the loop WITHOUT muting: the measurement plays through the
        # sinks, and a muted sink is a silent one
        self._stop_loop(mute=False)
        self._unmute_sinks()
        self._measuring = True
        self._measure_result = None
        if getattr(self, "_lat_simple", False):
            self.big_btn.configure(state="disabled", text=T("测量中…"))
            self.simple_result.configure(text="")
            self.simple_status.configure(text=T("正在播放拍点并录音，约 10 秒…"),
                                         text_color=WARN)
        else:
            self.btn_mic.configure(state="disabled", text=T("测量中…"))
            self.mic_note.configure(text=T("正在播放拍点并录音，约 10 秒…"),
                                    text_color=WARN)
        if not (self.app.bridge and self.app.bridge.running):
            self.app.start()

        tap = cfg.tap_device_id
        a = cfg.sinks[0].device_id
        b = cfg.sinks[1].device_id

        def work() -> None:
            try:
                # the bridge needs a moment before the tap actually carries
                # audio; measuring into a cold engine gives nonsense
                for _ in range(40):
                    if self.app.bridge and self.app.bridge.running:
                        break
                    time.sleep(0.1)
                time.sleep(1.5)
                self._measure_result = measure.measure(tap, a, b, mic_id, reps=4)
            except Exception as exc:
                self._measure_result = {"error": str(exc), "delta_ms": None}

        threading.Thread(target=work, daemon=True).start()
        self.after(400, self._mic_poll)

    def _mic_poll(self) -> None:
        if self._measure_result is None:
            self.after(400, self._mic_poll)
            return
        res = self._measure_result
        self._measuring = False
        self._unmute_sinks()
        simple = getattr(self, "_lat_simple", False)
        if simple:
            self.big_btn.configure(state="normal", text=T("重新测量"))
        else:
            self.btn_mic.configure(state="normal", text=T("自动测量"))

        if res.get("error") or res.get("delta_ms") is None:
            msg = self._measure_error_text(res.get("error", ""))
            if simple:
                self.simple_status.configure(text=msg, text_color=DANGER,
                                             wraplength=520)
                self._draw_trace(res.get("trace"))
            else:
                self.mic_note.configure(text=msg, text_color=DANGER)
            return

        delta = float(res["delta_ms"])
        spread = float(res.get("spread_ms") or 0.0)
        measure.apply(self.app.cfg, delta)
        self.app.push()

        try:
            self.al_var.set(self._align_value())
            self.al_lbl.configure(text=self._align_text(self._align_value()))
            self._refresh_abs()
        except Exception:
            pass

        side = T("右 B 比左 A 慢 ") if delta >= 0 else T("左 A 比右 B 慢 ")
        good = spread <= 25
        if simple:
            self.simple_result.configure(
                text=f"{side}{abs(delta):.0f} ms",
                text_color=OK if good else WARN)
            self.simple_status.configure(
                text=(f"{T('已自动补偿。')}"
                      f"{T('离散 ±')}{spread:.1f} ms"
                      + ("" if good else T("，建议重测"))),
                text_color=OK if good else WARN)
            self._draw_trace(res.get("trace"))
        else:
            self.mic_note.configure(
                text=(f"{T('测得 ')}{side}{abs(delta):.0f} ms"
                      f"{T('，已自动补偿。离散 ±')}{spread:.1f} ms"),
                text_color=OK if good else WARN)

    # -- 波形（Debug 用） -------------------------------------------------
    def _draw_wave_empty(self) -> None:
        c = getattr(self, "wave", None)
        if c is None:
            return
        c.delete("all")
        c.create_text(280, 54, text=self._wave_hint, fill=MUTED,
                      font=(FAMILY, 10))

    def _draw_trace(self, trace) -> None:
        """Three lanes: raw mic, band A, band B -- with detected onsets.

        This is the debugging view: if a lane is flat the microphone never
        heard that speaker, and if both have peaks the markers show where the
        measurement thought they landed.
        """
        c = getattr(self, "wave", None)
        if c is None:
            return
        c.delete("all")
        if not trace:
            self._draw_wave_empty()
            return

        width, height = 560, 108
        lane_h = 30
        gap = 4
        top = 4
        dur = max(0.001, float(trace.get("duration") or 1.0))

        lanes = [
            (T("麦克风"), trace.get("raw") or [], [], MUTED),
            (f"A {float(trace.get('freq_a') or 0):.0f} Hz",
             trace.get("band_a") or [], trace.get("onsets_a") or [], ACCENT),
            (f"B {float(trace.get('freq_b') or 0):.0f} Hz",
             trace.get("band_b") or [], trace.get("onsets_b") or [], OK),
        ]
        peak_a = float(trace.get("peak_a") or 0.0)
        peak_b = float(trace.get("peak_b") or 0.0)
        loudest = max(peak_a, peak_b, 1e-9)

        for idx, (name, data, onsets, colour) in enumerate(lanes):
            y0 = top + idx * (lane_h + gap)
            c.create_rectangle(4, y0, width - 4, y0 + lane_h,
                               fill=CARD, outline=LINE, width=1)
            c.create_text(10, y0 + 9, anchor="w", text=name, fill=colour,
                          font=(FAMILY, 9))
            if not data:
                c.create_text(zh := width // 2, y0 + lane_h // 2,
                              text=T("无数据"), fill=MUTED, font=(FAMILY, 9))
                continue
            peak = max(max(data), 1e-9)
            n = len(data)
            pts = []
            for i, v in enumerate(data):
                xf = 4 + (width - 8) * i / max(1, n - 1)
                yf = y0 + lane_h - 3 - (lane_h - 12) * (v / peak)
                pts.extend((xf, yf))
            if len(pts) >= 4:
                c.create_line(*pts, fill=colour, width=1)
            for t in onsets:
                xf = 4 + (width - 8) * min(1.0, max(0.0, t / dur))
                c.create_line(xf, y0 + 2, xf, y0 + lane_h - 2,
                              fill=OK if colour != OK else ACCENT, width=1)
            if idx > 0:
                band_peak = (peak_a if idx == 1 else peak_b) / loudest
                if band_peak < 0.15:
                    c.create_text(width - 14, y0 + lane_h // 2, anchor="e",
                                  text=T("几乎无声"), fill=WARN,
                                  font=(FAMILY, 9, "bold"))

    def _measure_error_text(self, code: str) -> str:
        """Turn a measurement error code into something actionable."""
        if code == "one_side_silent":
            return T("这只麦克风属于其中一只音箱，回声消除把它自己的声音滤掉了。"
                     "换一个独立的麦克风，或者改用听感校准。")
        if code == "unstable":
            return T("两次测量结果对不上，环境噪声可能太大。可以重测，或改用听感校准。")
        if code == "clicks not detected":
            return T("录不到清晰的拍点。确认两只音箱都在响，麦克风能听到它们。")
        return f"{T('测量失败：')}{code}"

    # -- 看板 ------------------------------------------------------------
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
        w, h = 640, 84
        ty = 54
        tx = 452
        c.create_line(16, ty, w - 16, ty, fill=LINE, width=2)
        c.create_line(tx, ty - 24, tx, ty + 24, fill=MUTED, width=2)

        now = time.perf_counter()
        t0 = self._t0
        if t0 is None:
            c.create_text(w // 2, ty - 20, fill=MUTED, font=(FAMILY, 11),
                          text=T("点「单箱节拍」或「双箱同步」开始"))
            return

        # 拍点的视觉时刻 = 音频调度时刻 + 画面延迟（补偿音频链路延迟）
        shift = (self.app.cfg.visual_delay_ms or 0.0) / 1000.0
        span = 0.0
        for k in range(0, 200):
            bt = t0 + k * INTERVAL + shift
            dt = bt - now
            if dt < -0.25:
                continue
            if dt > LEAD:
                break
            x = tx - (dt / LEAD) * (tx - 20)
            near = max(0.0, 1.0 - abs(dt) / 0.3)
            past = dt < 0
            r = 8 + 4 * near
            c.create_oval(x - r, ty - r, x + r, ty + r,
                          fill=CARD_HI if past else ACCENT,
                          outline=LINE if past else ACCENT_H, width=2)
            span += 1
            if span > 3:
                break

        if self._loop_mode == "dual":
            c.create_text(24, 18, anchor="w", fill=MUTED, font=(FAMILY, 10),
                          text=T("双箱同步中"))

    # -- 自动估算（可选，给个起点） ---------------------------------------
    def _lat_tap(self, event=None) -> None:
        if self._t0 is None or self._track_done:
            return
        self._taps.append(time.perf_counter())
        self._tap_count = len(self._taps)

    def _lat_go(self) -> None:
        if self._lat_busy:
            return
        cfg = self.app.cfg
        if not cfg.tap_device_id or not cfg.sinks[0].device_id or not cfg.sinks[1].device_id:
            self._err.set(T("先选好监听源和两只音箱"))
            return
        self._err.set("")
        self._stop_loop()
        self._lat_busy = True
        self._taps = []
        self._lat_results = {}
        self._lat_verdict.configure(text="")
        if not (self.app.bridge and self.app.bridge.running):
            self.app.start()
            self.after(2600, lambda: self._lat_begin(0))
        else:
            self.after(300, lambda: self._lat_begin(0))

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
        self._tap_count = 0
        side = T("左 A") if idx == 0 else T("右 B")
        self._lat_status.configure(text=f"{side}{T(' 正在打拍子 —— 跟着敲空格')}",
                                   text_color=WARN)

        tap_id = cfg.tap_device_id

        def worker() -> None:
            devices.com_init()
            try:
                devices.play_click_track(tap_id, 6, INTERVAL,
                                         on_anchor=self._lat_anchor,
                                         lead_in=LEAD_IN)
            except Exception as exc:
                self._lat_error = str(exc)
            finally:
                devices.com_uninit()
                self._track_done = True

        threading.Thread(target=worker, daemon=True).start()
        self.after(150, self._lat_wait)

    def _lat_wait(self) -> None:
        if not self._track_done:
            self.after(120, self._lat_wait)
            return
        res = latency.estimate_offset(self._taps, self._t0, INTERVAL, 6)
        if res is None:
            self._lat_fail()
            return
        self._lat_results[self._lat_active] = res
        if self._lat_active == 0:
            self._lat_status.configure(text=T("左声道完成，稍等换右声道…"),
                                       text_color=MUTED)
            self.after(1300, lambda: self._lat_begin(1))
        else:
            self._lat_apply()

    def _lat_fail(self) -> None:
        self._lat_busy = False
        for s in self.app.cfg.sinks:
            s.mute = False
        self.app.push()
        msg = T("有效敲击太少，可以直接手动调，或者重来一次")
        if self._lat_error:
            msg = f"{T('播放失败：')}{self._lat_error}"
        self._lat_verdict.configure(text=msg, text_color=WARN)
        self._lat_status.configure(text=T("自动估算未完成"), text_color=MUTED)

    def _lat_apply(self) -> None:
        cfg = self.app.cfg
        for s in cfg.sinks:
            s.mute = False
        a = self._lat_results[0][0]
        b = self._lat_results[1][0]
        delay_a, delay_b, verdict = latency.alignment(a, b)
        cfg.auto_delay = False
        cfg.sinks[0].delay_ms = delay_a
        cfg.sinks[1].delay_ms = delay_b
        # 顺带把画面延迟预置成实测总延迟，作为手动微调的起点
        guess = max(0.0, min(400.0, (a + b) / 2.0))
        cfg.visual_delay_ms = round(guess)
        self.app.push()

        try:
            self.vis_var.set(cfg.visual_delay_ms)
            self.vis_lbl.configure(text=f"{cfg.visual_delay_ms:.0f} ms")
            self.al_var.set(self._align_value())
            self.al_lbl.configure(text=self._align_text(self._align_value()))
        except Exception:
            pass

        self._lat_verdict.configure(
            text=(f"{verdict}" + T("\n画面延迟已预置为 ")
                  + f"{cfg.visual_delay_ms:.0f}" + T(" ms，如果对不上再手动拖。")),
            text_color=OK)
        self._lat_status.configure(text=T("自动估算完成，可继续手动微调"),
                                   text_color=OK)
        self._lat_busy = False

    def _s_done(self, parent) -> None:
        cfg = self.app.cfg
        self.tray_var = ctk.BooleanVar(value=cfg.minimize_to_tray)
        a = cfg.sinks[0].device_name or T("未选")
        b = cfg.sinks[1].device_name or T("未选")
        self._text(parent, T("配置完成"), 16, OK, "bold", (22, 6))
        self._text(parent, f"{T('监听源   ')}{cfg.tap_device_name or T('未选')}", 12, MUTED,
                   "normal", (6, 2))
        self._text(parent, f"{T('左声道   ')}{a}", 12, MUTED, "normal", (0, 2))
        self._text(parent, f"{T('右声道   ')}{b}", 12, MUTED, "normal", (0, 10))
        ctk.CTkSwitch(parent, text=T("启动后最小化到托盘"), variable=self.tray_var,
                      font=F(13), progress_color=ACCENT, text_color=TEXT
                      ).pack(anchor="w", padx=24, pady=(6, 12))
        self._text(parent, T("点「完成并启动」后音频桥会立刻开始工作。"
                           "别忘了在主界面点一次「设为默认输出」。"),
                   11, MUTED, "normal", (10, 0))

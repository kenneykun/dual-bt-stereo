"""Split the latency step into a minimal mic mode and the full manual mode."""
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

p = Path("stereobridge/wizard.py")
s = p.read_text(encoding="utf-8")

# 1) rename the existing method -> full mode
old_def = "    def _s_latency(self, parent) -> None:"
if old_def not in s:
    print("MISS _s_latency def")
    raise SystemExit(1)
s = s.replace(old_def, "    def _s_latency_full(self, parent) -> None:", 1)

# 2) insert dispatcher + simple mode before it
new_block = '''    # -- 延迟校准：两种形态 ----------------------------------------------
    def _s_latency(self, parent) -> None:
        """Microphone present -> minimal UI; otherwise the full manual one."""
        mics = measure.microphones()
        if mics and not getattr(self, "_lat_manual", False):
            self._s_latency_simple(parent, mics)
        else:
            self._s_latency_full(parent, mics)

    def _best_mic_index(self, mics) -> int:
        """Prefer a mic that belongs to one of our speakers (usually the USB one)."""
        names = [n for _, n in mics]
        for d in self.app.devices:
            if not d.is_selectable:
                continue
            key = d.name.split("(")[-1].rstrip(")") if "(" in d.name else d.name
            for i, n in enumerate(names):
                if key and key[:8] in n:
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
        ctk.CTkLabel(box, text=f"{T('麦克风：')}{mics[self._mic_index][1]}",
                     font=F(11), text_color=MUTED).pack(pady=(0, 20))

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

'''
s = s.replace("    def _s_latency_full(self, parent) -> None:", new_block + "    def _s_latency_full(self, parent) -> None:", 1)

# 3) full mode builds its mic list; mark simple flag off
s = s.replace('''    def _s_latency_full(self, parent) -> None:
        self._taps = []''', '''    def _s_latency_full(self, parent) -> None:
        self._lat_simple = False
        self._taps = []''', 1)

# 4) _mic_measure / _mic_poll: support both layouts
s = s.replace('''        try:
            idx = self.mic_menu.cget("values").index(self.mic_menu.get())
            mic_id = self.mic_ids[idx]
        except Exception:
            self._err.set(T("没有可用的麦克风"))
            return''', '''        mic_id = self._selected_mic_id()
        if not mic_id:
            self._err.set(T("没有可用的麦克风"))
            return''', 1)

s = s.replace('''        self.btn_mic.configure(state="disabled", text=T("测量中…"))
        self.mic_note.configure(text=T("正在播放拍点并录音，约 10 秒…"), text_color=WARN)''',
'''        if getattr(self, "_lat_simple", False):
            self.big_btn.configure(state="disabled", text=T("测量中…"))
            self.simple_result.configure(text="")
            self.simple_status.configure(text=T("正在播放拍点并录音，约 10 秒…"),
                                         text_color=WARN)
        else:
            self.btn_mic.configure(state="disabled", text=T("测量中…"))
            self.mic_note.configure(text=T("正在播放拍点并录音，约 10 秒…"),
                                    text_color=WARN)''', 1)

s = s.replace('''        res = self._measure_result
        self._measuring = False
        self.btn_mic.configure(state="normal", text=T("自动测量"))

        if res.get("error") or res.get("delta_ms") is None:
            self.mic_note.configure(
                text=f"{T('测量失败：')}{res.get('error', '')}", text_color=DANGER)
            return''',
'''        res = self._measure_result
        self._measuring = False
        simple = getattr(self, "_lat_simple", False)
        if simple:
            self.big_btn.configure(state="normal", text=T("重新测量"))
        else:
            self.btn_mic.configure(state="normal", text=T("自动测量"))

        if res.get("error") or res.get("delta_ms") is None:
            msg = f"{T('测量失败：')}{res.get('error', '')}"
            if simple:
                self.simple_status.configure(text=msg, text_color=DANGER)
            else:
                self.mic_note.configure(text=msg, text_color=DANGER)
            return''', 1)

s = s.replace('''        side = T("右 B 比左 A 慢 ") if delta >= 0 else T("左 A 比右 B 慢 ")
        self.mic_note.configure(
            text=(f"{T('测得 ')}{side}{abs(delta):.0f} ms"
                  f"{T('，已自动补偿。离散 ±')}{spread:.1f} ms"),
            text_color=OK if spread <= 25 else WARN)''',
'''        side = T("右 B 比左 A 慢 ") if delta >= 0 else T("左 A 比右 B 慢 ")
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
        else:
            self.mic_note.configure(
                text=(f"{T('测得 ')}{side}{abs(delta):.0f} ms"
                      f"{T('，已自动补偿。离散 ±')}{spread:.1f} ms"),
                text_color=OK if good else WARN)''', 1)

p.write_text(s, encoding="utf-8")
print("wizard rewritten")

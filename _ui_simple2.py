"""i18n keys + the way back from full mode to the minimal one."""
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

# --- i18n -------------------------------------------------------------
i = Path("stereobridge/i18n.py")
t = i.read_text(encoding="utf-8")
entries = {
    "自动测量延迟": "Auto-measure latency",
    "用麦克风听两只音箱各自的拍点，自动算出差值。不用敲击，也不用靠耳朵判断。":
        "The mic hears each speaker's click and computes the difference. "
        "No tapping, no listening test.",
    "开始自动测量": "Start measurement",
    "麦克风：": "Microphone: ",
    "改用听感手动校准": "Calibrate by ear instead",
    "用麦克风自动测量": "Use the microphone instead",
    "重新测量": "Measure again",
    "已自动补偿。": "Correction applied.",
    "离散 ±": "spread ±",
    "，建议重测": ", consider re-running",
}
if "自动测量延迟" not in t:
    lines = "".join(
        '    "' + k + '": "' + v.replace('"', '\\"') + '",\n'
        for k, v in entries.items())
    t = t.replace("EN: dict[str, str] = {\n", "EN: dict[str, str] = {\n" + lines, 1)
    i.write_text(t, encoding="utf-8")
    print("i18n keys:", len(entries))

# --- way back in full mode -------------------------------------------
w = Path("stereobridge/wizard.py")
s = w.read_text(encoding="utf-8")
anchor = '''        self.mic_note.pack(anchor="w", padx=24, pady=(2, 0))
'''
addition = '''        self.mic_note.pack(anchor="w", padx=24, pady=(2, 0))
        if getattr(self, "_mic_ids", None):
            ctk.CTkButton(parent, text=T("用麦克风自动测量"), width=160, height=26,
                          corner_radius=9, font=F(11), fg_color="transparent",
                          hover_color=CARD, text_color=MUTED,
                          command=self._lat_switch_auto).pack(anchor="w", padx=24,
                                                              pady=(2, 0))
'''
if anchor in s and "用麦克风自动测量" not in s:
    s = s.replace(anchor, addition, 1)
    w.write_text(s, encoding="utf-8")
    print("back-link added")
else:
    print("no back-link added (anchor found: %s)" % (anchor in s))

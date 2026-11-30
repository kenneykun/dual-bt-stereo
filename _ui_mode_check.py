"""Check both calibration modes render and the minimal one measures."""
import sys

sys.stdout.reconfigure(encoding="utf-8")

import customtkinter as ctk

from stereobridge import config, devices, i18n
from stereobridge.gui import App

cfg = config.load()
cfg.language = "zh"
devs = devices.list_render_devices()
usb = next((d for d in devs if d.is_usb), None)
bt = next((d for d in devs if d.is_stereo_bt), None)
tap = next((d for d in devs if not d.is_bluetooth and not d.is_usb), None)
if usb and bt and tap:
    cfg.tap_device_id, cfg.tap_device_name = tap.id, tap.name
    cfg.sinks[0].device_id, cfg.sinks[0].device_name = usb.id, usb.name
    cfg.sinks[1].device_id, cfg.sinks[1].device_name = bt.id, bt.name
    for s in cfg.sinks:
        s.mute = False
        s.delay_ms = 0.0
config.save(cfg)
i18n.set_language("zh")
ctk.set_appearance_mode("dark")

app = App()
app.protocol("WM_DELETE_WINDOW", app.quit_app)
OUT = {}


def run():
    app.open_wizard()
    w = app.wizard
    w.goto(4)
    OUT["simple"] = getattr(w, "_lat_simple", None)
    OUT["has_big"] = hasattr(w, "big_btn")
    OUT["has_full"] = hasattr(w, "btn_single")
    w._lat_switch_manual()
    OUT["after_manual"] = getattr(w, "_lat_simple", None)
    OUT["full_now"] = hasattr(w, "btn_single")
    w._lat_switch_auto()
    OUT["back_simple"] = getattr(w, "_lat_simple", None)
    app.quit_app()


app.after(900, run)
app.after(20000, app.quit_app)
app.mainloop()

print("默认形态 simple =", OUT.get("simple"), "| 大按钮:", OUT.get("has_big"),
      "| 完整版控件:", OUT.get("has_full"))
print("切手动后 simple =", OUT.get("after_manual"), "| 完整版控件:", OUT.get("full_now"))
print("切回后 simple =", OUT.get("back_simple"))

ok = (OUT.get("simple") is True and OUT.get("has_big")
      and not OUT.get("has_full")
      and OUT.get("after_manual") is False and OUT.get("full_now")
      and OUT.get("back_simple") is True)
print("\nRESULT:", "PASS" if ok else "FAIL")
raise SystemExit(0 if ok else 1)

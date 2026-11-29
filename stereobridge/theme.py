"""Shared visual tokens (colours, font helper, window centring)."""
from __future__ import annotations

import customtkinter as ctk

BG = "#0d0f13"
CARD = "#161a21"
CARD_HI = "#1f242e"
LINE = "#2a303b"
TEXT = "#e9edf3"
MUTED = "#858e9e"
ACCENT = "#3d7dfa"
ACCENT_H = "#2f68d8"
OK = "#2ecc71"
WARN = "#f2b134"
DANGER = "#e74c3c"

FAMILY = "Microsoft YaHei UI"


def F(size: int, weight: str = "normal") -> ctk.CTkFont:
    return ctk.CTkFont(family=FAMILY, size=size, weight=weight)


def center(win, w: int, h: int) -> None:
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    win.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(0, (sh - h) // 2 - 30)}")

"""Цвета, шрифты и стили единой тёмной темы."""

import logging
import tkinter as tk
from tkinter import ttk


LOGGER = logging.getLogger(__name__)
BG = "#111827"
PANEL = "#1c2635"
PANEL_ALT = "#263448"
TEXT = "#f3f6fb"
MUTED = "#9baec5"
BLUE = "#3478f6"
BLUE_HOVER = "#2563da"
GREEN = "#2ec995"
RED = "#f07178"
BORDER = "#344358"
FONT = "Segoe UI"


def apply_theme(root: tk.Tk) -> None:
    """Настроить ttk и цвета главного окна."""
    LOGGER.info("theme.apply_theme")
    root.configure(background=BG)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=(FONT, 10), background=BG, foreground=TEXT)
    style.configure("TFrame", background=BG)
    style.configure("Panel.TFrame", background=PANEL)
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Muted.TLabel", background=BG, foreground=MUTED)
    style.configure("Panel.TLabel", background=PANEL, foreground=TEXT)
    style.configure("PanelMuted.TLabel", background=PANEL, foreground=MUTED)
    style.configure("Title.TLabel", background=BG, foreground=TEXT, font=(FONT, 22, "bold"))
    style.configure("CardValue.TLabel", background=PANEL, foreground=TEXT, font=(FONT, 26, "bold"))
    style.configure("TButton", padding=(13, 9), background=PANEL_ALT, foreground=TEXT, borderwidth=0)
    style.map("TButton", background=[("active", BORDER), ("disabled", PANEL)])
    style.configure("Accent.TButton", background=BLUE, foreground="white")
    style.map("Accent.TButton", background=[("active", BLUE_HOVER), ("disabled", PANEL_ALT)])
    style.configure("Danger.TButton", background="#763841", foreground="white")
    style.map("Danger.TButton", background=[("active", "#91414c")])
    style.configure("TEntry", padding=7, fieldbackground=PANEL_ALT, foreground=TEXT, bordercolor=BORDER)
    style.configure("TCombobox", padding=7, fieldbackground=PANEL_ALT, foreground=TEXT, background=PANEL_ALT)
    style.map("TCombobox", fieldbackground=[("readonly", PANEL_ALT)], foreground=[("readonly", TEXT)])
    style.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT, rowheight=32, borderwidth=0)
    style.map("Treeview", background=[("selected", BLUE)], foreground=[("selected", "white")])
    style.configure("Treeview.Heading", background=PANEL_ALT, foreground=TEXT, padding=8, font=(FONT, 10, "bold"))
    style.map("Treeview.Heading", background=[("active", BORDER)])
    style.configure("TScrollbar", background=PANEL_ALT, troughcolor=BG)

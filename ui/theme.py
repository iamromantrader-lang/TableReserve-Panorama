"""Цвета, шрифты и стили единой тёмной темы."""

import logging
import tkinter as tk
from tkinter import ttk


LOGGER = logging.getLogger(__name__)
BG = "#191817"
PANEL = "#22201F"
PANEL_ALT = "#302B27"
TEXT = "#F2ECE4"
MUTED = "#B2A89C"
GOLD = "#D5A95F"
GOLD_HOVER = "#E9BE79"
BROWN = "#654A2D"
WARN = "#E5B354"
GREEN = "#65C75D"
RED = "#E88373"
STATUS_COLORS = {
    "PENDING": WARN,
    "CONFIRMED": "#80B8F0",
    "SEATED": GREEN,
    "COMPLETED": MUTED,
    "CANCELLED": RED,
    "NO_SHOW": "#C78E8E",
}
BORDER = "#53483C"
ROW_ALT = "#292522"
SCROLL_THUMB = "#49413A"
SCROLL_ACTIVE = "#A78450"
FONT = "Segoe UI"
SPACE = 8
CONTENT_PAD = 24
SIDEBAR_WIDTH = 250


def apply_theme(root: tk.Tk) -> None:
    """Настроить ttk и цвета главного окна."""
    LOGGER.info("theme.apply_theme")
    root.configure(background=BG)
    root.option_add("*TCombobox*Listbox.background", PANEL_ALT)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", BROWN)
    root.option_add("*TCombobox*Listbox.selectForeground", TEXT)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=(FONT, 10), background=BG, foreground=TEXT)
    style.configure("TFrame", background=BG)
    style.configure("Panel.TFrame", background=PANEL)
    style.configure("Card.TFrame", background=PANEL, borderwidth=1, bordercolor=BORDER, relief="solid")
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Muted.TLabel", background=BG, foreground=MUTED)
    style.configure("Panel.TLabel", background=PANEL, foreground=TEXT)
    style.configure("PanelMuted.TLabel", background=PANEL, foreground=MUTED)
    style.configure("Title.TLabel", background=BG, foreground=TEXT, font=(FONT, 23, "bold"))
    style.configure("CardValue.TLabel", background=PANEL, foreground=GOLD, font=(FONT, 26, "bold"))
    style.configure("TButton", padding=(13, 9), background=PANEL_ALT, foreground=TEXT, borderwidth=1, bordercolor=BORDER, relief="flat", focusthickness=2, focuscolor=GOLD)
    style.configure("Duration.TButton", padding=(6, 5), background=PANEL_ALT, foreground=TEXT,
                    borderwidth=1, bordercolor=BORDER, relief="flat", focusthickness=2, focuscolor=GOLD)
    style.map("Duration.TButton", background=[("active", BORDER)], bordercolor=[("focus", GOLD)])
    style.map("TButton", background=[("active", BORDER), ("disabled", PANEL)], bordercolor=[("focus", GOLD)])
    style.configure("Accent.TButton", background=GOLD, foreground=BG, bordercolor=GOLD, font=(FONT, 10, "bold"))
    style.map("Accent.TButton", background=[("active", GOLD_HOVER), ("disabled", PANEL_ALT)])
    style.configure("Danger.TButton", background="#653A3A", foreground=TEXT)
    style.map("Danger.TButton", background=[("active", "#814747")])
    style.configure("TEntry", padding=8, fieldbackground=PANEL_ALT, foreground=TEXT,
                    bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, insertcolor=TEXT)
    style.map("TEntry", bordercolor=[("focus", GOLD)], lightcolor=[("focus", GOLD)],
              darkcolor=[("focus", GOLD)])
    style.configure("TCombobox", padding=8, fieldbackground=PANEL_ALT, foreground=TEXT,
                    background=PANEL_ALT, bordercolor=BORDER, lightcolor=BORDER,
                    darkcolor=BORDER, arrowcolor=GOLD)
    style.map("TCombobox", fieldbackground=[("readonly", PANEL_ALT), ("disabled", PANEL)],
              foreground=[("readonly", TEXT)],
              bordercolor=[("focus", GOLD)], lightcolor=[("focus", GOLD)], darkcolor=[("focus", GOLD)])
    style.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT,
                    rowheight=40, borderwidth=0, relief="flat")
    style.map("Treeview", background=[("selected", BROWN)], foreground=[("selected", TEXT)])
    # Clam's Treeview.field draws its own border, including a light focus edge.
    # The containing tk.Frame provides the single, fixed-color outer border.
    style.layout("Table.Treeview", [("Treeview.tree", {"sticky": "nsew"})])
    style.configure("Treeview.Heading", background=PANEL_ALT, foreground=GOLD, padding=10,
                    font=(FONT, 10, "bold"), borderwidth=0, relief="flat",
                    bordercolor=PANEL_ALT, lightcolor=PANEL_ALT, darkcolor=PANEL_ALT)
    style.map("Treeview.Heading", background=[("active", BORDER)])
    for orientation in ("Vertical", "Horizontal"):
        name = f"{orientation}.TScrollbar"
        style.configure(name, background=SCROLL_THUMB, troughcolor=PANEL, arrowcolor=GOLD,
                        bordercolor=PANEL, lightcolor=SCROLL_THUMB, darkcolor=SCROLL_THUMB,
                        gripcount=0, relief="flat", borderwidth=0)
        style.map(name, background=[("active", SCROLL_ACTIVE), ("pressed", GOLD)],
                  arrowcolor=[("active", GOLD_HOVER)])
    style.configure("Section.TLabel", background=BG, foreground=TEXT, font=(FONT, 13, "bold"))
    style.configure("Nav.TButton", anchor="w", padding=(15, 11), background=PANEL, foreground=TEXT, borderwidth=1, bordercolor=PANEL, focusthickness=2, focuscolor=GOLD)
    style.map("Nav.TButton", background=[("active", PANEL_ALT)], bordercolor=[("focus", GOLD)])
    style.configure("Active.Nav.TButton", anchor="w", padding=(15, 11), background=BROWN, foreground=TEXT, borderwidth=1, bordercolor=GOLD, focusthickness=2, focuscolor=GOLD)
    style.map("Active.Nav.TButton", background=[("active", BROWN)], foreground=[("active", TEXT)])

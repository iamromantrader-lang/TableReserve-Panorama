"""Повторно используемые заголовки, таблицы и строки действий."""

import logging
import tkinter as tk
from tkinter import ttk

from ui import theme


LOGGER = logging.getLogger(__name__)


def header(parent: tk.Widget, title: str, subtitle: str) -> ttk.Frame:
    """Создать заголовок экрана с описанием."""
    LOGGER.info("components.header")
    block = ttk.Frame(parent)
    ttk.Label(block, text=title, style="Title.TLabel").pack(anchor="w")
    ttk.Label(block, text=subtitle, style="Muted.TLabel").pack(anchor="w", pady=(4, 0))
    return block


def toolbar(parent: tk.Widget) -> ttk.Frame:
    """Создать строку кнопок с едиными отступами."""
    LOGGER.info("components.toolbar")
    block = ttk.Frame(parent)
    block.pack(fill="x", pady=(18, 12))
    return block


def table_view(parent: tk.Widget, columns: tuple[str, ...], headings: tuple[str, ...]) -> ttk.Treeview:
    """Создать растягиваемую таблицу со скроллом."""
    LOGGER.info("components.table_view")
    holder = ttk.Frame(parent, style="Panel.TFrame")
    holder.pack(fill="both", expand=True)
    view = ttk.Treeview(holder, columns=columns, show="headings", selectmode="browse")
    for column, heading in zip(columns, headings):
        view.heading(column, text=heading)
        view.column(column, width=150, minwidth=80, stretch=True)
    scrollbar = ttk.Scrollbar(holder, orient="vertical", command=view.yview)
    view.configure(yscrollcommand=scrollbar.set)
    view.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")
    return view


def status_label(parent: tk.Widget, text: str = "") -> tk.Label:
    """Создать строку состояния для сообщений успеха и ошибок."""
    LOGGER.info("components.status_label")
    label = tk.Label(parent, text=text, bg=theme.BG, fg=theme.MUTED, font=(theme.FONT, 10), anchor="w")
    label.pack(fill="x", pady=(10, 0))
    return label

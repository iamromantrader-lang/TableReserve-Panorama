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
    tk.Frame(block, bg=theme.BORDER, height=1).pack(fill="x", pady=(18, 0))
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
    holder = tk.Frame(parent, background=theme.BORDER, borderwidth=0,
                      highlightthickness=0, padx=1, pady=1)
    view = ttk.Treeview(holder, columns=columns, show="headings", selectmode="browse",
                        style="Table.Treeview")
    view.bind("<FocusIn>", lambda _event: holder.configure(background=theme.GOLD), add="+")
    view.bind("<FocusOut>", lambda _event: holder.configure(background=theme.BORDER), add="+")
    for column, heading in zip(columns, headings):
        view.heading(column, text=heading, anchor="w")
        view.column(column, width=200 if column in ("email", "start", "end") else 150, minwidth=90, stretch=True, anchor="w")
    scrollbar = ttk.Scrollbar(holder, orient="vertical", style="Vertical.TScrollbar", command=view.yview)
    horizontal = ttk.Scrollbar(holder, orient="horizontal", style="Horizontal.TScrollbar", command=view.xview)

    def update_scrollbar(widget: ttk.Scrollbar, first: str, last: str) -> None:
        """Показывать полосу только при наличии прокручиваемого содержимого."""
        widget.set(first, last)
        if float(first) <= 0.0 and float(last) >= 1.0:
            widget.grid_remove()
        elif not widget.grid_info():
            widget.grid()

    view.configure(yscrollcommand=lambda first, last: update_scrollbar(scrollbar, first, last),
                   xscrollcommand=lambda first, last: update_scrollbar(horizontal, first, last))
    view.tag_configure("stripe_even", background=theme.PANEL, foreground=theme.TEXT)
    view.tag_configure("stripe_odd", background=theme.ROW_ALT, foreground=theme.TEXT)
    holder.columnconfigure(0, weight=1)
    holder.rowconfigure(0, weight=1)
    view.grid(row=0, column=0, sticky="nsew")
    scrollbar.grid(row=0, column=1, sticky="ns")
    horizontal.grid(row=1, column=0, sticky="ew")
    return view


def stripe_rows(view: ttk.Treeview) -> None:
    """Чередовать близкие тёмные оттенки строк без изменения выделения."""
    LOGGER.info("components.stripe_rows")
    for index, item in enumerate(view.get_children()):
        tags = tuple(tag for tag in view.item(item, "tags") if tag not in ("stripe_even", "stripe_odd"))
        view.item(item, tags=(*tags, "stripe_odd" if index % 2 else "stripe_even"))


def expand_table(view: ttk.Treeview) -> None:
    """Разместить таблицу после строк, которым нужна фиксированная высота."""
    view.master.pack(fill="both", expand=True)


def status_label(parent: tk.Widget, text: str = "") -> tk.Label:
    """Создать строку состояния для сообщений успеха и ошибок."""
    LOGGER.info("components.status_label")
    label = tk.Label(parent, text=text, bg=theme.BG, fg=theme.MUTED, font=(theme.FONT, 10), anchor="w")
    label.pack(side="bottom", fill="x", pady=(10, 0))
    return label

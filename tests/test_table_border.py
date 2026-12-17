"""Проверка общей рамки таблиц без подключения к базе данных."""

import tkinter as tk
from tkinter import ttk

import pytest

from ui import components, theme


def _elements(layout):
    for name, options in layout:
        yield name
        yield from _elements(options.get("children", ()))


def test_table_has_one_fixed_border_and_no_native_focus_outline():
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"Tk display unavailable: {exc}")
    try:
        theme.apply_theme(root)
        view = components.table_view(root, ("name",), ("Name",))
        holder = view.master
        holder.pack(fill="both", expand=True)
        root.update()

        style = ttk.Style(root)
        assert style.lookup("Card.TFrame", "bordercolor") == theme.BORDER
        assert str(style.lookup("Card.TFrame", "borderwidth")) == "1"
        assert isinstance(holder, tk.Frame)
        assert holder.cget("background") == theme.BORDER
        assert int(holder.cget("padx")) == int(holder.cget("pady")) == 1
        assert int(holder.cget("borderwidth")) == 0
        assert int(holder.cget("highlightthickness")) == 0
        assert view.winfo_x() == view.winfo_y() == 1
        assert view.cget("style") == "Table.Treeview"

        # Clam's Treeview.field can paint a light edge when the table gains focus.
        # The table layout must not contain any native field, border or focus element.
        for state in ((), ("focus",)):
            view.state(state if state else ("!focus",))
            elements = tuple(_elements(style.layout(view.cget("style"))))
            assert elements == ("Treeview.tree",)
        view.event_generate("<FocusIn>")
        root.update()
        assert holder.cget("background") == theme.GOLD
        view.event_generate("<FocusOut>")
        root.update()
        assert holder.cget("background") == theme.BORDER
        row = view.insert("", "end", values=("Alice",))
        view.selection_set(row)
        view.focus(row)
        assert view.selection() == (row,)
        assert view.focus() == row
    finally:
        root.destroy()

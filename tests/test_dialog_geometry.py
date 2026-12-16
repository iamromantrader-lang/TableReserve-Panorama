"""Геометрия модальной формы при моделируемой рабочей области Windows."""

import gc
import tkinter as tk
from tkinter import ttk

import pytest

from ui.dialogs import FormDialog


def descendants(widget):
    """Перечислить дочерние виджеты формы для проверки прокрутки."""
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


def test_long_dialog_fits_work_areas_and_keeps_actions_visible(monkeypatch):
    """Обе рабочие области проверяются в одном Tk интерпретаторе."""
    root = tk.Tk()
    root.geometry("1200x650+0+0")
    fields = [(f"field_{index}", f"Поле {index}", f"value-{index}", None) for index in range(18)]
    dialog = None
    try:
        root.update_idletasks()
        for work_width, work_height in ((1366, 728), (800, 550)):
            monkeypatch.setattr("ui.dialogs._work_area", lambda _owner, w=work_width, h=work_height: (0, 0, w, h))
            received = []
            dialog = FormDialog(root, "Длинная форма", fields, lambda values, _dialog: received.append(values))
            root.update()
            assert dialog.winfo_exists()
            assert 0 <= dialog.winfo_x() <= work_width - dialog.winfo_width()
            assert 0 <= dialog.winfo_y() <= work_height - dialog.winfo_height()
            assert dialog.winfo_width() <= work_width - 16
            assert dialog.winfo_height() <= work_height - 48
            assert dialog.save_button.winfo_ismapped()
            assert dialog.save_button.winfo_rootx() >= 0
            assert dialog.save_button.winfo_rootx() + dialog.save_button.winfo_width() <= work_width
            assert dialog.save_button.winfo_rooty() + dialog.save_button.winfo_height() <= work_height
            cancel = next(child for child in descendants(dialog) if isinstance(child, ttk.Button) and child.cget("text") == "Отмена")
            assert cancel.winfo_ismapped()
            assert cancel.winfo_rooty() + cancel.winfo_height() <= work_height
            canvas = next(child for child in descendants(dialog) if isinstance(child, tk.Canvas))
            scrollbar = next(child for child in descendants(dialog) if isinstance(child, ttk.Scrollbar))
            assert scrollbar.winfo_ismapped()
            assert canvas.yview()[1] < 1
            canvas.yview_moveto(1)
            root.update()
            assert canvas.yview()[1] == pytest.approx(1)
            dialog.save_button.invoke()
            assert received and received[0]["field_17"] == "value-17"
            cancel.invoke()
            root.update()
            assert not dialog.winfo_exists()
            dialog = None
    finally:
        if dialog is not None and dialog.winfo_exists():
            dialog.destroy()
        root.destroy()
        # Обработчики Tk создают циклы ссылок; завершим их в Tk потоке.
        gc.collect()

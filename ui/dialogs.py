"""Модальные формы с центрированием и прокруткой при малой высоте экрана."""

import ctypes
import logging
import sys
import tkinter as tk
from ctypes import wintypes
from tkinter import ttk
from typing import Callable

from ui import theme
from ui.datetime_inputs import DateInput, DurationPicker, TimeInput, next_day_hint


LOGGER = logging.getLogger(__name__)


def _work_area(root: tk.Misc) -> tuple[int, int, int, int]:
    """Вернуть рабочую область Windows или размеры экрана как запасной вариант."""
    LOGGER.info("dialogs._work_area")
    if sys.platform == "win32":
        try:
            area = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(area), 0):
                return area.left, area.top, area.right, area.bottom
        except (AttributeError, OSError):
            pass
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()


class FormDialog(tk.Toplevel):
    """Показывает поля ввода и передаёт значения экрану при сохранении."""

    def __init__(self, parent, title: str, fields: list[tuple[str, str, str, tuple[str, ...] | None]],
                 on_submit: Callable[[dict[str, str], "FormDialog"], None]) -> None:
        """Построить форму, где каждое поле имеет ключ, подпись и значение."""
        LOGGER.info("FormDialog.__init__")
        super().__init__(parent)
        owner = parent.winfo_toplevel()
        self.title(title)
        self.configure(background=theme.PANEL)
        self.resizable(False, False)
        self.transient(owner)
        self.on_submit = on_submit
        self._busy = False
        self.inputs: dict[str, tk.Widget] = {}
        body = ttk.Frame(self, style="Panel.TFrame", padding=(24, 20))
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=title, style="Panel.TLabel", font=(theme.FONT, 15, "bold")).pack(anchor="w", pady=(0, 16))
        holder = ttk.Frame(body, style="Panel.TFrame")
        holder.pack(fill="both", expand=True)
        canvas = tk.Canvas(holder, bg=theme.PANEL, highlightthickness=0, borderwidth=0, width=380)
        scrollbar = ttk.Scrollbar(holder, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        form = ttk.Frame(canvas, style="Panel.TFrame")
        form_window = canvas.create_window((0, 0), window=form, anchor="nw")
        form.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(form_window, width=event.width))
        for key, label, value, choices in fields:
            ttk.Label(form, text=label, style="Panel.TLabel").pack(anchor="w", pady=(8, 4))
            if choices is None:
                if key == "date" or key.endswith("_date"):
                    widget = DateInput(form, value, width=38)
                elif key.endswith("_time"):
                    widget = TimeInput(form, value, width=36)
                else:
                    widget = ttk.Entry(form, width=38)
                    widget.insert(0, value)
            else:
                widget = ttk.Combobox(form, width=36, values=choices, state="readonly")
                if value in choices:
                    widget.set(value)
                elif not value and choices:
                    widget.current(0)
            widget.pack(fill="x", pady=(0, 3))
            self.inputs[key] = widget
        if {"date", "start_time", "end_time"} <= self.inputs.keys():
            hint = ttk.Label(form, text="", style="PanelMuted.TLabel")
            hint.pack(anchor="w")
            changed = lambda _event=None: next_day_hint(self.inputs, hint)
            self.inputs["date"].on_change = changed
            for key in ("start_time", "end_time"):
                self.inputs[key].bind("<KeyRelease>", changed)
                self.inputs[key].bind("<<ComboboxSelected>>", changed)
            changed()
            ttk.Label(form, text="Быстрая длительность", style="Panel.TLabel").pack(anchor="w", pady=(8, 4))
            DurationPicker(form, self.inputs, on_change=changed).pack(anchor="w")
        elif {"start_date", "start_time", "end_date", "end_time"} <= self.inputs.keys():
            ttk.Label(form, text="Быстрая длительность", style="Panel.TLabel").pack(anchor="w", pady=(8, 4))
            DurationPicker(form, self.inputs).pack(anchor="w")
        actions = ttk.Frame(body, style="Panel.TFrame")
        actions.pack(fill="x", pady=(10, 0))
        self.cancel_button = ttk.Button(actions, text="Отмена", command=self._request_close)
        self.cancel_button.pack(side="right", padx=(8, 0))
        self.save_button = ttk.Button(actions, text="Сохранить", style="Accent.TButton", command=self._save)
        self.save_button.pack(side="right")
        self.busy_note = ttk.Label(body, text="", style="PanelMuted.TLabel")
        self.busy_note.pack(anchor="w", pady=(6, 0))
        self._place(owner, canvas, form, scrollbar)
        self.bind("<Escape>", lambda _event: self._request_close())
        self.bind("<Control-Return>", lambda _event: self._save())
        self.protocol("WM_DELETE_WINDOW", self._request_close)
        self.grab_set()
        if self.inputs:
            next(iter(self.inputs.values())).focus_set()

    def _place(self, owner: tk.Misc, canvas: tk.Canvas, form: ttk.Frame,
               scrollbar: ttk.Scrollbar) -> None:
        """Ограничить высоту рабочей областью и центрировать форму."""
        LOGGER.info("FormDialog._place")
        owner.update_idletasks()
        self.update_idletasks()
        left, top, right, bottom = _work_area(owner)
        work_width, work_height = right - left, bottom - top
        desired_form_height = form.winfo_reqheight()
        canvas.configure(height=desired_form_height)
        self.update_idletasks()
        other_height = self.winfo_reqheight() - canvas.winfo_reqheight()
        max_client_height = max(300, work_height - 100)
        canvas_height = max(120, min(desired_form_height, max_client_height - other_height))
        canvas.configure(height=canvas_height)
        if desired_form_height > canvas_height:
            scrollbar.pack(side="right", fill="y")
            canvas.bind("<MouseWheel>", lambda event: canvas.yview_scroll(-int(event.delta / 120), "units"))
        self.update_idletasks()
        width = min(max(self.winfo_reqwidth(), 430), max(300, work_width - 32))
        height = min(self.winfo_reqheight(), max_client_height)
        owner_width = max(owner.winfo_width(), owner.winfo_reqwidth())
        owner_height = max(owner.winfo_height(), owner.winfo_reqheight())
        x = owner.winfo_rootx() + (owner_width - width) // 2
        y = owner.winfo_rooty() + (owner_height - height) // 2
        x = max(left + 8, min(x, right - width - 8))
        y = max(top + 8, min(y, bottom - height - 48))
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _save(self) -> None:
        """Передать введённые строки без обращения к базе в Tk потоке."""
        LOGGER.info("FormDialog._save")
        if self._busy:
            return
        values = {key: widget.get().strip() for key, widget in self.inputs.items()}
        self.on_submit(values, self)

    def _request_close(self) -> None:
        """Не закрывать форму, пока сохранение уже выполняется."""
        LOGGER.info("FormDialog._request_close")
        if self._busy:
            self.busy_note.configure(text="Дождитесь завершения сохранения.")
            return
        self.destroy()

    def set_busy(self, busy: bool) -> None:
        """Предотвратить повторное сохранение до ответа Backend."""
        LOGGER.info("FormDialog.set_busy")
        self._busy = busy
        self.save_button.state(["disabled"] if busy else ["!disabled"])
        self.cancel_button.state(["disabled"] if busy else ["!disabled"])
        self.busy_note.configure(text="Сохранение…" if busy else "")

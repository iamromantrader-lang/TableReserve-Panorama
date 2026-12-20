"""Переиспользуемые поля даты, времени и длительности в стиле Panorama."""

import calendar
import tkinter as tk
from datetime import date, datetime, timedelta, timezone
from tkinter import ttk
from tkinter import messagebox

from ui import theme
from ui.formatting import format_date, parse_date, parse_local


MONTHS = ("Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
          "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь")
WEEKDAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
DURATIONS = (30, 60, 90, 120, 150, 180, 240)


def shifted_month(year: int, month: int, step: int) -> tuple[int, int]:
    index = (year - 1) * 12 + month - 1 + step
    if not 0 <= index < 9999 * 12:
        return year, month
    return divmod(index, 12)[0] + 1, divmod(index, 12)[1] + 1


def month_grid(year: int, month: int) -> list[list[int]]:
    """Дни месяца без создания дат соседних лет за пределами 0001..9999."""
    return calendar.Calendar(firstweekday=0).monthdayscalendar(year, month)


def duration_end(day: str, clock: str, minutes: int) -> tuple[str, str]:
    if minutes not in DURATIONS:
        raise ValueError("Недопустимая длительность")
    end = parse_local(day, clock) + timedelta(minutes=minutes)
    return format_date(end.date()), end.strftime("%H:%M")


def booking_interval(day: str, start_clock: str, end_clock: str):
    """Разобрать интервал брони: более раннее окончание означает следующие сутки."""
    start = parse_local(day, start_clock)
    if end_clock.strip() == start_clock.strip():
        raise ValueError("Время окончания должно отличаться от времени начала")
    try:
        end_day = start.date() + timedelta(days=end_clock.strip() < start_clock.strip())
    except OverflowError as exc:
        raise ValueError("Дата окончания вне допустимого диапазона") from exc
    end = parse_local(format_date(end_day), end_clock)
    if end.astimezone(timezone.utc) - start.astimezone(timezone.utc) >= timedelta(days=1):
        raise ValueError("Длительность брони должна быть меньше 24 часов")
    return start, end


def next_day_hint(fields, label):
    """Обновить подсказку без проверки неполного пользовательского ввода."""
    try:
        start, end = booking_interval(*(fields[key].get() for key in ("date", "start_time", "end_time")))
        label.configure(text="Окончание на следующий день" if end.date() != start.date() else "")
    except (ValueError, OverflowError):
        label.configure(text="")


class DateInput(ttk.Frame):
    """Редактируемое поле даты со всплывающим календарём."""

    def __init__(self, parent, value: str = "", *, on_change=None, width=23):
        super().__init__(parent, style="Panel.TFrame")
        self.on_change = on_change
        self.popup = None
        self.entry = ttk.Entry(self, width=width)
        self.entry.insert(0, value)
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<KeyRelease>", self._changed)
        self.entry.bind("<Alt-Down>", self._open_event)
        self.entry.bind("<Button-1>", self._open_event, add="+")
        ttk.Button(self, text="▦", width=3, command=self.open_calendar).pack(side="left", padx=(4, 0))

    def get(self):
        return self.entry.get()

    def insert(self, index, text):
        self.entry.insert(index, text)

    def delete(self, first, last=None):
        self.entry.delete(first, last)

    def bind(self, sequence=None, func=None, add=None):
        if sequence == "<KeyRelease>" and func is not None:
            return self.entry.bind(sequence, func, add="+")
        return super().bind(sequence, func, add)

    def focus_set(self):
        return self.entry.focus_set()

    def _changed(self, _event=None):
        if self.on_change:
            self.on_change()

    def _open_event(self, _event):
        # Обработка клика самим ttk.Entry затем возвращает фокус полю.
        self.after_idle(self.open_calendar)

    def open_calendar(self):
        if self.popup is not None and self.popup.winfo_exists():
            self.popup.lift()
            self.popup.focus_force()
            return
        try:
            selected = parse_date(self.get())
        except ValueError:
            selected = date.today()
        self.popup = CalendarPopup(self, selected, self._select)

    def _select(self, selected: date):
        self.entry.delete(0, "end")
        self.entry.insert(0, format_date(selected))
        self._changed()


class CalendarPopup(tk.Toplevel):
    """Календарь с понедельника и управлением клавиатурой."""

    def __init__(self, field: DateInput, selected: date, on_select):
        super().__init__(field)
        self.field = field
        self.selected = selected
        self.cursor = selected
        self.on_select = on_select
        self.year, self.month = selected.year, selected.month
        self.overrideredirect(True)
        self.configure(background=theme.BORDER)
        outer = ttk.Frame(self, style="Panel.TFrame", padding=10)
        outer.pack(padx=1, pady=1)
        nav = ttk.Frame(outer, style="Panel.TFrame")
        nav.pack(fill="x")
        ttk.Button(nav, text="‹", width=3, command=lambda: self._shift(-1)).pack(side="left")
        self.heading = ttk.Label(nav, style="Panel.TLabel", font=(theme.FONT, 11, "bold"))
        self.heading.pack(side="left", expand=True, padx=8)
        ttk.Button(nav, text="›", width=3, command=lambda: self._shift(1)).pack(side="right")
        ttk.Button(nav, text="«", width=3, command=lambda: self._shift(-12)).pack(side="left", padx=(4, 0))
        ttk.Button(nav, text="»", width=3, command=lambda: self._shift(12)).pack(side="right", padx=(0, 4))
        self.grid_frame = ttk.Frame(outer, style="Panel.TFrame")
        self.grid_frame.pack(pady=(8, 0))
        ttk.Button(outer, text="Сегодня", command=lambda: self._choose(date.today())).pack(fill="x", pady=(8, 0))
        self._render()
        self.update_idletasks()
        x = field.winfo_rootx()
        y = field.winfo_rooty() + field.winfo_height()
        x = min(x, self.winfo_screenwidth() - self.winfo_reqwidth() - 8)
        y = min(y, self.winfo_screenheight() - self.winfo_reqheight() - 8)
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.bind("<Left>", lambda e: self._move(-1))
        self.bind("<Right>", lambda e: self._move(1))
        self.bind("<Up>", lambda e: self._move(-7))
        self.bind("<Down>", lambda e: self._move(7))
        self.bind("<Prior>", lambda e: self._shift(-12 if e.state & 0x1 else -1))
        self.bind("<Next>", lambda e: self._shift(12 if e.state & 0x1 else 1))
        self.bind("<Return>", lambda e: self._choose(self.cursor))
        self.bind("<space>", lambda e: self._choose(self.cursor))
        self.bind("<Escape>", self._close)
        self.focus_force()

    def _close(self, _event=None):
        """Закрыть календарь и вернуть фокус в редактируемое поле."""
        self.destroy()
        self.field.entry.focus_force()

    def _shift(self, step):
        self.year, self.month = shifted_month(self.year, self.month, step)
        last = calendar.monthrange(self.year, self.month)[1]
        self.cursor = date(self.year, self.month, min(self.cursor.day, last))
        self._render()

    def _move(self, days):
        try:
            self.cursor += timedelta(days=days)
        except OverflowError:
            return
        self.year, self.month = self.cursor.year, self.cursor.month
        self._render()

    def _choose(self, day):
        self.on_select(day)
        self.destroy()
        self.field.entry.focus_force()

    def _render(self):
        for child in self.grid_frame.winfo_children():
            child.destroy()
        self.heading.configure(text=f"{MONTHS[self.month - 1]} {self.year}")
        for col, name in enumerate(WEEKDAYS):
            ttk.Label(self.grid_frame, text=name, style="PanelMuted.TLabel", width=4,
                      anchor="center").grid(row=0, column=col)
        today = date.today()
        for row, week in enumerate(month_grid(self.year, self.month), 1):
            for col, number in enumerate(week):
                if not number:
                    continue
                day = date(self.year, self.month, number)
                style = "Accent.TButton" if day == self.cursor else "TButton"
                label = str(day.day)
                if day == self.selected:
                    label += "✓"
                if day == today:
                    label = "•" + label
                button = ttk.Button(self.grid_frame, text=label, width=4,
                                    style=style, command=lambda value=day: self._choose(value))
                button.grid(row=row, column=col, padx=1, pady=1)


class TimeInput(ttk.Combobox):
    """Редактируемый список времени с шагом 15 минут."""

    def __init__(self, parent, value: str = "", *, width=23, on_change=None):
        values = tuple(f"{hour:02d}:{minute:02d}" for hour in range(24) for minute in range(0, 60, 15))
        super().__init__(parent, width=width, values=values, state="normal")
        self.insert(0, value)
        if on_change:
            self.bind("<KeyRelease>", lambda _event: on_change())
            self.bind("<<ComboboxSelected>>", lambda _event: on_change())


class DurationPicker(ttk.Frame):
    """Кнопки длительности; выбор явно обновляет редактируемое окончание."""

    def __init__(self, parent, fields, *, on_change=None, columns=4, button_width=7):
        super().__init__(parent, style="Panel.TFrame")
        self.fields = fields
        self.on_change = on_change
        for minutes in DURATIONS:
            label = f"{minutes // 60} ч" if minutes % 60 == 0 else f"{minutes} мин"
            index = DURATIONS.index(minutes)
            ttk.Button(self, text=label, width=button_width, style="Duration.TButton",
                       command=lambda value=minutes: self.select(value)).grid(
                           row=index // columns, column=index % columns, padx=(0, 3), pady=(0, 3))

    def select(self, minutes):
        try:
            day_key = "date" if "date" in self.fields else "start_date"
            day, clock = duration_end(self.fields[day_key].get(), self.fields["start_time"].get(), minutes)
        except (ValueError, OverflowError) as error:
            messagebox.showerror("Проверьте время", str(error), parent=self)
            return
        updates = (("end_time", clock),) if "date" in self.fields else (("end_date", day), ("end_time", clock))
        for key, value in updates:
            field = self.fields[key]
            field.delete(0, "end")
            field.insert(0, value)
        if self.on_change:
            self.on_change()

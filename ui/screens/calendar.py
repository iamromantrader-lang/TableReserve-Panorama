"""Дневная и недельная шкала реальных бронирований."""

import logging
from datetime import date, datetime, time, timedelta, timezone
import tkinter as tk
from tkinter import messagebox, ttk

from models.booking import STATUS_LABELS
from ui import components, theme
from ui.datetime_inputs import DateInput
from ui.formatting import LOCAL_ZONE, format_date, parse_date, parse_local, places
from ui.screens.base import Screen


LOGGER = logging.getLogger(__name__)
HOUR_HEIGHT = 56
RULER_WIDTH = 52
COLORS = theme.STATUS_COLORS


def period_days(selected: date, mode: str) -> tuple[date, ...]:
    """Вернуть даты видимого дня или недели с понедельника."""
    first = selected if mode == "День" else selected - timedelta(days=selected.weekday())
    return tuple(first + timedelta(days=offset) for offset in range(1 if mode == "День" else 7))


def booking_segments(bookings, days: tuple[date, ...]):
    """Разрезать полуоткрытые UTC интервалы по локальным границам суток."""
    result = []
    for day in days:
        midnight = datetime.combine(day, time.min, LOCAL_ZONE)
        next_midnight = midnight + timedelta(days=1)
        day_start = midnight.astimezone(timezone.utc)
        day_end = next_midnight.astimezone(timezone.utc)
        for booking in bookings:
            start = max(booking.start_at, day_start)
            end = min(booking.end_at, day_end)
            if start < end:
                result.append((day, start.astimezone(LOCAL_ZONE), end.astimezone(LOCAL_ZONE), booking))
    return result


def segment_lanes(segments):
    """Дать пересекающимся блокам стабильные колонки внутри одной группы."""
    result = []
    for day in sorted({item[0] for item in segments}):
        ordered = sorted((item for item in segments if item[0] == day), key=lambda item: (item[1], item[2], item[3].id))
        groups = []
        group = []
        latest_end = None
        for item in ordered:
            if group and item[1] >= latest_end:
                groups.append(group)
                group = []
            group.append(item)
            latest_end = max(latest_end, item[2]) if latest_end else item[2]
        if group:
            groups.append(group)
        for group in groups:
            lane_ends = []
            placed = []
            for item in group:
                lane = next((index for index, end in enumerate(lane_ends) if end <= item[1]), len(lane_ends))
                if lane == len(lane_ends):
                    lane_ends.append(item[2])
                else:
                    lane_ends[lane] = item[2]
                placed.append((item, lane))
            result.extend((item, lane, len(lane_ends)) for item, lane in placed)
    return result


class CalendarScreen(Screen):
    """Рисует календарь и открывает существующий экран бронирований."""

    def __init__(self, parent, app):
        LOGGER.info("CalendarScreen.__init__")
        super().__init__(parent, app)
        self.tables = []
        self.bookings = []
        self.generation = 0
        components.header(self, "Календарь", "Брони по дням и часам").pack(fill="x")
        controls = ttk.Frame(self)
        controls.pack(fill="x", pady=(14, 8))
        navigation = ttk.Frame(controls)
        navigation.pack(fill="x")
        options = ttk.Frame(controls)
        options.pack(fill="x", pady=(4, 0))
        for title, command in (("‹", lambda: self._shift(-1)), ("Сегодня", self._today),
                               ("›", lambda: self._shift(1))):
            ttk.Button(navigation, text=title, command=command).pack(side="left", padx=(0, 5))
        self.day = DateInput(navigation, format_date(datetime.now(LOCAL_ZONE).date()),
                             on_change=self._date_changed, width=12)
        self.day.pack(side="left", padx=8)
        self.mode = ttk.Combobox(options, values=("День", "Неделя"), state="readonly", width=9)
        self.mode.set("Неделя")
        self.mode.pack(side="left", padx=(0, 8))
        self.mode.bind("<<ComboboxSelected>>", lambda _event: self._render())
        ttk.Button(options, text="Обновить", command=self.refresh).pack(side="left")
        filters = ttk.Frame(self)
        filters.pack(fill="x", pady=(0, 8))
        ttk.Label(filters, text="Столик:").pack(side="left", padx=(0, 4))
        self.table_filter = ttk.Combobox(filters, state="readonly", width=23)
        self.table_filter.pack(side="left", padx=(0, 12))
        self.table_filter.bind("<<ComboboxSelected>>", lambda _event: self._render())
        ttk.Label(filters, text="Статус:").pack(side="left", padx=(0, 4))
        self.status_filter = ttk.Combobox(filters, state="readonly", width=24,
                                          values=("Все статусы", *STATUS_LABELS.values()))
        self.status_filter.set("Все статусы")
        self.status_filter.pack(side="left")
        self.status_filter.bind("<<ComboboxSelected>>", lambda _event: self._render())
        self.heading = ttk.Label(self, style="Section.TLabel")
        self.heading.pack(anchor="w", pady=(0, 5))
        grid = ttk.Frame(self)
        grid.pack(fill="both", expand=True)
        grid.columnconfigure(0, weight=1)
        grid.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(grid, bg=theme.PANEL, highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vertical = ttk.Scrollbar(grid, orient="vertical", command=self.canvas.yview)
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(grid, orient="horizontal", command=self.canvas.xview)
        horizontal.grid(row=1, column=0, sticky="ew")
        self.canvas.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.canvas.bind("<Configure>", lambda _event: self._render())
        self.canvas.bind("<MouseWheel>", lambda event: self.canvas.yview_scroll(-int(event.delta / 120), "units"))
        self.status = components.status_label(self)
        self.refresh()

    def _date_changed(self):
        LOGGER.info("CalendarScreen._date_changed")
        self._render()

    def _set_date(self, value):
        self.day.delete(0, "end")
        self.day.insert(0, format_date(value))
        self._render()

    def _today(self):
        LOGGER.info("CalendarScreen._today")
        self._set_date(datetime.now(LOCAL_ZONE).date())

    def _shift(self, direction):
        LOGGER.info("CalendarScreen._shift")
        try:
            day = parse_date(self.day.get())
            self._set_date(day + timedelta(days=direction * (7 if self.mode.get() == "Неделя" else 1)))
        except (ValueError, OverflowError) as error:
            messagebox.showerror("Проверьте дату", str(error), parent=self)

    def refresh(self):
        LOGGER.info("CalendarScreen.refresh")
        self.generation += 1
        generation = self.generation
        backend = self.backend
        self.note("Загрузка…", loading=True)

        def loaded(data):
            if generation != self.generation:
                return
            self.tables, self.bookings = data
            old = self.table_filter.get()
            values = ("Все столики", *(f"Столик №{item.number} · {places(item.capacity)}" for item in self.tables))
            self.table_filter.configure(values=values)
            self.table_filter.set(old if old in values else "Все столики")
            self._render()
            self.note("Данные обновлены")

        self.run(lambda: (backend.list_tables(), backend.list_bookings()), loaded)

    def _render(self):
        LOGGER.info("CalendarScreen._render")
        if not self.canvas.winfo_exists():
            return
        try:
            days = period_days(parse_date(self.day.get()), self.mode.get())
        except (ValueError, OverflowError):
            self.canvas.delete("all")
            self.heading.configure(text="Некорректная дата")
            self.note("Укажите дату ДД.ММ.ГГГГ", ok=False)
            return
        selected_label = self.table_filter.get()
        selected_table = next((item for item in self.tables if selected_label.startswith(f"Столик №{item.number} ·")), None)
        status = next((key for key, label in STATUS_LABELS.items() if label == self.status_filter.get()), None)
        bookings = [item for item in self.bookings if (selected_table is None or item.table_id == selected_table.id)
                    and (status is None or item.status == status)]
        self.heading.configure(text=f"{format_date(days[0])} — {format_date(days[-1])}" if len(days) > 1 else format_date(days[0]))
        self.canvas.delete("all")
        width = max(700 if len(days) == 7 else 350, self.canvas.winfo_width() - 3)
        column = (width - RULER_WIDTH) / len(days)
        height = 32 + 24 * HOUR_HEIGHT
        self.canvas.configure(scrollregion=(0, 0, width, height))
        for index, day in enumerate(days):
            x = RULER_WIDTH + index * column
            self.canvas.create_rectangle(x, 0, x + column, height, outline=theme.BORDER)
            self.canvas.create_text(x + 8, 16, text=day.strftime("%a %d.%m"), fill=theme.GOLD, anchor="w")
        for hour in range(25):
            y = 32 + hour * HOUR_HEIGHT
            self.canvas.create_line(0, y, width, y, fill=theme.BORDER)
            if hour < 24:
                self.canvas.create_text(7, y + 3, text=f"{hour:02d}:00", fill=theme.MUTED, anchor="nw")
        segments = booking_segments(bookings, days)
        for (day, start, end, booking), lane, lane_count in segment_lanes(segments):
            index = days.index(day)
            x = RULER_WIDTH + index * column
            start_hour = start.hour + start.minute / 60 + start.second / 3600
            end_hour = 24 if end.date() > day else end.hour + end.minute / 60 + end.second / 3600
            y1, y2 = 32 + start_hour * HOUR_HEIGHT, 32 + end_hour * HOUR_HEIGHT
            lane_width = (column - 6) / lane_count
            left = x + 3 + lane * lane_width
            tag = f"booking_{booking.id}"
            self.canvas.create_rectangle(left, y1 + 1, left + lane_width - 2, max(y1 + 18, y2 - 1),
                                         fill=COLORS[booking.status], outline=theme.BG, tags=(tag,))
            number = next((table.number for table in self.tables if table.id == booking.table_id), "?")
            self.canvas.create_text(left + 3, y1 + 3, text=f"№{number} · {STATUS_LABELS[booking.status]}",
                                    anchor="nw", fill=theme.BG, width=max(10, lane_width - 8), tags=(tag,))
            self.canvas.tag_bind(tag, "<Button-1>", lambda _event, item=booking: self._open(item))
        self.canvas.bind("<Button-1>", lambda event, dates=days, size=column, table=selected_table:
                         self._empty_click(event, dates, size, table))

    def _open(self, booking):
        LOGGER.info("CalendarScreen._open")
        self.app.show("bookings", focus_booking_id=booking.id)
        return "break"

    def _empty_click(self, event, days, column, table):
        LOGGER.info("CalendarScreen._empty_click")
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        index = int((x - RULER_WIDTH) // column)
        if not (0 <= index < len(days) and 32 <= y < 32 + 24 * HOUR_HEIGHT):
            return
        if table is None:
            messagebox.showinfo("Выберите столик", "Для новой брони выберите столик в фильтре.", parent=self)
            return
        hour = min(23, int((y - 32) // HOUR_HEIGHT))
        minute = 30 if (y - 32) % HOUR_HEIGHT >= HOUR_HEIGHT / 2 else 0
        try:
            start = parse_local(format_date(days[index]), f"{hour:02d}:{minute:02d}")
            end = start + timedelta(hours=1)
        except (ValueError, OverflowError) as error:
            messagebox.showerror("Проверьте время", str(error), parent=self)
            return
        self.app.show("bookings", prefill={"table_id": table.id, "start_at": start, "end_at": end})

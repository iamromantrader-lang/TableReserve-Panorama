"""Сводная аналитика реальных броней на локальный календарный период."""

import calendar
import logging
from datetime import date, datetime, time, timedelta, timezone
import tkinter as tk
from tkinter import ttk

from models.booking import STATUS_LABELS
from ui import components, theme
from ui.datetime_inputs import DateInput
from ui.formatting import LOCAL_ZONE, format_date, parse_date
from ui.screens.base import Screen


LOGGER = logging.getLogger(__name__)
OCCUPIED_STATUSES = {"PENDING", "CONFIRMED", "SEATED", "COMPLETED"}


def _hour_minutes(start, end, buckets):
    """Разложить UTC интервал по локальным часам, включая повторённый час DST."""
    cursor = start
    while cursor < end:
        next_hour = cursor.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        portion_end = min(end, next_hour)
        buckets[cursor.astimezone(LOCAL_ZONE).hour] += (portion_end - cursor).total_seconds() / 60
        cursor = portion_end


def period_bounds(selected: date, mode: str):
    """Вернуть полуоткрытый период по московским календарным датам в UTC."""
    if mode == "День":
        first, last = selected, selected + timedelta(days=1)
    elif mode == "Неделя":
        first = selected - timedelta(days=selected.weekday())
        last = first + timedelta(days=7)
    elif mode == "Месяц":
        first = selected.replace(day=1)
        last = first + timedelta(days=calendar.monthrange(first.year, first.month)[1])
    else:
        raise ValueError("Неизвестный период")
    start = datetime.combine(first, time.min, LOCAL_ZONE).astimezone(timezone.utc)
    end = datetime.combine(last, time.min, LOCAL_ZONE).astimezone(timezone.utc)
    return first, last, start, end


def analytics(tables, bookings, selected: date, mode: str):
    """Считать начала броней и объединённые занятые минуты по каждому столу."""
    first, last, start, end = period_bounds(selected, mode)
    days = (last - first).days
    counts = {status: 0 for status in STATUS_LABELS}
    by_day = {first + timedelta(days=offset): 0 for offset in range(days)}
    by_table = {table.id: 0.0 for table in tables}
    hourly = [0.0] * 24
    hour_capacity = [0.0] * 24
    _hour_minutes(start, end, hour_capacity)
    intervals = {table.id: [] for table in tables}
    for booking in bookings:
        if start <= booking.start_at < end:
            counts[booking.status] += 1
            by_day[booking.start_at.astimezone(LOCAL_ZONE).date()] += 1
        if booking.status in OCCUPIED_STATUSES and booking.table_id in intervals:
            clipped_start = max(start, booking.start_at)
            clipped_end = min(end, booking.end_at)
            if clipped_start < clipped_end:
                intervals[booking.table_id].append((clipped_start, clipped_end))
    for table_id, spans in intervals.items():
        merged = []
        for span_start, span_end in sorted(spans):
            if merged and span_start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], span_end))
            else:
                merged.append((span_start, span_end))
        for span_start, span_end in merged:
            by_table[table_id] += (span_end - span_start).total_seconds() / 60
            _hour_minutes(span_start, span_end, hourly)
    denominator = len(tables) * (end - start).total_seconds() / 60
    occupancy = 100 * sum(by_table.values()) / denominator if denominator else None
    return {"first": first, "last": last, "counts": counts, "total": sum(counts.values()),
            "by_day": by_day, "by_table": by_table, "hourly": hourly,
            "hour_capacity": hour_capacity,
            "occupancy": occupancy, "table_count": len(tables), "days": days}


class AnalyticsScreen(Screen):
    """Карточки и четыре графика на Canvas в теме Panorama."""

    def __init__(self, parent, app):
        LOGGER.info("AnalyticsScreen.__init__")
        super().__init__(parent, app)
        self.tables = []
        self.metrics = None
        self.generation = 0
        components.header(self, "Аналитика", "Сводка бронирований по периоду").pack(fill="x")
        controls = ttk.Frame(self)
        controls.pack(fill="x", pady=(12, 8))
        self.mode = ttk.Combobox(controls, values=("День", "Неделя", "Месяц"), state="readonly", width=10)
        self.mode.set("Неделя")
        self.mode.pack(side="left", padx=(0, 8))
        self.mode.bind("<<ComboboxSelected>>", lambda _event: self.refresh())
        self.day = DateInput(controls, format_date(datetime.now(LOCAL_ZONE).date()), on_change=self._changed, width=12)
        self.day.pack(side="left", padx=(0, 8))
        ttk.Button(controls, text="Обновить", command=self.refresh).pack(side="left")
        self.period_label = ttk.Label(self, style="Section.TLabel")
        self.period_label.pack(anchor="w", pady=(0, 6))
        cards = ttk.Frame(self)
        cards.pack(fill="x")
        self.values = {}
        for index, (key, title) in enumerate((("total", "Всего"), ("CONFIRMED", "Подтверждены"),
                                                ("COMPLETED", "Завершены"), ("CANCELLED", "Отменены"),
                                                ("NO_SHOW", "Неявки"), ("occupancy", "Занятость"))):
            cards.columnconfigure(index % 3, weight=1, uniform="metric")
            card = ttk.Frame(cards, style="Card.TFrame", padding=7)
            card.grid(row=index // 3, column=index % 3, sticky="nsew", padx=3, pady=3)
            ttk.Label(card, text=title, style="PanelMuted.TLabel").pack(anchor="w")
            value = ttk.Label(card, text="—", style="CardValue.TLabel", font=(theme.FONT, 16, "bold"))
            value.pack(anchor="w")
            self.values[key] = value
        explanation = ("Занятость = минуты занятых бронями столов / (число столов × фактические минуты периода). "
                       "Отмены и неявки исключены. Счётчики и график по дням учитывают начало брони в периоде. "
                       "Подтверждение не означает посещение.")
        ttk.Label(self, text=explanation, style="Muted.TLabel", wraplength=680, justify="left").pack(fill="x", pady=(8, 6))
        chart_frame = ttk.Frame(self)
        chart_frame.pack(fill="both", expand=True)
        self.chart = tk.Canvas(chart_frame, bg=theme.PANEL, highlightthickness=0, height=100)
        self.chart.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(chart_frame, orient="vertical", command=self.chart.yview)
        scrollbar.pack(side="right", fill="y")
        self.chart.configure(yscrollcommand=scrollbar.set)
        self.chart.bind("<Configure>", lambda _event: self._draw())
        self.chart.bind("<MouseWheel>", lambda event: self.chart.yview_scroll(-int(event.delta / 120), "units"))
        self.status = components.status_label(self)
        self.refresh()

    def _changed(self):
        LOGGER.info("AnalyticsScreen._changed")
        self.generation += 1
        self.metrics = None
        self._draw()
        self.note("Нажмите «Обновить» для выбранной даты.", loading=True)

    def refresh(self):
        LOGGER.info("AnalyticsScreen.refresh")
        try:
            selected = parse_date(self.day.get())
            period_bounds(selected, self.mode.get())
        except (ValueError, OverflowError) as error:
            self.metrics = None
            self._draw()
            self.note(str(error), ok=False)
            return
        self.generation += 1
        generation = self.generation
        self.metrics = None
        self._draw()
        self.note("Загрузка…", loading=True)
        backend = self.backend

        def loaded(data):
            if generation != self.generation:
                return
            self.tables, bookings = data
            self.metrics = analytics(self.tables, bookings, selected, self.mode.get())
            metrics = self.metrics
            self.period_label.configure(text=f"{format_date(metrics['first'])} — {format_date(metrics['last'] - timedelta(days=1))}")
            for key, label in self.values.items():
                value = metrics["occupancy"] if key == "occupancy" else metrics["total"] if key == "total" else metrics["counts"][key]
                label.configure(text="—" if value is None else f"{value:.1f}%" if key == "occupancy" else str(value))
            self._draw()
            self.note("Данных нет" if not self.tables or (metrics["total"] == 0 and not sum(metrics["by_table"].values())) else "Данные обновлены")

        self.run(lambda: (backend.list_tables(), backend.list_bookings()), loaded)

    def _draw(self):
        LOGGER.info("AnalyticsScreen._draw")
        if not self.chart.winfo_exists():
            return
        self.chart.delete("all")
        if self.metrics is None or not self.metrics["table_count"] or (
            self.metrics["total"] == 0 and not sum(self.metrics["by_table"].values())
        ):
            self.chart.create_text(18, 24, text="Нет данных для отображения", fill=theme.MUTED, anchor="nw")
            self.chart.configure(scrollregion=(0, 0, self.chart.winfo_width(), self.chart.winfo_height()))
            return
        metrics = self.metrics
        width = max(350, self.chart.winfo_width() - 24)
        y = 18
        day_rows = [(format_date(day), count) for day, count in metrics["by_day"].items()]
        y = self._bars("Брони по дням (по дате начала)", day_rows, theme.GOLD, y, width)
        hourly = [(f"{hour:02d}:00", round(minutes / (metrics["table_count"] * metrics["hour_capacity"][hour]) * 100, 1)
                   if metrics["table_count"] and metrics["hour_capacity"][hour] else 0)
                  for hour, minutes in enumerate(metrics["hourly"])]
        y = self._bars("Загрузка по часам, %", hourly, theme.GREEN, y + 12, width)
        numbers = {table.id: table.number for table in self.tables}
        top = sorted(metrics["by_table"].items(), key=lambda item: (-item[1], numbers[item[0]]))[:5]
        y = self._bars("Топ столиков по занятым минутам", [(f"№{numbers[table_id]}", round(minutes)) for table_id, minutes in top],
                       theme.GOLD, y + 12, width)
        self._bars("Распределение статусов (начала в периоде)",
                   [(STATUS_LABELS[key], value) for key, value in metrics["counts"].items()],
                   {STATUS_LABELS[key]: theme.STATUS_COLORS[key] for key in STATUS_LABELS}, y + 12, width)

    def _bars(self, title, rows, color, y, width):
        self.chart.create_text(16, y, text=title, fill=theme.TEXT, anchor="nw", font=(theme.FONT, 12, "bold"))
        y += 30
        maximum = max((value for _, value in rows), default=0) or 1
        for label, value in rows:
            self.chart.create_text(16, y + 8, text=label, fill=theme.MUTED, anchor="w")
            left = 185
            right = left + max(0, width - left - 65) * value / maximum
            if value:
                self.chart.create_rectangle(left, y + 2, right, y + 14,
                                            fill=color[label] if isinstance(color, dict) else color, outline="")
            self.chart.create_text(width - 12, y + 8, text=str(value), fill=theme.TEXT, anchor="e")
            y += 23
        y += 16
        self.chart.configure(scrollregion=(0, 0, width, y + 12))
        return y

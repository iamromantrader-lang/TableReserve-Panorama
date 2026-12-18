"""Панорамная схема зала поверх утверждённого плана."""

from datetime import datetime, timedelta
from pathlib import Path
import logging
import tkinter as tk
from tkinter import messagebox, ttk

from models.booking import BLOCKING_STATUSES, STATUS_LABELS, utc_interval
from ui import components, theme
from ui.datetime_inputs import DateInput, DurationPicker, TimeInput
from ui.formatting import DATE_HINT, LOCAL_ZONE, display_stamp, friendly_error, local_date, parse_local, places
from ui.screens.base import Screen


LOGGER = logging.getLogger(__name__)
PLAN = Path(__file__).resolve().parents[1] / "hall_plan.png"
# Координаты центров четырнадцати столов на неизменном изображении 1065 x 1477.
SLOTS = ((1, 182, 792), (2, 182, 1008), (3, 184, 1220),
         (4, 713, 684), (5, 510, 786), (6, 515, 985),
         (7, 741, 884), (8, 741, 1085), (9, 643, 427),
         (10, 792, 428), (11, 938, 547), (12, 938, 755),
         (13, 938, 968), (14, 938, 1187))
COLORS = {"free": theme.GREEN, "booked": theme.WARN,
          "seated": theme.RED, "unmapped": theme.MUTED}


def hall_state(tables, bookings, start, end):
    """Связать физические номера с ID и определить занятость интервала [start, end)."""
    LOGGER.info("hall_state")
    by_number = {table.number: table for table in tables}
    states = {}
    for number, _, _ in SLOTS:
        table = by_number.get(number)
        conflicts = [] if table is None else [booking for booking in bookings
            if booking.table_id == table.id and booking.status in BLOCKING_STATUSES
            and booking.start_at < end and booking.end_at > start]
        state = ("unmapped" if table is None else "seated" if any(
            booking.status == "SEATED" for booking in conflicts) else
            "booked" if conflicts else "free")
        states[number] = (table, state, conflicts)
    return states


class HallScreen(Screen):
    """Показывает статус реальных столов и открывает существующий поток брони."""

    def destroy(self):
        """Освободить Tk изображения до завершения главного цикла."""
        LOGGER.info("HallScreen.destroy")
        self.photo = None
        self.source = None
        super().destroy()

    def __init__(self, parent, app):
        LOGGER.info("HallScreen.__init__")
        super().__init__(parent, app)
        self.selected = None
        self.states = {}
        self.interval = None
        self.generation = 0
        self.zoom = 2
        self.source = tk.PhotoImage(file=str(PLAN))
        self.photo = None
        components.header(self, "Схема зала", "Статусы столиков на выбранный интервал").pack(fill="x")
        controls = ttk.Frame(self)
        controls.pack(fill="x", pady=(14, 10))
        rows = [ttk.Frame(controls), ttk.Frame(controls), ttk.Frame(controls)]
        for row in rows:
            row.pack(fill="x", pady=(0, 4))
        now = datetime.now(LOCAL_ZONE).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        end = now + timedelta(hours=2)
        self.fields = {}
        for index, (key, title, value, cls) in enumerate((
            ("start_date", f"Дата · {DATE_HINT}", local_date(now), DateInput),
            ("start_time", "Начало", now.strftime("%H:%M"), TimeInput),
            ("end_date", "Дата конца", local_date(end), DateInput),
            ("end_time", "Конец", end.strftime("%H:%M"), TimeInput),
        )):
            cell = ttk.Frame(rows[index // 2])
            cell.pack(side="left", padx=(0, 9))
            ttk.Label(cell, text=title).pack(anchor="w")
            field = cls(cell, value, on_change=self._invalidate, width=13)
            field.pack()
            self.fields[key] = field
        ttk.Button(rows[2], text="Показать", style="Accent.TButton", command=self.refresh).pack(side="left", padx=8)
        ttk.Button(rows[2], text="−", command=lambda: self._zoom(1)).pack(side="right")
        ttk.Button(rows[2], text="+", command=lambda: self._zoom(-1)).pack(side="right", padx=4)
        DurationPicker(self, self.fields, on_change=self._invalidate).pack(anchor="w")
        self.counters = ttk.Label(self, style="Section.TLabel")
        self.counters.pack(anchor="w", pady=(8, 6))
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        plan = ttk.Frame(body)
        plan.pack(side="left", fill="both", expand=True)
        plan.columnconfigure(0, weight=1)
        plan.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(plan, bg=theme.BG, highlightthickness=0, height=80)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        bar = ttk.Scrollbar(plan, orient="vertical", command=self.canvas.yview)
        bar.grid(row=0, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(plan, orient="horizontal", command=self.canvas.xview)
        horizontal.grid(row=1, column=0, sticky="ew")
        self.canvas.configure(yscrollcommand=bar.set, xscrollcommand=horizontal.set)
        self.canvas.bind("<Configure>", self._fit)
        self.canvas.bind("<MouseWheel>", lambda event: self.canvas.yview_scroll(-int(event.delta / 120), "units"))
        details = ttk.Frame(body, style="Card.TFrame", padding=16, width=250)
        details.pack(side="right", fill="y", padx=(12, 0))
        details.pack_propagate(False)
        self.title = ttk.Label(details, text="Выберите столик", style="Panel.TLabel", font=(theme.FONT, 16, "bold"))
        self.title.pack(anchor="w", pady=(0, 12))
        detail_frame = ttk.Frame(details, style="Panel.TFrame")
        detail_frame.pack(fill="both", expand=True)
        self.detail = tk.Text(detail_frame, wrap="word", bg=theme.PANEL, fg=theme.MUTED,
                              relief="flat", highlightthickness=0, width=20, height=4,
                              font=(theme.FONT, 10), state="disabled")
        self.detail.pack(side="left", fill="both", expand=True)
        detail_scroll = ttk.Scrollbar(detail_frame, command=self.detail.yview)
        detail_scroll.pack(side="right", fill="y")
        self.detail.configure(yscrollcommand=detail_scroll.set)
        self.create_button = ttk.Button(rows[2], text="Создать бронь", style="Accent.TButton", command=self._create)
        self.view_button = ttk.Button(rows[2], text="Брони стола", command=self._view)
        self.create_button.pack(side="left", padx=4)
        self.view_button.pack(side="left", padx=4)
        self.status = components.status_label(self)
        self._draw()
        self._invalidate()
        self.refresh()

    def _invalidate(self):
        LOGGER.info("HallScreen._invalidate")
        self.generation += 1
        self.interval = None
        self.states = {}
        self._draw()
        self._details()
        self.counters.configure(text="Нажмите «Показать» для проверки интервала")

    def refresh(self):
        LOGGER.info("HallScreen.refresh")
        try:
            start, end = utc_interval(parse_local(self.fields["start_date"].get(), self.fields["start_time"].get()),
                                      parse_local(self.fields["end_date"].get(), self.fields["end_time"].get()))
        except (ValueError, OverflowError) as error:
            self._invalidate()
            messagebox.showerror("Проверьте время", str(error), parent=self)
            return
        self.generation += 1
        generation = self.generation
        self.interval = None
        self.note("Загрузка…", loading=True)
        backend = self.backend

        def loaded(data):
            if generation != self.generation:
                return
            self.interval = (start, end)
            self.states = hall_state(*data, start, end)
            self._draw()
            self._details()
            counts = {key: sum(state == key for _, state, _ in self.states.values()) for key in COLORS}
            self.counters.configure(text=f"Свободно {counts['free']}   Забронировано {counts['booked']}   Занято {counts['seated']}   Нет в БД {counts['unmapped']}")
            self.note("Данные обновлены")

        def failed(error):
            if generation == self.generation:
                self._invalidate()
                self.note(friendly_error(error), ok=False)

        self.run(lambda: (backend.list_tables(), backend.list_bookings()), loaded, failed)

    def _zoom(self, step):
        LOGGER.info("HallScreen._zoom")
        self.zoom = max(1, min(3, self.zoom + step))
        self._draw()

    def _fit(self, event):
        LOGGER.info("HallScreen._fit")
        scale = next((value for value in (1, 2, 3) if self.source.width() / value <= event.width), 3)
        if scale != self.zoom:
            self.zoom = scale
            self._draw()

    def _draw(self):
        LOGGER.info("HallScreen._draw")
        self.canvas.delete("all")
        self.photo = self.source.subsample(self.zoom)
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        self.canvas.configure(scrollregion=(0, 0, self.photo.width(), self.photo.height()))
        for number, x, y in SLOTS:
            table, state, _ = self.states.get(number, (None, "unmapped", []))
            cx, cy = x / self.zoom, y / self.zoom
            radius = max(13, 24 / self.zoom)
            tag = f"table_{number}"
            self.canvas.create_oval(cx-radius, cy-radius, cx+radius, cy+radius,
                                    fill=theme.PANEL, outline=theme.GOLD if self.selected == number else COLORS[state],
                                    width=3, tags=(tag,))
            self.canvas.create_text(cx, cy, text=str(number), fill=theme.TEXT,
                                    font=(theme.FONT, 11, "bold"), tags=(tag,))
            self.canvas.tag_bind(tag, "<Button-1>", lambda _event, value=number: self._select(value))

    def _select(self, number):
        LOGGER.info("HallScreen._select")
        self.selected = number
        self._draw()
        self._details()

    def _details(self):
        LOGGER.info("HallScreen._details")
        number = self.selected
        if number is None:
            self.title.configure(text="Выберите столик")
            self._detail_text("Нажмите на номер столика на плане.")
            self.create_button.state(["disabled"])
            self.view_button.state(["disabled"])
            return
        table, state, conflicts = self.states.get(number, (None, "unmapped", []))
        self.title.configure(text=f"Стол № {number}")
        labels = {"free": "Свободен", "booked": "Забронирован", "seated": "Гости за столом", "unmapped": "Нет в базе"}
        lines = [labels[state]]
        if table:
            lines += [places(table.capacity), f"ID: {table.id}"]
        else:
            lines.append("Создайте стол с этим номером в разделе «Столики».")
        if self.interval:
            lines.append(f"Интервал: {display_stamp(self.interval[0])} — {display_stamp(self.interval[1])}")
        for booking in conflicts:
            lines.append(f"Бронь #{booking.id}: {display_stamp(booking.start_at)} — {display_stamp(booking.end_at)} · {STATUS_LABELS[booking.status]}")
        self._detail_text("\n\n".join(lines))
        self.create_button.state(["!disabled"] if state == "free" and self.interval else ["disabled"])
        self.view_button.state(["!disabled"] if conflicts else ["disabled"])

    def _create(self):
        LOGGER.info("HallScreen._create")
        table, state, _ = self.states.get(self.selected, (None, "unmapped", []))
        if table and state == "free" and self.interval:
            self.app.show("bookings", prefill={"table_id": table.id, "start_at": self.interval[0], "end_at": self.interval[1]})

    def _detail_text(self, value):
        LOGGER.info("HallScreen._detail_text")
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", value)
        self.detail.configure(state="disabled")

    def _view(self):
        LOGGER.info("HallScreen._view")
        table, _, conflicts = self.states.get(self.selected, (None, "unmapped", []))
        if table and conflicts:
            self.app.show("bookings", focus_table_id=table.id)

"""Экран проверки доступности стола на локальный интервал."""

import logging
from datetime import datetime, timedelta
from tkinter import messagebox, ttk

from models.booking import utc_interval
from ui import components, theme
from ui.datetime_inputs import DateInput, DurationPicker, TimeInput, booking_interval, next_day_hint
from ui.formatting import DATE_HINT, LOCAL_ZONE, friendly_error, local_date, parse_local, places
from ui.screens.base import Screen


LOGGER = logging.getLogger(__name__)


class AvailabilityScreen(Screen):
    """Проверяет занятость и открывает форму брони с готовым интервалом."""

    def __init__(self, parent, app) -> None:
        """Создать выбор стола и поля времени по Москве."""
        LOGGER.info("AvailabilityScreen.__init__")
        super().__init__(parent, app)
        self.table_labels: dict[str, int] = {}
        self.checked: dict | None = None
        self.generation = 0
        components.header(self, "Доступность", "Проверьте столик перед бронированием").pack(fill="x")
        panel = ttk.Frame(self, style="Card.TFrame", padding=24)
        panel.pack(fill="x", pady=(22, 0))
        ttk.Label(panel, text="Столик", style="PanelMuted.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.table = ttk.Combobox(panel, width=34, state="readonly")
        self.table.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        now = datetime.now(LOCAL_ZONE).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        later = now + timedelta(hours=1)
        self.fields: dict[str, ttk.Widget] = {}
        for row, key, title, value in (
            (2, "date", f"Дата · {DATE_HINT}", local_date(now)),
            (2, "start_time", "Начало · ЧЧ:ММ", now.strftime("%H:%M")),
            (4, "end_time", "Окончание · ЧЧ:ММ", later.strftime("%H:%M")),
        ):
            column = 0 if key == "date" else 1
            ttk.Label(panel, text=title, style="PanelMuted.TLabel").grid(row=row, column=column, sticky="w", padx=(0, 12), pady=(0, 6))
            entry = (DateInput(panel, value, on_change=self._reset)
                     if key == "date" else TimeInput(panel, value, on_change=self._reset))
            entry.grid(row=row + 1, column=column, sticky="ew", padx=(0, 12), pady=(0, 8))
            self.fields[key] = entry
        ttk.Label(panel, text="Быстрая длительность", style="PanelMuted.TLabel").grid(row=6, column=0, columnspan=2, sticky="w")
        DurationPicker(panel, self.fields, on_change=self._reset).grid(row=7, column=0, sticky="w", pady=(4, 0))
        self.next_day_note = ttk.Label(panel, text="", style="PanelMuted.TLabel")
        self.next_day_note.grid(row=6, column=1, sticky="w")
        next_day_hint(self.fields, self.next_day_note)
        panel.columnconfigure(0, weight=1)
        panel.columnconfigure(1, weight=1)
        self.table.bind("<<ComboboxSelected>>", self._reset)
        actions = ttk.Frame(panel, style="Panel.TFrame")
        actions.grid(row=7, column=1, sticky="se", pady=(4, 0))
        ttk.Button(actions, text="Проверить", style="Accent.TButton", command=self._check).pack(side="left", padx=(0, 8))
        self.create_button = ttk.Button(actions, text="Создать бронь", command=self._create)
        self.create_button.pack(side="left")
        self.create_button.state(["disabled"])
        self.result = ttk.Label(self, text="Выберите столик и проверьте интервал.", style="Muted.TLabel",
                                font=(theme.FONT, 15, "bold"))
        self.result.pack(anchor="w", pady=(24, 0))
        self.status = components.status_label(self)
        self.refresh()

    def refresh(self) -> None:
        """Загрузить столы из Backend в фоне."""
        LOGGER.info("AvailabilityScreen.refresh")
        self.run(self.backend.list_tables, self._loaded)

    def _loaded(self, tables: list) -> None:
        """Показать варианты выбора столов."""
        LOGGER.info("AvailabilityScreen._loaded")
        self.table_labels = {f"Столик №{item.number} · {places(item.capacity)}": item.id for item in tables}
        self.table.configure(values=tuple(self.table_labels))
        if self.table_labels:
            self.table.current(0)
        self._reset()

    def _reset(self, _event=None) -> None:
        """Сбросить устаревший результат после изменения полей."""
        LOGGER.info("AvailabilityScreen._reset")
        self.generation += 1
        next_day_hint(self.fields, self.next_day_note)
        self.checked = None
        self.create_button.state(["disabled"])
        self.result.configure(text="Нажмите «Проверить» для выбранного интервала.", foreground=theme.MUTED)

    def _check(self) -> None:
        """Проверить интервал через Backend вне Tk потока."""
        LOGGER.info("AvailabilityScreen._check")
        table_id = self.table_labels.get(self.table.get())
        if table_id is None:
            messagebox.showerror("Проверьте выбор", "Выберите столик.", parent=self)
            return
        try:
            start_at, end_at = utc_interval(*booking_interval(*(self.fields[key].get() for key in ("date", "start_time", "end_time"))))
        except ValueError as error:
            self._reset()
            messagebox.showerror("Проверьте время", str(error), parent=self)
            return
        self._reset()
        generation = self.generation
        self.result.configure(text="Проверка…", foreground=theme.MUTED)

        def loaded(free: bool) -> None:
            """Показать занятость и включить переход к брони."""
            LOGGER.info("AvailabilityScreen._check.loaded")
            if generation != self.generation:
                return
            if free:
                self.checked = {"table_id": table_id, "start_at": start_at, "end_at": end_at}
                self.result.configure(text="● Столик свободен", foreground=theme.GREEN)
                self.create_button.state(["!disabled"])
            else:
                self.result.configure(text="● Столик занят", foreground=theme.RED)

        def failed(error: Exception) -> None:
            """Показать ошибку только для последней проверки."""
            LOGGER.info("AvailabilityScreen._check.failed")
            if generation != self.generation:
                return
            self.checked = None
            self.create_button.state(["disabled"])
            self.result.configure(text="● Не удалось проверить", foreground=theme.RED)
            self.note(friendly_error(error), ok=False)

        backend = self.backend
        self.run(lambda: backend.check_table_availability(table_id, start_at, end_at), loaded, failed)

    def _create(self) -> None:
        """Открыть форму создания с ранее проверенными полями."""
        LOGGER.info("AvailabilityScreen._create")
        if self.checked is not None:
            self.app.show("bookings", prefill=self.checked)

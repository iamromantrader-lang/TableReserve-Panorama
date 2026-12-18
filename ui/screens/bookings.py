"""Экран бронирований с фильтрами и полным CRUD."""

import logging
from datetime import datetime, timedelta
from tkinter import messagebox, ttk

from models.booking import Booking, STATUS_LABELS, STATUS_TRANSITIONS, utc_interval
from ui import components, theme
from ui.dialogs import FormDialog
from ui.datetime_inputs import DateInput
from ui.formatting import DATE_HINT, LOCAL_ZONE, display_date, display_stamp, format_date, local_date, local_time, parse_date, parse_local, places
from ui.screens.base import Screen


LOGGER = logging.getLogger(__name__)


class BookingsScreen(Screen):
    """Показывает брони с именами гостей и номерами столов."""

    def __init__(self, parent, app, *, open_create: bool = False, prefill: dict | None = None,
                 focus_table_id: int | None = None, focus_booking_id: int | None = None) -> None:
        """Построить фильтры и загрузить связанные списки."""
        LOGGER.info("BookingsScreen.__init__")
        super().__init__(parent, app)
        self.users = []
        self.tables = []
        self.bookings: list[Booking] = []
        self.user_labels: dict[str, int] = {}
        self.table_labels: dict[str, int] = {}
        self.open_on_load = open_create or prefill is not None
        self.prefill = prefill
        self.focus_table_id = focus_table_id
        self.focus_booking_id = focus_booking_id
        components.header(self, "Бронирования", "Управление бронированиями столиков").pack(fill="x")
        controls = components.toolbar(self)
        ttk.Button(controls, text="Обновить", command=self.refresh).pack(side="left", padx=(0, 8))
        ttk.Label(controls, text="Дата:").pack(side="left", padx=(8, 4))
        self.date_filter = DateInput(controls, on_change=self._render, width=13)
        self.date_filter.pack(side="left", padx=(0, 8))
        ttk.Label(controls, text="Столик:").pack(side="left", padx=(4, 4))
        self.table_filter = ttk.Combobox(controls, width=22, state="readonly")
        self.table_filter.pack(side="left")
        self.table_filter.bind("<<ComboboxSelected>>", lambda _event: self._render())
        status_controls = ttk.Frame(self)
        status_controls.pack(fill="x", pady=(0, 8))
        ttk.Label(status_controls, text="Статус:").pack(side="left", padx=(0, 4))
        self.status_filter = ttk.Combobox(status_controls, width=23, state="readonly", values=("Все статусы", *STATUS_LABELS.values()))
        self.status_filter.set("Все статусы")
        self.status_filter.pack(side="left")
        self.status_filter.bind("<<ComboboxSelected>>", lambda _event: self._render())
        actions = ttk.Frame(self)
        actions.pack(fill="x", pady=(0, 12))
        ttk.Button(actions, text="Новая бронь", style="Accent.TButton", command=self._create).pack(side="right")
        self.delete_button = ttk.Button(actions, text="Удалить", style="Danger.TButton", command=self._delete)
        self.delete_button.pack(side="right", padx=8)
        self.edit_button = ttk.Button(actions, text="Изменить", command=self._edit)
        self.edit_button.pack(side="right")
        self.change_status_button = ttk.Button(actions, text="Изменить статус", command=self._change_status)
        self.change_status_button.pack(side="right", padx=8)
        self.change_status_button.state(["disabled"])
        self.edit_button.state(["disabled"])
        self.delete_button.state(["disabled"])
        self.view = components.table_view(self, ("user", "table", "start", "end", "booking_status"),
                                          ("Пользователь", "Столик", "Начало", "Окончание", "Статус"))
        for key, color in theme.STATUS_COLORS.items():
            self.view.tag_configure(key, foreground=color)
        self.view.bind("<Double-1>", lambda _event: self._edit())
        self.view.bind("<Return>", lambda _event: self._edit())
        self.view.bind("<<TreeviewSelect>>", self._selection_changed, add="+")
        self.status = components.status_label(self)
        components.expand_table(self.view)
        self.refresh()

    def refresh(self, *, message: str | None = None, ok: bool = True) -> None:
        """Загрузить пользователей, столы и брони из Backend."""
        LOGGER.info("BookingsScreen.refresh")
        backend = self.backend

        def work():
            """Получить связанные списки в фоновом потоке."""
            LOGGER.info("BookingsScreen.refresh.work")
            return backend.list_users(), backend.list_tables(), backend.list_bookings()

        self.note("Загрузка…", loading=True)
        self.run(work, lambda data: (self._loaded(data), self.note(message, ok=ok) if message is not None and self._filter_valid() else None))

    def _filter_valid(self) -> bool:
        """Сохранить сообщение об ошибке фильтра при обновлении данных."""
        day = self.date_filter.get().strip()
        try:
            if day:
                parse_date(day)
            return True
        except ValueError:
            return False

    def _loaded(self, data: tuple) -> None:
        """Показать данные и открыть запрошенную форму после загрузки."""
        LOGGER.info("BookingsScreen._loaded")
        self.users, self.tables, self.bookings = data
        self.user_labels = {f"#{user.id} · {user.name} · {user.email}": user.id for user in self.users}
        self.table_labels = {f"Столик №{table.number} · {places(table.capacity)}": table.id for table in self.tables}
        old_filter = self.table_filter.get()
        labels = ("Все столики", *self.table_labels.keys())
        self.table_filter.configure(values=labels)
        focus_label = next((label for label, tid in self.table_labels.items() if tid == self.focus_table_id), None)
        self.table_filter.set(focus_label or (old_filter if old_filter in labels else "Все столики"))
        self.focus_table_id = None
        self.note("Данные обновлены")
        self._render()
        if self.focus_booking_id is not None and self.view.exists(str(self.focus_booking_id)):
            self.view.selection_set(str(self.focus_booking_id))
            self.view.see(str(self.focus_booking_id))
            self.focus_booking_id = None
        if self.open_on_load:
            self.open_on_load = False
            self._create(self.prefill)
            self.prefill = None

    def _render(self) -> None:
        """Применить фильтры даты и стола без запроса к БД."""
        LOGGER.info("BookingsScreen._render")
        if not hasattr(self, "view"):
            return
        self.view.delete(*self.view.get_children())
        self._selection_changed()
        day = self.date_filter.get().strip()
        if day:
            try:
                day = format_date(parse_date(day))
            except ValueError:
                self.note(f"Дата фильтра: {DATE_HINT}", ok=False)
                return
        table_id = self.table_labels.get(self.table_filter.get())
        names = {user.id: user.name for user in self.users}
        numbers = {table.id: table.number for table in self.tables}
        for booking in self.bookings:
            if day and display_date(booking.start_at) != day:
                continue
            if table_id is not None and booking.table_id != table_id:
                continue
            if self.status_filter.get() not in ("Все статусы", STATUS_LABELS[booking.status]):
                continue
            self.view.insert("", "end", iid=str(booking.id), tags=(booking.status,), values=(
                names.get(booking.user_id, "Удалён"),
                f"№ {numbers.get(booking.table_id, '?')}",
                display_stamp(booking.start_at), display_stamp(booking.end_at), STATUS_LABELS[booking.status],
            ))
        components.stripe_rows(self.view)
        self.note("Фильтр применён" if day else "Данные обновлены")

    def _selection_changed(self, _event=None) -> None:
        """Включить действия только для выбранной существующей строки."""
        enabled = self._selected() is not None
        state = ["!disabled"] if enabled else ["disabled"]
        self.edit_button.state(state if self._selected() and STATUS_TRANSITIONS[self._selected().status] else ["disabled"])
        self.delete_button.state(state)
        self.change_status_button.state(["!disabled"] if self._selected() and STATUS_TRANSITIONS[self._selected().status] else ["disabled"])

    def _change_status(self) -> None:
        booking = self._selected()
        if booking is None:
            return
        choices = STATUS_TRANSITIONS[booking.status]
        if not choices:
            return
        labels = {STATUS_LABELS[key]: key for key in choices}
        def submit(values, dialog):
            status = labels.get(values["status"])
            if status is None:
                messagebox.showerror("Статус", "Выберите статус.", parent=dialog)
                return
            self.save(lambda: self.backend.change_booking_status(booking.id, status), dialog, "Статус изменён")
        FormDialog(self, "Изменить статус", [("status", "Новый статус", "", tuple(labels))], submit)

    def _selected(self) -> Booking | None:
        """Вернуть выбранную бронь или None."""
        LOGGER.info("BookingsScreen._selected")
        selection = self.view.selection()
        if not selection:
            return None
        return next((booking for booking in self.bookings if booking.id == int(selection[0])), None)

    def _create(self, prefill: dict | None = None) -> None:
        """Открыть форму новой брони с возможным заполнением интервала."""
        LOGGER.info("BookingsScreen._create")
        self._form(None, prefill)

    def _edit(self) -> None:
        """Открыть форму выбранной брони."""
        LOGGER.info("BookingsScreen._edit")
        booking = self._selected()
        if booking is None:
            messagebox.showinfo("Выбор", "Выберите бронь в таблице.", parent=self)
            return
        if not STATUS_TRANSITIONS[booking.status]:
            return
        self._form(booking)

    def _form(self, booking: Booking | None, prefill: dict | None = None) -> None:
        """Сопоставить подписи с ID и передать даты в Backend."""
        LOGGER.info("BookingsScreen._form")
        changed_message = "Данные изменились, обновите список."
        if booking is not None:
            user_label = next((label for label, uid in self.user_labels.items() if uid == booking.user_id), None)
            table_label = next((label for label, tid in self.table_labels.items() if tid == booking.table_id), None)
            if user_label is None or table_label is None:
                messagebox.showwarning("Данные изменились", changed_message, parent=self)
                return
        elif prefill is not None:
            user_label = ""
            table_label = next((label for label, tid in self.table_labels.items()
                                if tid == prefill.get("table_id")), None)
            if table_label is None:
                messagebox.showwarning("Данные изменились", changed_message, parent=self)
                return
        else:
            user_label = ""
            table_label = ""
        if not self.user_labels or not self.table_labels:
            messagebox.showinfo("Нет данных", "Сначала добавьте пользователя и столик.", parent=self)
            return
        start = booking.start_at if booking else (prefill or {}).get("start_at")
        if start is None:
            now = datetime.now(LOCAL_ZONE)
            start = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        end = booking.end_at if booking else (prefill or {}).get("end_at", start + timedelta(hours=1))
        try:
            original_fields = (local_date(start), local_time(start), local_date(end), local_time(end))
        except ValueError:
            messagebox.showwarning("Время вне диапазона", "Эту бронь нельзя изменить: дата выходит за допустимый диапазон.", parent=self)
            return
        def submit(values: dict[str, str], dialog: FormDialog) -> None:
            """Проверить выбор и интервал перед фоновой записью."""
            LOGGER.info("BookingsScreen._form.submit")
            user_id = self.user_labels.get(values["user"])
            table_id = self.table_labels.get(values["table"])
            if user_id is None or table_id is None:
                messagebox.showerror("Проверьте поля", "Выберите пользователя и столик.", parent=dialog)
                return
            try:
                edited_fields = tuple(values[key].strip() for key in
                                      ("start_date", "start_time", "end_date", "end_time"))
                parsed_start = start if booking is not None and edited_fields[:2] == original_fields[:2] else parse_local(*edited_fields[:2])
                parsed_end = end if booking is not None and edited_fields[2:] == original_fields[2:] else parse_local(*edited_fields[2:])
                start_at, end_at = utc_interval(parsed_start, parsed_end)
            except (ValueError, OverflowError) as error:
                messagebox.showerror("Проверьте время", str(error), parent=dialog)
                return
            backend = self.backend
            if booking is None:
                status = {label: key for key, label in STATUS_LABELS.items()}.get(values["status"])
                if status not in ("PENDING", "CONFIRMED"):
                    messagebox.showerror("Статус", "Выберите статус.", parent=dialog)
                    return
                work = lambda: backend.create_booking(user_id, table_id, start_at, end_at, status)
            else:
                work = lambda: backend.update_booking(booking.id, user_id, table_id, start_at, end_at)
            self.save(work, dialog, "Бронь сохранена")

        fields = [
            ("user", "Пользователь", user_label, tuple(self.user_labels)),
            ("table", "Столик", table_label, tuple(self.table_labels)),
            ("start_date", f"Дата начала · {DATE_HINT}", local_date(start), None),
            ("start_time", "Время начала · ЧЧ:ММ", local_time(start), None),
            ("end_date", f"Дата окончания · {DATE_HINT}", local_date(end), None),
            ("end_time", "Время конца · ЧЧ:ММ", local_time(end), None),
        ]
        if booking is None:
            fields.append(("status", "Статус", STATUS_LABELS["CONFIRMED"], (STATUS_LABELS["CONFIRMED"], STATUS_LABELS["PENDING"])))
        FormDialog(self, "Новая бронь" if booking is None else "Изменить бронь", fields, submit)

    def _delete(self) -> None:
        """Удалить бронь после подтверждения."""
        LOGGER.info("BookingsScreen._delete")
        booking = self._selected()
        if booking is None:
            messagebox.showinfo("Выбор", "Выберите бронь в таблице.", parent=self)
            return
        if not messagebox.askyesno("Удаление", "Удалить выбранную бронь?", parent=self):
            return
        backend = self.backend
        self.run(lambda: backend.delete_booking(booking.id), lambda result: self.refresh(message="Бронь удалена" if result else "Бронь уже удалена", ok=bool(result)))

"""Проверки реального Tk интерфейса только с базой table_reserve_test."""

import logging
import gc
import sys
import time
import tkinter as tk
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from tkinter import messagebox, ttk
from uuid import uuid4

import pytest

from app import prepare_database
from backend import Backend
from models.booking import Booking
from postgres_driver import Database, DatabaseConfig
from ui.dialogs import FormDialog
from ui.formatting import LOCAL_ZONE
from ui import components, theme
from ui.shell import Application


UTC = timezone.utc
START = datetime(2098, 7, 1, 12, tzinfo=UTC)


def spin(root, predicate, *, timeout=10):
    """Обрабатывать Tk события до ожидаемого состояния без mainloop."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        root.update()
        if predicate():
            return
        time.sleep(0.02)
    pytest.fail("Интерфейс не достиг ожидаемого состояния за отведённое время")


def dialog_for(screen):
    """Найти форму Toplevel, принадлежащую активному экрану."""
    return next((child for child in screen.winfo_children() if isinstance(child, FormDialog) and child.winfo_exists()), None)


def set_field(dialog, name, value):
    """Заполнить реальное поле формы, включая выпадающий список."""
    field = dialog.inputs[name]
    if isinstance(field, ttk.Combobox):
        field.set(str(value))
    else:
        field.delete(0, "end")
        field.insert(0, str(value))


def select_row(screen, row_id):
    """Выбрать строку Treeview для действия формы."""
    screen.view.selection_set(str(row_id))
    screen.view.focus(str(row_id))


@pytest.fixture
def gui(db, monkeypatch, request):
    """Запустить Application напрямую с защитой тестовой базы."""
    # Закрытые Tk-виджеты предыдущих тестов должны собраться до запуска DB worker.
    gc.collect()
    assert db.config.name == "table_reserve_test"
    assert db.config.port == 5433
    assert db.expected_database == "table_reserve_test"
    messages = []
    for kind in ("showerror", "showwarning", "showinfo"):
        monkeypatch.setattr(messagebox, kind, lambda title, message, _kind=kind, **_kw: messages.append((_kind, title, message)))
    monkeypatch.setattr(messagebox, "askyesno", lambda *_args, **_kw: True)
    root = tk.Tk()
    app = None
    try:
        if hasattr(request, "param"):
            root.tk.call("tk", "scaling", request.param)
            root.maxsize(2048, 1200)
        app = Application(root, db, prepare_database)
        spin(root, lambda: app.ready and app.current_screen is not None and not app.pending)
    except BaseException:
        # Ошибка подготовки фикстуры не должна оставлять Tcl-интерпретатор живым.
        # Ошибка очистки не заменяет исходный traceback.
        with suppress(Exception):
            if app is not None:
                app.close()
            else:
                root.destroy()
        raise
    try:
        yield root, app, messages
    finally:
        # При ошибке самого теста ожидание не должно подменить его traceback.
        try:
            if not app.closed and sys.exc_info()[0] is None:
                spin(root, lambda: not app.pending)
        finally:
            # Даже при таймауте ожидания освободить занятые формы и окно.
            prior_error = sys.exc_info()[0] is not None
            try:
                if not app.closed:
                    with suppress(tk.TclError):
                        stack = [root]
                        while stack:
                            for child in stack.pop().winfo_children():
                                if isinstance(child, FormDialog):
                                    child._busy = False
                                stack.append(child)
                    if prior_error:
                        with suppress(Exception):
                            app.close()
                    else:
                        app.close()
            finally:
                with suppress(tk.TclError):
                    if root.winfo_exists():
                        root.destroy()
                # Дождаться рабочих потоков до сборки Tk-объектов в этом потоке.
                if app is not None:
                    app.executor.shutdown(wait=True, cancel_futures=True)
                # Собрать циклы Tk в потоке, где создан Tcl-интерпретатор.
                del app, root
                gc.collect()


@pytest.fixture
def own_data(db):
    """Удалить только подтверждённые ID созданных данным тестом строк."""
    token = uuid4().hex
    owned = OwnedGuiData(f"gui{token}@example.invalid", 1_200_000_000 + int(token[:6], 16))
    yield owned
    with db.transaction() as cursor:
        for booking_id in owned.booking_ids:
            db.execute(cursor, "DELETE FROM bookings WHERE id = %s", (booking_id,))
        for user_id in owned.user_ids:
            db.execute(cursor, "DELETE FROM app_users WHERE id = %s", (user_id,))
        for table_id in owned.table_ids:
            db.execute(cursor, "DELETE FROM restaurant_tables WHERE id = %s", (table_id,))


@dataclass
class OwnedGuiData:
    """Подтверждённые ID тестовых записей и их уникальные значения."""

    email: str
    number: int
    user_ids: set[int] = field(default_factory=set)
    table_ids: set[int] = field(default_factory=set)
    booking_ids: set[int] = field(default_factory=set)

    def record_user(self, user):
        """Учесть пользователя лишь после подтверждённого создания."""
        assert user.email == self.email
        self.user_ids.add(user.id)

    def record_table(self, table):
        """Учесть стол лишь после подтверждённого создания."""
        assert table.number == self.number
        self.table_ids.add(table.id)

    def record_booking(self, booking):
        """Учесть бронь только на подтверждённых тестовых записях."""
        assert booking.user_id in self.user_ids
        assert booking.table_id in self.table_ids
        self.booking_ids.add(booking.id)


def test_window_navigation_dashboard_and_close(gui, own_data):
    """Открыть все пять экранов, обновить dashboard и закрыть Tk."""
    root, app, messages = gui
    email = own_data.email
    names = {"dashboard": "DashboardScreen", "users": "UsersScreen", "tables": "TablesScreen", "bookings": "BookingsScreen", "availability": "AvailabilityScreen"}
    for key, class_name in names.items():
        app.nav_buttons[key].invoke()
        spin(root, lambda: app.current_screen.__class__.__name__ == class_name and not app.pending)
        assert app.current_screen.winfo_exists()
    app.nav_buttons["dashboard"].invoke()
    screen = app.current_screen
    spin(root, lambda: not app.pending and screen.values["users"].cget("text") != "—")
    before = int(screen.values["users"].cget("text"))
    user = app.backend.create_user("GUI Dashboard", email)
    own_data.record_user(user)
    screen.refresh()
    spin(root, lambda: not app.pending and int(screen.values["users"].cget("text")) == before + 1)
    assert not messages
    app.close()
    assert app.closed
    with pytest.raises(tk.TclError):
        root.winfo_exists()
    assert user.id > 0


def test_user_table_forms_and_reopen(gui, own_data):
    """Создать и изменить User/Table формами, затем открыть новое окно."""
    root, app, messages = gui
    email, number = own_data.email, own_data.number
    app.show("users")
    users = app.current_screen
    spin(root, lambda: not app.pending)
    users._create()
    dialog = dialog_for(users)
    assert dialog is not None
    set_field(dialog, "name", "GUI User")
    set_field(dialog, "email", email)
    dialog._save()
    spin(root, lambda: dialog_for(users) is None and not app.pending and any(item.email == email for item in users.users))
    user = next(item for item in users.users if item.email == email)
    own_data.record_user(user)
    users._create()
    duplicate = dialog_for(users)
    set_field(duplicate, "name", "Duplicate User")
    set_field(duplicate, "email", email)
    duplicate._save()
    spin(root, lambda: not app.pending and any(kind == "showerror" for kind, _, _ in messages))
    assert duplicate.winfo_exists()
    assert any(text == "Пользователь с таким email уже существует." for _, _, text in messages)
    assert all(email not in text for _, _, text in messages)
    if app.database.config.password and any(app.database.config.password in text for _, _, text in messages):
        pytest.fail("Пароль БД попал в сообщение интерфейса")
    duplicate.destroy()
    messages.clear()
    select_row(users, user.id)
    users._edit()
    dialog = dialog_for(users)
    assert dialog.inputs["name"].get() == "GUI User"
    set_field(dialog, "name", "GUI User Edited")
    dialog._save()
    spin(root, lambda: dialog_for(users) is None and not app.pending and any(item.id == user.id and item.name == "GUI User Edited" for item in users.users))

    app.show("tables")
    tables = app.current_screen
    spin(root, lambda: not app.pending)
    tables._create()
    dialog = dialog_for(tables)
    set_field(dialog, "number", number)
    set_field(dialog, "capacity", 4)
    dialog._save()
    spin(root, lambda: dialog_for(tables) is None and not app.pending and any(item.number == number for item in tables.tables))
    table = next(item for item in tables.tables if item.number == number)
    own_data.record_table(table)
    select_row(tables, table.id)
    tables._edit()
    dialog = dialog_for(tables)
    assert dialog.inputs["number"].get() == str(number)
    set_field(dialog, "capacity", 6)
    dialog._save()
    spin(root, lambda: dialog_for(tables) is None and not app.pending and any(item.id == table.id and item.capacity == 6 for item in tables.tables))

    app.close()
    with pytest.raises(tk.TclError):
        root.winfo_exists()
    second_root = tk.Tk()
    second = Application(second_root, app.database, prepare_database)
    try:
        spin(second_root, lambda: second.ready and not second.pending)
        second.show("users")
        spin(second_root, lambda: not second.pending and any(item.email == email for item in second.current_screen.users))
        assert second.backend.get_user(user.id).name == "GUI User Edited"
        second.show("tables")
        spin(second_root, lambda: not second.pending and any(item.number == number for item in second.current_screen.tables))
        assert second.backend.get_table(table.id).capacity == 6
        select_row(second.current_screen, table.id)
        second.current_screen._delete()
        spin(second_root, lambda: not second.pending and second.backend.get_table(table.id) is None)
        second.show("users")
        spin(second_root, lambda: not second.pending)
        select_row(second.current_screen, user.id)
        second.current_screen._delete()
        spin(second_root, lambda: not second.pending and second.backend.get_user(user.id) is None)
    finally:
        if not second.closed:
            spin(second_root, lambda: not second.pending)
            second.close()
    assert not messages


def test_booking_availability_prefill_errors_and_logs(gui, own_data, caplog):
    """Формы брони проверяют UTC, доступность, ошибки и безопасный журнал."""
    root, app, messages = gui
    email, number = own_data.email, own_data.number
    user = app.backend.create_user("GUI Booking", email)
    own_data.record_user(user)
    table = app.backend.create_table(number, 4)
    own_data.record_table(table)
    app.show("bookings")
    screen = app.current_screen
    spin(root, lambda: not app.pending and bool(screen.user_labels) and bool(screen.table_labels))
    screen._create()
    dialog = dialog_for(screen)
    assert dialog is not None
    user_label = next(label for label, item_id in screen.user_labels.items() if item_id == user.id)
    table_label = next(label for label, item_id in screen.table_labels.items() if item_id == table.id)
    set_field(dialog, "user", user_label)
    set_field(dialog, "table", table_label)
    local = START.astimezone(LOCAL_ZONE)
    set_field(dialog, "date", local.strftime("%d.%m.%Y"))
    set_field(dialog, "start_time", local.strftime("%H:%M"))
    set_field(dialog, "end_time", (local + timedelta(hours=1)).strftime("%H:%M"))
    with caplog.at_level(logging.DEBUG):
        dialog._save()
        spin(root, lambda: dialog_for(screen) is None and not app.pending and any(item.user_id == user.id and item.table_id == table.id for item in screen.bookings))
    booking = next(item for item in screen.bookings if item.user_id == user.id and item.table_id == table.id)
    own_data.record_booking(booking)
    assert (booking.start_at, booking.end_at) == (START, START + timedelta(hours=1))
    assert local.strftime("%H:%M") in screen.view.item(str(booking.id), "values")[2]
    screen.date_filter.insert(0, local.strftime("%d.%m.%Y"))
    screen._render()
    assert str(booking.id) in screen.view.get_children()
    screen.date_filter.delete(0, "end")
    screen._render()
    assert email not in caplog.text and "GUI Booking" not in caplog.text
    if app.database.config.password and app.database.config.password in caplog.text:
        pytest.fail("Пароль БД попал в журнал интерфейса")

    select_row(screen, booking.id)
    screen._edit()
    dialog = dialog_for(screen)
    assert dialog.inputs["start_time"].get() == local.strftime("%H:%M")
    set_field(dialog, "end_time", (local + timedelta(hours=2)).strftime("%H:%M"))
    dialog._save()
    spin(root, lambda: dialog_for(screen) is None and not app.pending and any(item.id == booking.id and item.end_at == START + timedelta(hours=2) for item in screen.bookings))

    app.show("availability")
    available = app.current_screen
    spin(root, lambda: not app.pending and table.id in available.table_labels.values())
    available.table.set(next(label for label, item_id in available.table_labels.items() if item_id == table.id))

    def interval(start, end):
        """Заполнить время Москвы на экране доступности."""
        for key, value in (("date", start.strftime("%d.%m.%Y")), ("start_time", start.strftime("%H:%M")), ("end_time", end.strftime("%H:%M"))):
            field = available.fields[key]
            field.delete(0, "end")
            field.insert(0, value)

    interval(local + timedelta(minutes=30), local + timedelta(hours=3))
    available._check()
    spin(root, lambda: not app.pending and "занят" in available.result.cget("text"))
    assert available.checked is None
    interval(local + timedelta(hours=2), local + timedelta(hours=3))
    available._check()
    spin(root, lambda: not app.pending and "свободен" in available.result.cget("text"))
    assert available.checked == {"table_id": table.id, "start_at": START + timedelta(hours=2), "end_at": START + timedelta(hours=3)}
    assert "disabled" not in available.create_button.state()
    available._create()
    prefilled = dialog_for(app.current_screen)
    spin(root, lambda: prefilled is not None or dialog_for(app.current_screen) is not None)
    prefilled = dialog_for(app.current_screen)
    assert prefilled.inputs["table"].get() == table_label
    assert prefilled.inputs["start_time"].get() == (local + timedelta(hours=2)).strftime("%H:%M")
    prefilled.destroy()

    app.show("availability")
    available = app.current_screen
    spin(root, lambda: not app.pending and table.id in available.table_labels.values())
    available.table.set(next(label for label, item_id in available.table_labels.items() if item_id == table.id))
    field = available.fields["end_time"]
    field.delete(0, "end")
    field.insert(0, "invalid")
    available._check()
    assert any("Проверьте время" in title for _, title, _ in messages)
    assert available.checked is None
    assert "disabled" in available.create_button.state()

    app.show("bookings")
    screen = app.current_screen
    spin(root, lambda: not app.pending and any(item.id == booking.id for item in screen.bookings))
    select_row(screen, booking.id)
    screen._delete()
    spin(root, lambda: not app.pending and app.backend.get_booking(booking.id) is None)
    assert app.backend.get_user(user.id) is not None


def test_booking_edit_preserves_unedited_seconds(gui, own_data):
    """Сохранение формы не обрезает секунды и микросекунды старого интервала."""
    root, app, _messages = gui
    user = app.backend.create_user("GUI Precision", own_data.email)
    own_data.record_user(user)
    table = app.backend.create_table(own_data.number, 4)
    own_data.record_table(table)
    start = START + timedelta(seconds=17, microseconds=123456)
    end = start + timedelta(hours=1)
    booking = app.backend.create_booking(user.id, table.id, start, end)
    own_data.record_booking(booking)
    app.show("bookings")
    screen = app.current_screen
    spin(root, lambda: not app.pending and any(item.id == booking.id for item in screen.bookings))
    select_row(screen, booking.id)
    screen._edit()
    dialog = dialog_for(screen)
    dialog._save()
    spin(root, lambda: dialog_for(screen) is None and not app.pending)
    updated = app.backend.get_booking(booking.id)
    assert updated.start_at == start
    assert updated.end_at == end


def test_booking_edit_start_preserves_unedited_end_precision(gui, own_data):
    root, app, _messages = gui
    user = app.backend.create_user("GUI End Precision", own_data.email)
    own_data.record_user(user)
    table = app.backend.create_table(own_data.number, 4)
    own_data.record_table(table)
    start = START + timedelta(seconds=17, microseconds=123456)
    end = start + timedelta(hours=1)
    booking = app.backend.create_booking(user.id, table.id, start, end)
    own_data.record_booking(booking)
    app.show("bookings")
    screen = app.current_screen
    spin(root, lambda: not app.pending and any(item.id == booking.id for item in screen.bookings))
    select_row(screen, booking.id)
    screen._edit()
    dialog = dialog_for(screen)
    set_field(dialog, "start_time", (start.astimezone(LOCAL_ZONE) + timedelta(minutes=15)).strftime("%H:%M"))
    dialog._save()
    spin(root, lambda: dialog_for(screen) is None and not app.pending)
    updated = app.backend.get_booking(booking.id)
    assert updated.start_at != start
    assert updated.end_at == end


def test_booking_edit_next_day_start_preserves_end_precision(gui, own_data):
    root, app, _messages = gui
    user = app.backend.create_user("GUI Next Day Precision", own_data.email)
    own_data.record_user(user)
    table = app.backend.create_table(own_data.number, 4)
    own_data.record_table(table)
    start = datetime(2026, 3, 1, 23, 30, tzinfo=LOCAL_ZONE).astimezone(UTC)
    end = datetime(2026, 3, 2, 0, 30, 17, 123456, tzinfo=LOCAL_ZONE).astimezone(UTC)
    booking = app.backend.create_booking(user.id, table.id, start, end)
    own_data.record_booking(booking)
    app.show("bookings")
    screen = app.current_screen
    spin(root, lambda: not app.pending and any(item.id == booking.id for item in screen.bookings))
    select_row(screen, booking.id)
    screen._edit()
    dialog = dialog_for(screen)
    set_field(dialog, "date", "02.03.2026")
    set_field(dialog, "start_time", "00:15")
    dialog._save()
    spin(root, lambda: dialog_for(screen) is None and not app.pending)
    updated = app.backend.get_booking(booking.id)
    assert updated.start_at == datetime(2026, 3, 2, 0, 15, tzinfo=LOCAL_ZONE).astimezone(UTC)
    assert updated.end_at == end


def test_booking_status_color_survives_row_stripes(gui, own_data):
    root, app, _messages = gui
    guest = app.backend.create_user("GUI Status", own_data.email)
    own_data.record_user(guest)
    table = app.backend.create_table(own_data.number, 4)
    own_data.record_table(table)
    booking = app.backend.create_booking(guest.id, table.id, START, START + timedelta(hours=1), "PENDING")
    own_data.record_booking(booking)
    app.show("bookings")
    screen = app.current_screen
    spin(root, lambda: not app.pending and str(booking.id) in screen.view.get_children())
    assert screen.view.set(str(booking.id), "booking_status") == "Ожидает подтверждения"
    tags = screen.view.item(str(booking.id), "tags")
    assert "PENDING" in tags
    assert any(tag.startswith("stripe_") for tag in tags)
    def luminance(color):
        channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
        return sum(weight * value for weight, value in zip((0.2126, 0.7152, 0.0722), linear))

    for status in theme.STATUS_COLORS:
        assert not screen.view.tag_configure(status, "foreground")
        for background in (theme.PANEL, theme.ROW_ALT):
            a, b = sorted((luminance(theme.TEXT), luminance(background)))
            assert (b + 0.05) / (a + 0.05) >= 4.5
    assert all(not screen.view.tag_configure(tag, "foreground") for tag in tags if tag.startswith("stripe_"))


def test_booking_status_filter_and_change_action(gui, own_data):
    root, app, _messages = gui
    guest = app.backend.create_user("GUI Lifecycle", own_data.email)
    own_data.record_user(guest)
    table = app.backend.create_table(own_data.number, 4)
    own_data.record_table(table)
    booking = app.backend.create_booking(guest.id, table.id, START, START + timedelta(hours=1), "PENDING")
    own_data.record_booking(booking)
    app.show("bookings")
    screen = app.current_screen
    spin(root, lambda: not app.pending and str(booking.id) in screen.view.get_children())
    screen.status_filter.set("Подтверждена")
    screen._render()
    assert str(booking.id) not in screen.view.get_children()


    screen.status_filter.set("Ожидает подтверждения")
    screen._render()
    assert str(booking.id) in screen.view.get_children()
    select_row(screen, booking.id)
    screen._selection_changed()
    assert "disabled" not in screen.change_status_button.state()
    screen.change_status_button.invoke()
    dialog = dialog_for(screen)
    assert dialog is not None
    set_field(dialog, "status", "Подтверждена")
    dialog._save()
    spin(root, lambda: dialog_for(screen) is None and not app.pending)
    assert app.backend.get_booking(booking.id).status == "CONFIRMED"
    assert str(booking.id) not in screen.view.get_children()


def test_terminal_booking_cannot_open_edit_with_return_or_double_click(gui, own_data):
    """Конечный статус закрывает редактирование и обход кнопки событиями таблицы."""
    root, app, _messages = gui
    guest = app.backend.create_user("GUI Terminal", own_data.email)
    own_data.record_user(guest)
    table = app.backend.create_table(own_data.number, 4)
    own_data.record_table(table)
    booking = app.backend.create_booking(guest.id, table.id, START, START + timedelta(hours=1))
    own_data.record_booking(booking)
    app.backend.change_booking_status(booking.id, "CANCELLED")
    app.show("bookings")
    screen = app.current_screen
    spin(root, lambda: not app.pending and str(booking.id) in screen.view.get_children())
    select_row(screen, booking.id)
    screen._selection_changed()
    assert "disabled" in screen.edit_button.state()
    screen.view.event_generate("<Return>", when="tail")
    root.update()
    assert dialog_for(screen) is None
    assert screen.view.bind("<Double-1>")
    screen._edit()
    root.update()
    assert dialog_for(screen) is None


def test_booking_filter_status_recovers_and_survives_refresh(gui):
    """Ошибка даты сохраняется после загрузки и снимается после исправления."""
    root, app, _messages = gui
    app.show("bookings")
    screen = app.current_screen
    spin(root, lambda: not app.pending)
    screen.date_filter.insert(0, "bad-date")
    screen._render()
    assert "ДД.ММ.ГГГГ" in screen.status.cget("text")
    screen.refresh()
    spin(root, lambda: not app.pending)
    assert "ДД.ММ.ГГГГ" in screen.status.cget("text")
    screen.date_filter.delete(0, "end")
    screen._render()
    assert "ДД.ММ.ГГГГ" not in screen.status.cget("text")


def test_table_scrollbars_and_dark_selection(gui):
    """Полосы появляются по необходимости, а строки и фокус используют тёмную тему."""
    root, app, _messages = gui
    app.show("tables")
    screen = app.current_screen
    spin(root, lambda: not app.pending)
    view = screen.view
    vertical = next(child for child in view.master.winfo_children()
                    if isinstance(child, ttk.Scrollbar) and str(child.cget("orient")) == "vertical")
    horizontal = next(child for child in view.master.winfo_children()
                      if isinstance(child, ttk.Scrollbar) and str(child.cget("orient")) == "horizontal")
    view.delete(*view.get_children())
    root.update()
    assert not vertical.grid_info()
    assert not horizontal.grid_info()
    for index in range(80):
        view.insert("", "end", iid=str(index + 1), values=(index + 1, 4))
    components.stripe_rows(view)
    root.update()
    assert vertical.grid_info()
    assert view.item(view.get_children()[0], "tags") == ("stripe_even",)
    assert view.item(view.get_children()[1], "tags") == ("stripe_odd",)
    view.selection_set(view.get_children()[1])
    style = ttk.Style(root)
    assert style.lookup("Treeview", "background", ("selected",)) == theme.BROWN
    assert style.lookup("TEntry", "bordercolor", ("focus",)) == theme.GOLD
    for column in view["columns"]:
        view.column(column, width=900, stretch=False)
    root.update()
    assert horizontal.grid_info()


def test_delete_false_status_survives_reload(gui, own_data, monkeypatch):
    """Конкурентное удаление не выдаёт ложное сообщение об успехе."""
    root, app, _messages = gui
    user = app.backend.create_user("GUI Delete", own_data.email)
    own_data.record_user(user)
    app.show("users")
    screen = app.current_screen
    spin(root, lambda: not app.pending and any(item.id == user.id for item in screen.users))
    select_row(screen, user.id)
    monkeypatch.setattr(app.backend, "delete_user", lambda _id: False)
    screen._delete()
    spin(root, lambda: not app.pending and "уже удалён" in screen.status.cget("text"))
    assert app.backend.get_user(user.id) is not None


def test_extreme_utc_booking_does_not_hide_normal_rows(gui, own_data):
    """Граничная UTC бронь видна в двух экранах, её форма даёт предупреждение."""
    root, app, messages = gui
    user = app.backend.create_user("GUI Extreme", own_data.email)
    own_data.record_user(user)
    table = app.backend.create_table(own_data.number, 4)
    own_data.record_table(table)
    normal = app.backend.create_booking(user.id, table.id, START, START + timedelta(hours=1))
    own_data.record_booking(normal)
    late = datetime(9999, 12, 31, 22, tzinfo=UTC)
    extreme = app.backend.create_booking(user.id, table.id, late, late + timedelta(hours=1))
    own_data.record_booking(extreme)
    app.show("dashboard")
    dashboard = app.current_screen
    spin(root, lambda: not app.pending and dashboard.view.get_children())
    stamps = [dashboard.view.item(item, "values")[2] for item in dashboard.view.get_children()]
    assert any("UTC" in stamp for stamp in stamps)
    assert any("2098" in stamp for stamp in stamps)
    app.show("bookings")
    screen = app.current_screen
    spin(root, lambda: not app.pending and str(extreme.id) in screen.view.get_children())
    assert str(normal.id) in screen.view.get_children()
    assert "UTC" in screen.view.item(str(extreme.id), "values")[2]
    select_row(screen, extreme.id)
    screen._edit()
    assert any("вне диапазона" in title.lower() for _, title, _ in messages)
    assert dialog_for(screen) is None


def test_missing_prefill_and_edit_options_do_not_open_wrong_form(gui, own_data):
    """Исчезнувшие стол и гость не подменяются первым вариантом формы."""
    root, app, messages = gui
    user = app.backend.create_user("GUI Missing Option", own_data.email)
    own_data.record_user(user)
    table = app.backend.create_table(own_data.number, 2)
    own_data.record_table(table)
    missing_id = 10**18
    app.show("bookings", prefill={"table_id": missing_id, "start_at": START, "end_at": START + timedelta(hours=1)})
    screen = app.current_screen
    spin(root, lambda: not app.pending and bool(screen.user_labels) and bool(screen.table_labels))
    assert dialog_for(screen) is None
    assert any(kind == "showwarning" and "обновите" in message.lower() for kind, _, message in messages)

    for missing_user, missing_table in ((missing_id, table.id), (user.id, missing_id)):
        messages.clear()
        stale = Booking(missing_id, missing_user, missing_table, START, START + timedelta(hours=1))
        screen._form(stale)
        root.update()
        assert dialog_for(screen) is None
        assert any(kind == "showwarning" and "обновите" in message.lower() for kind, _, message in messages)


def test_premium_navigation_and_selection_actions(gui):
    """Активный раздел виден, опасные действия требуют выделения."""
    root, app, _messages = gui
    for key in ("users", "tables", "bookings"):
        app.show(key)
        screen = app.current_screen
        spin(root, lambda: not app.pending)
        assert app.nav_buttons[key].cget("style") == "Active.Nav.TButton"
        assert "disabled" in screen.edit_button.state()
        assert "disabled" in screen.delete_button.state()
        assert len({str(button.cget("style")) for button in app.nav_buttons.values()}) == 2


def test_dashboard_columns_and_equal_metric_cards(gui):
    """Сводка показывает реальные числа и обе границы интервала."""
    root, app, _messages = gui
    screen = app.current_screen
    spin(root, lambda: not app.pending)
    assert screen.view["columns"] == ("user", "table", "start", "end", "booking_status")
    assert int(screen.values["users"].cget("text")) == len(app.backend.list_users())
    assert int(screen.values["tables"].cget("text")) == len(app.backend.list_tables())
    assert int(screen.values["bookings"].cget("text")) == len(app.backend.list_bookings())
    assert screen.values["users"].master.grid_info()["column"] == 0
    assert screen.values["tables"].master.grid_info()["column"] == 1
    assert screen.values["bookings"].master.grid_info()["column"] == 2


def test_enter_opens_selected_form_without_tk_callback_error(gui, own_data):
    """Enter вызывает редактирование напрямую и не создаёт ошибку Tk callback."""
    root, app, _messages = gui
    errors = []
    root.report_callback_exception = lambda *details: errors.append(details)
    user = app.backend.create_user("GUI Keyboard", own_data.email)
    own_data.record_user(user)
    table = app.backend.create_table(own_data.number, 2)
    own_data.record_table(table)
    for name, row_id in (("users", user.id), ("tables", table.id)):
        app.show(name)
        screen = app.current_screen
        spin(root, lambda: not app.pending and str(row_id) in screen.view.get_children())
        select_row(screen, row_id)
        screen.view.focus_force()
        root.update()
        assert root.focus_get() == screen.view
        screen.view.event_generate("<Return>", when="tail")
        root.update()
        dialog = dialog_for(screen)
        assert dialog is not None
        dialog.destroy()
    assert errors == []


def test_dashboard_status_recovers_and_cards_match_width(gui, monkeypatch):
    """Ошибка обновления видна в sidebar, успех восстанавливает индикатор."""
    root, app, _messages = gui
    screen = app.current_screen
    spin(root, lambda: not app.pending)
    root.update_idletasks()
    widths = [label.master.winfo_width() for label in screen.values.values()]
    assert max(widths) - min(widths) <= 1
    original = app.backend.list_users
    monkeypatch.setattr(app.backend, "list_users", lambda: (_ for _ in ()).throw(RuntimeError("Тестовая ошибка")))
    screen.refresh()
    spin(root, lambda: not app.pending and "недоступна" in app.db_label.cget("text"))
    assert app.db_label.winfo_ismapped()
    monkeypatch.setattr(app.backend, "list_users", original)
    screen.refresh()
    spin(root, lambda: not app.pending and "подключена" in app.db_label.cget("text"))

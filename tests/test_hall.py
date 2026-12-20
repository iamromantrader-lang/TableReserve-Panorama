"""Проверки четырнадцати физических зон без изменения рабочей БД."""

from datetime import datetime, timedelta, timezone
from math import ceil
from uuid import uuid4

from backend import Backend
from models.booking import Booking
from models.table import Table
from ui.screens.hall import PLAN, SLOTS, hall_state
from test_gui import gui, spin


START = datetime(2098, 6, 1, 12, tzinfo=timezone.utc)
END = START + timedelta(hours=2)


def test_plan_and_unmapped_slots():
    assert PLAN.is_file()
    assert len(SLOTS) == len({number for number, _, _ in SLOTS}) == 14
    tables = [Table(101 + number, number, 4) for number in range(1, 6)]
    states = hall_state(tables, [], START, END)
    assert [states[number][1] for number in range(1, 15)] == ["free"] * 5 + ["unmapped"] * 9
    assert states[6][0] is None
    assert states[4][0].id == 105


def test_real_statuses_and_half_open_overlap():
    tables = [Table(100 + number, number, 4) for number in range(1, 15)]
    bookings = [
        Booking(1, 1, 101, START, END, "CONFIRMED"),
        Booking(2, 1, 102, START, END, "SEATED"),
        Booking(3, 1, 103, END, END + timedelta(hours=1), "CONFIRMED"),
        Booking(4, 1, 104, START, END, "CANCELLED"),
    ]
    states = hall_state(tables, bookings, START, END)
    assert len(states) == 14
    assert states[1][1] == "booked"
    assert states[2][1] == "seated"
    assert states[3][1] == states[4][1] == "free"
    assert [booking.id for booking in states[1][2]] == [1]


def test_fourteen_tables_from_isolated_database(db):
    assert db.config.name == db.expected_database == "table_reserve_test"
    assert db.config.port == 5433
    with db.transaction() as cursor:
        db.execute(cursor, "SELECT current_database()")
        assert cursor.fetchone()[0] == "table_reserve_test"
    backend = Backend(db)
    created = []
    user = None
    booking = None
    try:
        existing = {table.number for table in backend.list_tables()}
        for number in range(1, 15):
            if number not in existing:
                created.append(backend.create_table(number, 4).id)
        user = backend.create_user("Hall Test", f"hall{uuid4().hex}@example.invalid")
        target = next(table for table in backend.list_tables() if table.number == 14)
        booking = backend.create_booking(user.id, target.id, START, END)
        states = hall_state(backend.list_tables(), backend.list_bookings(), START, END)
        assert len(states) == 14
        assert all(states[number][0] is not None for number in range(1, 15))
        assert states[14][0].id == target.id
        assert states[14][1] == "booked"
        assert booking.id in [item.id for item in states[14][2]]
        backend.change_booking_status(booking.id, "SEATED")
        states = hall_state(backend.list_tables(), backend.list_bookings(), START, END)
        assert states[14][1] == "seated"
    finally:
        if booking:
            backend.delete_booking(booking.id)
        if user:
            backend.delete_user(user.id)
        for table_id in created:
            backend.delete_table(table_id)


def test_hall_canvas_zoom_and_navigation(gui, monkeypatch):
    root, app, _ = gui
    app.show("hall")
    spin(root, lambda: not app.pending)
    screen = app.current_screen
    assert len(screen.canvas.find_withtag("table_14")) == 2
    image = next(item for item in screen.canvas.find_all() if screen.canvas.type(item) == "image")
    offset_x, offset_y = screen.canvas.coords(image)
    factor = max(1, ceil(screen.source.width() / screen.canvas.winfo_width()),
                 ceil(screen.source.height() / screen.canvas.winfo_height()))
    assert screen.photo.width() == screen.source.subsample(factor).width()
    for number, x, y in SLOTS:
        oval = screen.canvas.find_withtag(f"table_{number}")[0]
        left, top, right, bottom = screen.canvas.coords(oval)
        assert abs((left + right) / 2 - (offset_x + x / factor)) < 1
        assert abs((top + bottom) / 2 - (offset_y + y / factor)) < 1
    before = screen.photo.width()
    screen._zoom(-1)
    assert screen.photo.width() > before
    factor = max(1, factor - 1)
    assert screen.photo.width() == screen.source.subsample(factor).width()
    image = next(item for item in screen.canvas.find_all() if screen.canvas.type(item) == "image")
    offset_x, offset_y = screen.canvas.coords(image)
    screen.canvas.xview_moveto(1)
    screen.canvas.yview_moveto(1)
    root.update()
    _, x, y = SLOTS[-1]
    screen.canvas.event_generate("<Button-1>", x=round(offset_x + x / factor - screen.canvas.canvasx(0)),
                                 y=round(offset_y + y / factor - screen.canvas.canvasy(0)))
    assert screen.selected == 14
    assert screen.create_button.instate(["disabled"]) == (screen.states[14][1] != "free")
    if screen.states[14][1] == "free":
        calls = []
        monkeypatch.setattr(app, "show", lambda name, **kwargs: calls.append((name, kwargs)))
        screen._create()
        assert calls[0][0] == "bookings"
        assert calls[0][1]["prefill"]["table_id"] == screen.states[14][0].id
    conflict = Booking(987, 1, 999, START, END, "CONFIRMED")
    screen.states[14] = (Table(999, 14, 4), "booked", [conflict] * 8)
    screen.interval = (START, END)
    screen._details()
    root.update()
    assert screen.detail.winfo_height() <= screen.detail.master.winfo_height()
    assert float(screen.detail.yview()[1]) < 1
    calls = []
    monkeypatch.setattr(app, "show", lambda name, **kwargs: calls.append((name, kwargs)))
    screen.view_button.invoke()
    assert calls == [("bookings", {"focus_table_id": 999})]

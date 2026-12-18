"""Границы календаря, реальные данные и переходы по блокам."""

from datetime import date, datetime, timedelta, timezone

from models.booking import Booking, STATUS_LABELS
from ui.formatting import LOCAL_ZONE, format_date
from ui.screens.calendar import COLORS, booking_segments, period_days, segment_lanes
from ui import theme
from test_gui import gui, own_data, spin


def test_period_and_midnight_segments():
    monday = date(2098, 6, 2)
    week = period_days(monday, "Неделя")
    assert len(week) == 7 and week[0].weekday() == 0
    assert period_days(monday, "День") == (monday,)
    start = datetime(2098, 6, 1, 23, 30, tzinfo=LOCAL_ZONE)
    end = start + timedelta(hours=2)
    booking = Booking(1, 1, 1, start, end)
    segments = booking_segments([booking], (start.date(), end.date()))
    assert len(segments) == 2
    assert segments[0][2].date() == end.date()
    assert segments[1][1].hour == 0
    assert booking_segments([booking], (end.date() + timedelta(days=1),)) == []
    assert set(COLORS) == {"PENDING", "CONFIRMED", "SEATED", "COMPLETED", "CANCELLED", "NO_SHOW"}
    assert COLORS == theme.STATUS_COLORS


def test_three_overlapping_blocks_have_stable_lanes():
    start = datetime(2098, 6, 2, 12, tzinfo=LOCAL_ZONE)
    bookings = [Booking(index, 1, index, start + timedelta(minutes=offset),
                        start + timedelta(minutes=offset + duration))
                for index, offset, duration in ((1, 0, 90), (2, 15, 60), (3, 30, 30), (4, 90, 30))]
    placed = segment_lanes(booking_segments(bookings, (start.date(),)))
    assert [(item[3].id, lane, count) for item, lane, count in placed] == [
        (1, 0, 3), (2, 1, 3), (3, 2, 3), (4, 0, 1)]


def test_week_boundary_and_half_open():
    sunday = date(2098, 6, 8)
    start = datetime.combine(sunday, datetime.min.time(), LOCAL_ZONE) + timedelta(hours=23)
    booking = Booking(2, 1, 1, start, start + timedelta(hours=1))
    assert len(booking_segments([booking], period_days(sunday, "Неделя"))) == 1
    assert booking_segments([booking], (sunday + timedelta(days=1),)) == []


def test_calendar_backend_and_clicks(gui, own_data, monkeypatch):
    root, app, _ = gui
    user = app.backend.create_user("Calendar Test", own_data.email)
    table = app.backend.create_table(own_data.number, 4)
    own_data.user_ids.add(user.id)
    own_data.table_ids.add(table.id)
    start = datetime(2098, 6, 2, 12, tzinfo=timezone.utc)
    booking = app.backend.create_booking(user.id, table.id, start, start + timedelta(hours=1))
    own_data.booking_ids.add(booking.id)
    app.show("calendar")
    screen = app.current_screen
    screen.day.delete(0, "end")
    screen.day.insert(0, format_date(start.astimezone(LOCAL_ZONE).date()))
    spin(root, lambda: not app.pending)
    screen._render()
    assert screen.canvas.find_withtag(f"booking_{booking.id}")
    labels = screen.table_filter.cget("values")
    screen.table_filter.set(next(value for value in labels if value.startswith(f"Столик №{table.number} ·")))
    screen._render()
    app.backend.change_booking_status(booking.id, "SEATED")
    screen.refresh()
    spin(root, lambda: not app.pending)
    assert screen.canvas.itemcget(screen.canvas.find_withtag(f"booking_{booking.id}")[0], "fill") == COLORS["SEATED"]
    screen.status_filter.set(STATUS_LABELS["CONFIRMED"])
    screen.status_filter.event_generate("<<ComboboxSelected>>")
    assert not screen.canvas.find_withtag(f"booking_{booking.id}")
    screen.status_filter.set(STATUS_LABELS["SEATED"])
    screen.status_filter.event_generate("<<ComboboxSelected>>")
    assert screen.canvas.find_withtag(f"booking_{booking.id}")
    screen.mode.set("День")
    screen.mode.event_generate("<<ComboboxSelected>>")
    assert screen.heading.cget("text") == format_date(start.astimezone(LOCAL_ZONE).date())
    navigation = screen.day.master
    buttons = {child.cget("text"): child for child in navigation.winfo_children() if hasattr(child, "invoke")}
    buttons["‹"].invoke()
    assert not screen.canvas.find_withtag(f"booking_{booking.id}")
    buttons["›"].invoke()
    assert screen.canvas.find_withtag(f"booking_{booking.id}")
    buttons["Сегодня"].invoke()
    assert screen.day.get() == format_date(datetime.now(LOCAL_ZONE).date())
    screen.day.delete(0, "end")
    screen.day.insert(0, format_date(start.astimezone(LOCAL_ZONE).date()))
    screen.day.entry.focus_force()
    screen.day.entry.event_generate("<KeyRelease>", keysym="1")
    root.update()
    assert screen.canvas.find_withtag(f"booking_{booking.id}")
    screen.day.delete(0, "end")
    screen.day.insert(0, "bad")
    screen.day.entry.event_generate("<KeyRelease>", keysym="1")
    root.update()
    assert not screen.canvas.find_withtag(f"booking_{booking.id}")
    assert screen.heading.cget("text") == "Некорректная дата"
    screen.day.delete(0, "end")
    screen.day.insert(0, format_date(start.astimezone(LOCAL_ZONE).date()))
    screen.day.entry.event_generate("<KeyRelease>", keysym="1")
    root.update()
    screen.canvas.yview_moveto(0.6)
    root.update()
    block = screen.canvas.find_withtag(f"booking_{booking.id}")[0]
    x1, y1, x2, y2 = screen.canvas.coords(block)
    screen.canvas.event_generate("<Button-1>", x=int((x1 + x2) / 2 - screen.canvas.canvasx(0)),
                                 y=int((y1 + y2) / 2 - screen.canvas.canvasy(0)))
    spin(root, lambda: app.current_screen is not screen and not app.pending)
    assert app.current_screen.view.selection() == (str(booking.id),)
    app.show("calendar")
    screen = app.current_screen
    spin(root, lambda: not app.pending)
    screen.day.delete(0, "end")
    screen.day.insert(0, format_date(start.astimezone(LOCAL_ZONE).date()))
    screen._render()
    calls = []
    monkeypatch.setattr(app, "show", lambda name, **kwargs: calls.append((name, kwargs)))
    screen.table_filter.set(next(value for value in screen.table_filter.cget("values")
                                 if value.startswith(f"Столик №{table.number} ·")))
    screen._render()
    screen.canvas.yview_moveto(0.7)
    root.update()
    screen.canvas.event_generate("<Button-1>", x=70, y=int(32 + 17 * 56 - screen.canvas.canvasy(0)))
    assert calls[-1][0] == "bookings"
    assert calls[-1][1]["prefill"]["table_id"] == table.id

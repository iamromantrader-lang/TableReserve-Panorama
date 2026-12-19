"""Проверки расчёта и интерфейса аналитики на защищённой test DB."""

from datetime import date, datetime, timedelta, timezone

from models.booking import Booking
from models.table import Table
from ui.formatting import LOCAL_ZONE, format_date
from ui.screens.analytics import analytics, period_bounds
from test_gui import gui, spin


def test_leap_month_boundaries_and_clipped_occupancy():
    first, last, start, end = period_bounds(date(2096, 2, 15), "Месяц")
    assert (first, last) == (date(2096, 2, 1), date(2096, 3, 1))
    assert start.astimezone(LOCAL_ZONE).date() == first
    tables = [Table(1, 1, 4), Table(2, 2, 4)]
    bookings = [
        Booking(1, 1, 1, start - timedelta(hours=1), start + timedelta(hours=2), "CONFIRMED"),
        Booking(2, 1, 1, start + timedelta(hours=1), start + timedelta(hours=3), "COMPLETED"),
        Booking(3, 1, 2, end - timedelta(hours=1), end + timedelta(hours=2), "CANCELLED"),
        Booking(4, 1, 2, end, end + timedelta(hours=1), "NO_SHOW"),
    ]
    result = analytics(tables, bookings, date(2096, 2, 15), "Месяц")
    assert result["counts"]["CONFIRMED"] == 0
    assert result["counts"]["COMPLETED"] == 1
    assert result["counts"]["CANCELLED"] == 1
    assert result["counts"]["NO_SHOW"] == 0
    assert result["by_table"][1] == 180
    assert result["by_table"][2] == 0
    assert result["occupancy"] == 100 * 180 / (2 * 29 * 24 * 60)
    assert sum(result["hourly"]) == 180


def test_cross_midnight_counted_on_start_day_and_empty_tables():
    local = datetime(2098, 6, 2, 23, 30, tzinfo=LOCAL_ZONE)
    booking = Booking(1, 1, 1, local, local + timedelta(hours=1), "SEATED")
    result = analytics([Table(1, 1, 4)], [booking], local.date(), "День")
    assert result["total"] == 1
    assert result["by_table"][1] == 30
    assert result["by_day"][local.date()] == 1
    assert result["hourly"][23] == 30
    assert analytics([], [booking], local.date(), "День")["occupancy"] is None


def test_dst_days_use_actual_minutes_and_hour_capacity():
    table = Table(1, 1, 4)
    for day, expected_hours in ((date(2010, 10, 31), 25), (date(2010, 3, 28), 23)):
        _, _, start, end = period_bounds(day, "День")
        assert (end - start).total_seconds() / 3600 == expected_hours
        booking = Booking(1, 1, table.id, start, end, "COMPLETED")
        result = analytics([table], [booking], day, "День")
        assert result["occupancy"] == 100
        assert result["by_table"][table.id] == expected_hours * 60
        assert sum(result["hourly"]) == sum(result["hour_capacity"]) == expected_hours * 60
        assert all(occupied <= available for occupied, available in zip(result["hourly"], result["hour_capacity"]))


def test_analytics_uses_backend_records(records):
    backend, db, user_factory, table_factory, _ = records
    assert db.config.name == db.expected_database == "table_reserve_test"
    assert db.config.port == 5433
    with db.transaction() as cursor:
        db.execute(cursor, "SELECT current_database()")
        assert cursor.fetchone()[0] == "table_reserve_test"
    user, table = user_factory(), table_factory()
    start = datetime(2098, 6, 1, 12, tzinfo=timezone.utc)
    booking = backend.create_booking(user.id, table.id, start, start + timedelta(hours=1))
    result = analytics(backend.list_tables(), backend.list_bookings(), start.astimezone(LOCAL_ZONE).date(), "День")
    assert result["counts"]["CONFIRMED"] >= 1
    assert result["by_table"][table.id] >= 60
    backend.change_booking_status(booking.id, "CANCELLED")
    changed = analytics(backend.list_tables(), backend.list_bookings(), start.astimezone(LOCAL_ZONE).date(), "День")
    assert changed["by_table"][table.id] == 0


def test_analytics_gui_period_and_empty_state(gui):
    root, app, _ = gui
    app.show("analytics")
    screen = app.current_screen
    spin(root, lambda: not app.pending)
    screen.mode.set("День")
    screen.day.delete(0, "end")
    screen.day.insert(0, format_date(date(2098, 1, 1)))
    screen.refresh()
    spin(root, lambda: not app.pending)
    assert screen.metrics["days"] == 1
    assert screen.period_label.cget("text") == "01.01.2098 — 01.01.2098"
    screen.mode.set("Неделя")
    screen.refresh()
    spin(root, lambda: not app.pending)
    assert screen.metrics["days"] == 7
    screen.day.delete(0, "end")
    screen.day.insert(0, "bad")
    screen.refresh()
    root.update()
    assert screen.metrics is None
    assert "ДД.ММ.ГГГГ" in screen.status.cget("text")

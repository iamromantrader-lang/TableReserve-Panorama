"""Проверки Backend только на table_reserve_test."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

import pg8000.dbapi
import pytest

from models.booking import utc_interval

UTC = timezone.utc
BASE = datetime(2098, 6, 1, 12, tzinfo=UTC)


def test_availability_overlap_boundaries_and_tables(records):
    """Проверить пересечения, границы и независимость столов."""
    backend, _, user, table, booking = records
    u, t1, t2 = user(), table(), table()
    b = booking(u.id, t1.id)
    assert not backend.check_table_availability(t1.id, BASE + timedelta(minutes=30), BASE + timedelta(hours=2))
    assert not backend.check_table_availability(t1.id, BASE + timedelta(minutes=15), BASE + timedelta(minutes=45))
    assert not backend.check_table_availability(t1.id, BASE, BASE + timedelta(hours=1))
    assert backend.check_table_availability(t1.id, BASE - timedelta(hours=1), BASE)
    assert backend.check_table_availability(t1.id, BASE + timedelta(hours=1), BASE + timedelta(hours=2))
    assert backend.check_table_availability(t2.id, BASE, BASE + timedelta(hours=1))
    assert backend.check_table_availability(t1.id, BASE, BASE + timedelta(hours=1), exclude_booking_id=b.id)
    with pytest.raises(ValueError):
        booking(u.id, t1.id, BASE + timedelta(minutes=30), BASE + timedelta(hours=2))


def test_invalid_intervals_and_timezone(records):
    """Неверные интервалы отклоняются, даты переводятся в UTC."""
    backend, _, user, table, booking = records
    u, t = user(), table()
    for start, end in [(BASE, BASE), (BASE + timedelta(hours=1), BASE), (BASE.replace(tzinfo=None), BASE + timedelta(hours=1))]:
        with pytest.raises(ValueError):
            backend.check_table_availability(t.id, start, end)
        with pytest.raises(ValueError):
            booking(u.id, t.id, start, end)
    east = timezone(timedelta(hours=3))
    start, end = utc_interval(BASE.astimezone(east), (BASE + timedelta(hours=1)).astimezone(east))
    assert (start, end) == (BASE, BASE + timedelta(hours=1))
    b = booking(u.id, t.id, BASE.astimezone(east), (BASE + timedelta(hours=1)).astimezone(east))
    assert (b.start_at, b.end_at) == (BASE, BASE + timedelta(hours=1))


def test_update_booking_self_conflict_and_touching(records):
    """Обновление исключает себя, запрещает конфликт и допускает касание."""
    backend, _, user, table, booking = records
    u, t1, t2 = user(), table(), table()
    own = booking(u.id, t1.id, BASE, BASE + timedelta(hours=1))
    booking(u.id, t1.id, BASE + timedelta(hours=2), BASE + timedelta(hours=3))
    booking(u.id, t2.id, BASE + timedelta(hours=1), BASE + timedelta(hours=2))
    assert backend.update_booking(own.id, u.id, t1.id, own.start_at, own.end_at) == own
    with pytest.raises(ValueError):
        backend.update_booking(own.id, u.id, t1.id, BASE + timedelta(minutes=90), BASE + timedelta(minutes=150))
    with pytest.raises(ValueError):
        backend.update_booking(own.id, u.id, t2.id, BASE + timedelta(hours=1), BASE + timedelta(hours=2))
    moved = backend.update_booking(own.id, u.id, t1.id, BASE + timedelta(hours=1), BASE + timedelta(hours=2))
    assert moved.start_at == BASE + timedelta(hours=1)
    assert moved.end_at == BASE + timedelta(hours=2)


def test_concurrent_backend_requests(records):
    """Синхронный старт двух частично пересекающихся броней даёт одну."""
    backend, _, user, table, _ = records
    u, t = user(), table()
    barrier = Barrier(2)
    intervals = ((BASE, BASE + timedelta(minutes=90)), (BASE + timedelta(minutes=60), BASE + timedelta(minutes=150)))

    def attempt(interval):
        """Попытаться создать одну из конкурирующих броней."""
        barrier.wait(timeout=10)
        try:
            return backend.create_booking(u.id, t.id, *interval)
        except ValueError:
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, intervals))
    assert sum(result is not None for result in results) == 1
    assert sum(item.table_id == t.id and item.start_at in (intervals[0][0], intervals[1][0]) for item in backend.list_bookings()) == 1


def test_concurrent_updates_to_same_table(records):
    """Синхронный перенос пересекающихся интервалов даёт одну бронь."""
    backend, _, user, table, booking = records
    u, source1, source2, target = user(), table(), table(), table()
    first = booking(u.id, source1.id, BASE, BASE + timedelta(hours=1))
    second = booking(u.id, source2.id, BASE, BASE + timedelta(hours=1))
    base = BASE + timedelta(days=1)
    intervals = ((base, base + timedelta(minutes=90)), (base + timedelta(minutes=60), base + timedelta(minutes=150)))
    barrier = Barrier(2)

    def attempt(item):
        """Попытаться перенести одну бронь на общий стол."""
        booking_id, interval = item
        barrier.wait(timeout=10)
        try:
            return backend.update_booking(booking_id, u.id, target.id, *interval)
        except ValueError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, zip((first.id, second.id), intervals)))
    assert sum(result is not None for result in results) == 1
    assert sum(item.table_id == target.id and item.start_at in (intervals[0][0], intervals[1][0]) for item in backend.list_bookings()) == 1


def test_direct_sql_overlap_constraint(records):
    """GiST запрещает частично пересекающиеся INSERT и UPDATE напрямую."""
    _, db, user, table, booking = records
    u, t = user(), table()
    booking(u.id, t.id)
    with db.transaction() as cursor:
        db.execute(cursor, "SELECT contype FROM pg_constraint WHERE conname = %s AND conrelid = 'bookings'::regclass", ("bookings_no_overlap",))
        assert cursor.fetchone()[0] == "x"
    with pytest.raises(pg8000.dbapi.DatabaseError) as insert_error:
        with db.transaction() as cursor:
            db.execute(cursor, "INSERT INTO bookings (user_id, table_id, start_at, end_at) VALUES (%s, %s, %s, %s)", (u.id, t.id, BASE + timedelta(minutes=30), BASE + timedelta(hours=2)))
    assert insert_error.value.args[0]["C"] == "23P01"
    later = booking(u.id, t.id, BASE + timedelta(hours=2), BASE + timedelta(hours=3))
    with pytest.raises(pg8000.dbapi.DatabaseError) as update_error:
        with db.transaction() as cursor:
            db.execute(cursor, "UPDATE bookings SET start_at = %s, end_at = %s WHERE id = %s", (BASE + timedelta(minutes=45), BASE + timedelta(hours=2, minutes=15), later.id))
    assert update_error.value.args[0]["C"] == "23P01"



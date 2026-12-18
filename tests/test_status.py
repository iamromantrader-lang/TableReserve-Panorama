"""Status lifecycle and availability on the isolated test database."""

from datetime import datetime, timedelta, timezone

import pytest

from models.booking import STATUS_LABELS


def test_status_lifecycle_and_rebooking(records):
    backend, _, user, make_table, _ = records
    guest = user()
    table = make_table()
    start = datetime(2097, 1, 1, 12, tzinfo=timezone.utc)
    end = start + timedelta(hours=1)
    booking = backend.create_booking(guest.id, table.id, start, end, "PENDING")
    assert backend.get_booking(booking.id).status == "PENDING"
    assert not backend.check_table_availability(table.id, start, end)
    assert backend.change_booking_status(booking.id, "CONFIRMED").status == "CONFIRMED"
    with pytest.raises(ValueError):
        backend.change_booking_status(booking.id, "PENDING")
    assert backend.change_booking_status(booking.id, "CANCELLED").status == "CANCELLED"
    assert backend.check_table_availability(table.id, start, end)
    replacement = backend.create_booking(guest.id, table.id, start, end)
    assert replacement.status == "CONFIRMED"
    with pytest.raises(ValueError):
        backend.change_booking_status(booking.id, "SEATED")
    backend.change_booking_status(replacement.id, "SEATED")
    backend.change_booking_status(replacement.id, "COMPLETED")
    assert backend.check_table_availability(table.id, end, end + timedelta(hours=1))


def test_all_statuses_have_russian_labels():
    assert set(STATUS_LABELS) == {"PENDING", "CONFIRMED", "SEATED", "COMPLETED", "CANCELLED", "NO_SHOW"}


@pytest.mark.parametrize("initial,final", (("PENDING", "NO_SHOW"), ("CONFIRMED", "NO_SHOW")))
def test_no_show_releases_exact_interval(records, initial, final):
    backend, _, user, make_table, _ = records
    guest, table = user(), make_table()
    start = datetime(2097, 2, 1, 12, tzinfo=timezone.utc)
    end = start + timedelta(hours=1)
    original = backend.create_booking(guest.id, table.id, start, end, initial)
    assert backend.change_booking_status(original.id, final).status == final
    assert backend.check_table_availability(table.id, start, end)
    assert backend.create_booking(guest.id, table.id, start, end).id != original.id


@pytest.mark.parametrize("initial,allowed,forbidden", (
    ("PENDING", ("CONFIRMED", "CANCELLED", "NO_SHOW"), ("PENDING", "SEATED", "COMPLETED")),
    ("CONFIRMED", ("SEATED", "CANCELLED", "NO_SHOW"), ("PENDING", "CONFIRMED", "COMPLETED")),
    ("SEATED", ("COMPLETED",), ("PENDING", "CONFIRMED", "SEATED", "CANCELLED", "NO_SHOW")),
))
def test_transition_matrix(records, initial, allowed, forbidden):
    backend, _, user, make_table, _ = records
    guest = user()
    start = datetime(2097, 3, 1, 12, tzinfo=timezone.utc)
    for next_status in (*allowed, *forbidden):
        table = make_table()
        booking = backend.create_booking(guest.id, table.id, start, start + timedelta(hours=1),
                                         initial if initial != "SEATED" else "CONFIRMED")
        if initial == "SEATED":
            backend.change_booking_status(booking.id, "SEATED")
        if next_status in allowed:
            backend.change_booking_status(booking.id, next_status)
        else:
            with pytest.raises(ValueError):
                backend.change_booking_status(booking.id, next_status)
            assert backend.get_booking(booking.id).status == initial
    for terminal in ("COMPLETED", "CANCELLED", "NO_SHOW"):
        table = make_table()
        booking = backend.create_booking(guest.id, table.id, start, start + timedelta(hours=1))
        if terminal == "COMPLETED":
            backend.change_booking_status(booking.id, "SEATED")
        backend.change_booking_status(booking.id, terminal)
        with pytest.raises(ValueError):
            backend.change_booking_status(booking.id, "CONFIRMED")
        with pytest.raises(ValueError):
            backend.update_booking(booking.id, guest.id, table.id, start, start + timedelta(hours=1))

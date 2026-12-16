"""Проверки валидации ввода без подключения к базе."""

import pytest
from uuid import uuid4
from datetime import datetime, timedelta, timezone

from backend import Backend

from models.user import User
from models.booking import utc_interval
from ui.formatting import local_date, local_stamp, local_time, parse_local


@pytest.mark.parametrize("email", ("a@", "@example.invalid", "a@@example.invalid", "a b@example.invalid", "a@example"))
def test_invalid_email_rejected(email):
    """Не допускать адреса, которые DB CHECK ошибочно считал допустимыми."""
    with pytest.raises(ValueError):
        User.validate_input("Гость", email)


def test_valid_email_accepted():
    """Обычный адрес остаётся допустимым."""
    User.validate_input("Гость", "guest@example.invalid")


def test_legacy_email_can_be_read_and_corrected(db):
    """Старый адрес без доменной точки не блокирует список и исправление."""
    email = f"legacy{uuid4().hex}@local"
    with db.transaction() as cursor:
        db.execute(cursor, "INSERT INTO app_users (name, email) VALUES (%s, %s) RETURNING id", ("Гость", email))
        user_id = cursor.fetchone()[0]
    try:
        backend = Backend(db)
        assert backend.get_user(user_id).email == email
        assert any(user.id == user_id for user in backend.list_users())
        corrected = backend.update_user(user_id, "Гость", f"{email}.invalid")
        assert corrected.email.endswith(".invalid")
    finally:
        with db.transaction() as cursor:
            db.execute(cursor, "DELETE FROM app_users WHERE id = %s", (user_id,))


def test_extreme_date_reports_validation_error():
    """Граничная дата не должна ронять форму OverflowError."""
    with pytest.raises(ValueError):
        parse_local("0001-01-01", "00:00")


def test_utc_conversion_boundary_reports_validation_error():
    """Дата до начала диапазона Python даёт понятную ошибку."""
    earliest = datetime(1, 1, 1, tzinfo=timezone(timedelta(hours=3)))
    with pytest.raises(ValueError, match="диапазона"):
        utc_interval(earliest, earliest + timedelta(hours=1))


@pytest.mark.parametrize("display", (local_date, local_time, local_stamp))
def test_display_boundary_reports_validation_error(display):
    """Форматирование за концом диапазона не оставляет OverflowError."""
    latest = datetime(9999, 12, 31, 23, 59, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="диапазона"):
        display(latest)


def test_transaction_uses_utc_after_database_guard(db):
    """Граничный TIMESTAMPTZ читается в UTC после проверки целевой базы."""
    with db.transaction() as cursor:
        db.execute(cursor, "SHOW TIME ZONE")
        assert cursor.fetchone()[0] == "UTC"
        db.execute(cursor, "SELECT %s::timestamptz", (datetime(9999, 12, 31, 22, tzinfo=timezone.utc),))
        value = cursor.fetchone()[0]
        assert isinstance(value, datetime)
        assert value.year == 9999

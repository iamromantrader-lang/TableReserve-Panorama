"""Проверки Backend только на table_reserve_test."""

from datetime import datetime, timedelta, timezone
import logging
from uuid import uuid4

import pg8000.dbapi
import pytest

UTC = timezone.utc
BASE = datetime(2098, 6, 1, 12, tzinfo=UTC)


def test_user_crud(records):
    """Проверить полный цикл создания, чтения, изменения и удаления User."""
    backend, _, user, _, _ = records
    created = user()
    assert backend.get_user(created.id) == created
    assert created in backend.list_users()
    updated = backend.update_user(created.id, "New Name", created.email)
    assert updated.name == "New Name"
    assert backend.delete_user(created.id)
    assert backend.get_user(created.id) is None
    assert backend.update_user(created.id, "Other", created.email) is None
    assert not backend.delete_user(created.id)


def test_table_crud(records):
    """Проверить полный цикл создания, чтения, изменения и удаления Table."""
    backend, _, _, table, _ = records
    created = table()
    assert backend.get_table(created.id) == created
    assert created in backend.list_tables()
    updated = backend.update_table(created.id, created.number, 6)
    assert updated.capacity == 6
    assert backend.delete_table(created.id)
    assert backend.get_table(created.id) is None
    assert backend.update_table(created.id, created.number, 2) is None
    assert not backend.delete_table(created.id)


def test_booking_crud(records):
    """Проверить полный цикл создания, чтения, изменения и удаления Booking."""
    backend, _, user, table, booking = records
    u, t = user(), table()
    created = booking(u.id, t.id)
    assert backend.get_booking(created.id) == created
    assert created in backend.list_bookings()
    updated = backend.update_booking(created.id, u.id, t.id, BASE, BASE + timedelta(hours=2))
    assert updated.end_at == BASE + timedelta(hours=2)
    assert backend.delete_booking(created.id)
    assert backend.get_booking(created.id) is None
    assert backend.update_booking(created.id, u.id, t.id, BASE, BASE + timedelta(hours=1)) is None
    assert not backend.delete_booking(created.id)


def test_booking_write_rejects_zero_and_full_day(records):
    backend, _, user, table, booking = records
    u, t = user(), table()
    for end in (BASE, BASE + timedelta(days=1)):
        with pytest.raises(ValueError):
            backend.create_booking(u.id, t.id, BASE, end)
    created = booking(u.id, t.id)
    for end in (BASE, BASE + timedelta(days=1)):
        with pytest.raises(ValueError):
            backend.update_booking(created.id, u.id, t.id, BASE, end)
        assert backend.get_booking(created.id) == created


def test_get_all_bookings_matches_list(records):
    """Публичный метод задания возвращает тот же список бронирований."""
    backend, _, user, table, booking = records
    u, t = user(), table()
    own = booking(u.id, t.id)
    assert own in backend.get_all_bookings()
    assert backend.get_all_bookings() == backend.list_bookings()


def test_transaction_rollback(records):
    """Исключение внутри транзакции откатывает вставку."""
    _, db, _, _, _ = records
    email = f"rollback{uuid4().hex}@example.invalid"
    with pytest.raises(RuntimeError):
        with db.transaction() as cursor:
            db.execute(cursor, "INSERT INTO app_users (name, email) VALUES (%s, %s)", ("Rollback", email))
            raise RuntimeError("force rollback")
    with db.transaction() as cursor:
        db.execute(cursor, "SELECT count(*) FROM app_users WHERE email = %s", (email,))
        assert cursor.fetchone()[0] == 0


def test_fk_check_unique_constraints(records):
    """Проверить ограничения FK, CHECK и UNIQUE на реальной базе."""
    backend, db, user, table, booking = records
    u, t = user(), table()
    b = booking(u.id, t.id)
    with pytest.raises(pg8000.dbapi.DatabaseError):
        backend.delete_user(u.id)
    with pytest.raises(pg8000.dbapi.DatabaseError):
        backend.delete_table(t.id)
    with pytest.raises(pg8000.dbapi.DatabaseError):
        backend.create_user("Duplicate", u.email)
    with pytest.raises(pg8000.dbapi.DatabaseError):
        backend.create_table(t.number, 2)
    for sql, params in [
        ("INSERT INTO app_users (name, email) VALUES (%s, %s)", (" ", f"bad{uuid4().hex}@example.invalid")),
        ("INSERT INTO restaurant_tables (number, capacity) VALUES (%s, %s)", (0, 1)),
        ("INSERT INTO bookings (user_id, table_id, start_at, end_at) VALUES (%s, %s, %s, %s)", (u.id, t.id, BASE, BASE)),
        ("INSERT INTO bookings (user_id, table_id, start_at, end_at) VALUES (%s, %s, %s, %s)", (999999999999, t.id, BASE + timedelta(days=1), BASE + timedelta(days=1, hours=1))),
    ]:
        with pytest.raises(pg8000.dbapi.DatabaseError):
            with db.transaction() as cursor:
                db.execute(cursor, sql, params)
    assert backend.get_booking(b.id) == b


def test_parameterized_sql_injection(records):
    """SQL подобный текст остаётся данными и не удаляет таблицу."""
    backend, db, _, _, _ = records
    payload = "Robert'); DROP TABLE app_users; --"
    email = f"inject{uuid4().hex}@example.invalid"
    try:
        created = backend.create_user(payload, email)
        with db.transaction() as cursor:
            db.execute(cursor, "SELECT name FROM app_users WHERE id = %s", (created.id,))
            assert cursor.fetchone()[0] == payload
            db.execute(cursor, "SELECT to_regclass('public.app_users')")
            assert cursor.fetchone()[0] is not None
    finally:
        # Уникальный адрес принадлежит только этому тесту, даже если проверка упала до учёта ID.
        with db.transaction() as cursor:
            db.execute(cursor, "DELETE FROM app_users WHERE email = %s", (email,))


def test_sql_logs_hide_values(records, caplog):
    """Журнал SQL не раскрывает имя, email, пароль и значения параметров."""
    backend, db, user, _, _ = records
    name = f"LogProbe{uuid4().hex}"
    caplog.clear()
    with caplog.at_level(logging.DEBUG):
        created = user(name)
        backend.get_user(created.id)
        with db.transaction() as cursor:
            db.execute(cursor, "SELECT %s", (f"PrivateParam{uuid4().hex}",))
    messages = [(record.name, record.getMessage()) for record in caplog.records]
    assert ("backend", "Backend.create_user") in messages
    assert ("backend", "Backend.get_user") in messages
    assert any(source == "postgres_driver" and message.startswith("SQL template: INSERT INTO app_users") and "%s" in message for source, message in messages)
    assert any(source == "postgres_driver" and message.startswith("SQL template: SELECT %s") for source, message in messages)
    logged = caplog.text
    for label, marker in (("name", name), ("email", created.email), ("password", db.config.password), ("parameter", "PrivateParam")):
        if marker and marker in logged:
            pytest.fail(f"{label} leaked to SQL logs")

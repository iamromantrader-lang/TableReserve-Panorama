"""Интеграционные проверки только для базы table_reserve_test."""

from datetime import datetime, timedelta, timezone
from threading import Lock
from uuid import uuid4

import pytest

from backend import Backend
from postgres_driver import Database, DatabaseConfig
from schema import initialize_schema


UTC = timezone.utc
BASE = datetime(2098, 6, 1, 12, tzinfo=UTC)


@pytest.fixture(scope="session")
def db():
    """Открыть только защищённое подключение к тестовой базе."""
    config = DatabaseConfig.from_env(name="table_reserve_test")
    assert config.name == "table_reserve_test"
    assert config.port == 5433
    database = Database(config, expected_database="table_reserve_test")
    # Database.transaction sends SELECT current_database() as its first query.
    with database.transaction() as cursor:
        database.execute(cursor, "SELECT current_database()")
        assert cursor.fetchone()[0] == "table_reserve_test"
    initialize_schema(database)
    return database


@pytest.fixture
def records(db):
    """Создать уникальные записи и удалить только их после теста."""
    token = uuid4().hex
    user_ids = []
    table_ids = []
    booking_ids = set()
    booking_lock = Lock()

    class TrackedBackend(Backend):
        """Учесть ID каждой успешно созданной тестом брони, включая вызовы из потоков."""

        def create_booking(self, user_id, table_id, start_at, end_at, status="CONFIRMED"):
            """Записать только ID брони, которую действительно создал этот Backend."""
            result = super().create_booking(user_id, table_id, start_at, end_at, status)
            with booking_lock:
                booking_ids.add(result.id)
            return result

    backend = TrackedBackend(db)
    counter = 0

    def user(name="Test User"):
        """Создать пользователя текущего теста."""
        nonlocal counter
        counter += 1
        result = backend.create_user(name, f"tr{token}{counter}@example.invalid")
        user_ids.append(result.id)
        return result

    def table():
        """Создать стол текущего теста."""
        nonlocal counter
        counter += 1
        number = 1_000_000_000 + int(token[:6], 16) * 10 + counter
        result = backend.create_table(number, 4)
        table_ids.append(result.id)
        return result

    def booking(user_id, table_id, start=BASE, end=BASE + timedelta(hours=1)):
        """Создать бронь текущего теста."""
        result = backend.create_booking(user_id, table_id, start, end)
        return result

    yield backend, db, user, table, booking

    # Remove only rows created by this fixture; never touch seed or other data.
    with db.transaction() as cursor:
        for booking_id in booking_ids:
            db.execute(cursor, "DELETE FROM bookings WHERE id = %s", (booking_id,))
        for user_id in user_ids:
            db.execute(cursor, "DELETE FROM app_users WHERE id = %s", (user_id,))
        for table_id in table_ids:
            db.execute(cursor, "DELETE FROM restaurant_tables WHERE id = %s", (table_id,))



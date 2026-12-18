"""Migration safety checks; database fixture points only at the isolated test DB."""

from unittest.mock import Mock
from contextlib import contextmanager
from uuid import uuid4

import pytest

from migrate_status import VERSION, migrate_status
from postgres_driver import Database, DatabaseConfig
from schema import initialize_schema


@pytest.fixture
def legacy_db(db):
    """Build and remove a private Stage 8 schema inside the guarded test database."""
    schema_name = "stage9_" + uuid4().hex
    assert schema_name.startswith("stage9_") and schema_name.isascii() and schema_name.replace("_", "").isalnum()
    with db.transaction() as cursor:
        db.execute(cursor, f'CREATE SCHEMA "{schema_name}"')

    class ScopedDatabase(Database):
        @contextmanager
        def transaction(self):
            with super().transaction() as cursor:
                self.execute(cursor, "SELECT set_config('search_path', %s, true)", (schema_name + ", public",))
                yield cursor

    scoped = ScopedDatabase(db.config, expected_database="table_reserve_test")
    try:
        with scoped.transaction() as cursor:
            scoped.execute(cursor, """CREATE TABLE app_users (
                id BIGINT PRIMARY KEY, name VARCHAR(200) NOT NULL CHECK (length(trim(name)) > 0),
                email VARCHAR(320) NOT NULL UNIQUE CHECK (position('@' in email) > 1))""")
            scoped.execute(cursor, """CREATE TABLE restaurant_tables (
                id BIGINT PRIMARY KEY, number INTEGER NOT NULL UNIQUE CHECK (number > 0),
                capacity INTEGER NOT NULL CHECK (capacity > 0))""")
            scoped.execute(cursor, """CREATE TABLE bookings (
                id BIGINT PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
                table_id BIGINT NOT NULL REFERENCES restaurant_tables(id) ON DELETE RESTRICT,
                start_at TIMESTAMPTZ NOT NULL, end_at TIMESTAMPTZ NOT NULL,
                CONSTRAINT bookings_valid_interval CHECK (start_at < end_at),
                CONSTRAINT bookings_exact_unique UNIQUE (table_id, start_at, end_at),
                CONSTRAINT bookings_no_overlap EXCLUDE USING gist
                    (table_id WITH =, tstzrange(start_at, end_at, '[)') WITH &&)
            )""")
            scoped.execute(cursor, "INSERT INTO app_users VALUES (11, 'Legacy', 'legacy@example.invalid')")
            scoped.execute(cursor, "INSERT INTO restaurant_tables VALUES (22, 222, 4)")
            scoped.execute(cursor, "INSERT INTO bookings VALUES (33, 11, 22, '2099-01-01 12:00+00', '2099-01-01 13:00+00')")
        yield scoped
    finally:
        with db.transaction() as cursor:
            db.execute(cursor, f'DROP SCHEMA "{schema_name}" CASCADE')


def test_legacy_rows_preserved_and_repeat_booking_enabled(legacy_db):
    assert migrate_status(legacy_db) is True
    assert migrate_status(legacy_db) is False
    with legacy_db.transaction() as cursor:
        legacy_db.execute(cursor, "SELECT id, user_id, table_id, status FROM bookings")
        assert tuple(map(tuple, cursor.fetchall())) == ((33, 11, 22, "CONFIRMED"),)
        legacy_db.execute(cursor, "UPDATE bookings SET status = 'CANCELLED' WHERE id = 33")
        legacy_db.execute(cursor, "INSERT INTO bookings VALUES (34, 11, 22, '2099-01-01 12:00+00', '2099-01-01 13:00+00', 'CONFIRMED')")
        legacy_db.execute(cursor, "SELECT count(*) FROM bookings")
        assert cursor.fetchone()[0] == 2


def test_legacy_migration_failure_rolls_back(legacy_db):
    import migrate_status as module
    original = legacy_db.execute
    def fail_after_column(cursor, sql, params=()):
        if "ADD CONSTRAINT bookings_status_check" in sql:
            raise RuntimeError("injected migration failure")
        return original(cursor, sql, params)
    legacy_db.execute = fail_after_column
    with pytest.raises(RuntimeError, match="injected migration failure"):
        migrate_status(legacy_db)
    legacy_db.execute = original
    with legacy_db.transaction() as cursor:
        legacy_db.execute(cursor, "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'bookings' AND column_name = 'status'")
        assert cursor.fetchone() is None
        legacy_db.execute(cursor, "SELECT count(*) FROM bookings")
        assert cursor.fetchone()[0] == 1


def test_migration_idempotent_on_fresh_schema(db):
    assert migrate_status(db) is False
    assert migrate_status(db) is False
    with db.transaction() as cursor:
        db.execute(cursor, "SELECT count(*) FROM schema_migrations WHERE version = %s", (VERSION,))
        assert cursor.fetchone()[0] == 1


@pytest.mark.parametrize("damage", ("lowercase", "default", "unique"))
def test_schema_rejects_damaged_status_catalog(legacy_db, damage):
    """Проверить ограничения в изолированной схеме тестовой базы."""
    assert migrate_status(legacy_db) is True
    with legacy_db.transaction() as cursor:
        if damage == "lowercase":
            legacy_db.execute(cursor, "ALTER TABLE bookings DROP CONSTRAINT bookings_status_check")
            legacy_db.execute(cursor, "UPDATE bookings SET status = 'confirmed'")
            legacy_db.execute(cursor, """ALTER TABLE bookings ADD CONSTRAINT bookings_status_check
                CHECK (status IN ('pending', 'confirmed', 'seated', 'completed', 'cancelled', 'no_show'))""")
        elif damage == "default":
            legacy_db.execute(cursor, "ALTER TABLE bookings ALTER COLUMN status SET DEFAULT 'PENDING'")
        else:
            legacy_db.execute(cursor, "ALTER TABLE bookings ADD CONSTRAINT renamed_legacy_unique UNIQUE (table_id, start_at, end_at)")
    with pytest.raises(RuntimeError):
        initialize_schema(legacy_db)


def test_production_migration_requires_explicit_gate():
    config = DatabaseConfig("127.0.0.1", 5433, "table_reserve", "unused", "unused")
    database = Database(config, expected_database="table_reserve")
    database.transaction = Mock(side_effect=AssertionError("must not connect"))
    with pytest.raises(RuntimeError, match="authorization"):
        migrate_status(database)
    database.transaction.assert_not_called()


def test_migration_rejects_wrong_port_before_connection():
    config = DatabaseConfig("127.0.0.1", 5432, "table_reserve_test", "unused", "unused")
    database = Database(config, expected_database="table_reserve_test")
    database.transaction = Mock(side_effect=AssertionError("must not connect"))
    with pytest.raises(RuntimeError, match="port 5433"):
        migrate_status(database)
    database.transaction.assert_not_called()

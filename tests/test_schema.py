"""Проверки Backend только на table_reserve_test."""

from contextlib import contextmanager, nullcontext
from unittest.mock import Mock

import pg8000.dbapi
import pytest
import app

from schema import _validate_core_constraints, initialize_schema, seed_data


def test_prepare_rolls_back_schema_when_seed_fails(monkeypatch):
    """DDL и первый seed используют один курсор и откатываются вместе."""
    cursor = Mock()
    cursor.fetchone.side_effect = [("table_reserve_test",), (None, None, None)]
    database = Mock()
    database.config.name = "table_reserve_test"
    database.config.port = 5433
    database.expected_database = "table_reserve_test"
    state = {"committed": False, "rolled_back": False}

    @contextmanager
    def transaction():
        """Отметить ветку commit или rollback управляющей транзакции."""
        try:
            yield cursor
            state["committed"] = True
        except Exception:
            state["rolled_back"] = True
            raise

    database.transaction.side_effect = transaction
    monkeypatch.setattr(app, "initialize_schema", lambda db, *, cursor: None)

    def fail_seed(db, *, cursor):
        """Сымитировать ошибку заполнения после DDL на том же курсоре."""
        assert db is database
        assert cursor is cursor_used
        raise RuntimeError("seed failed")

    cursor_used = cursor
    monkeypatch.setattr(app, "seed_data", fail_seed)
    with pytest.raises(RuntimeError, match="seed failed"):
        app.prepare_database(database)
    assert state == {"committed": False, "rolled_back": True}
    assert database.transaction.call_count == 1


def test_schema_idempotence(db):
    """Повторное создание схемы оставляет три основные таблицы."""
    first = initialize_schema(db)
    second = initialize_schema(db)
    assert first == second
    with db.transaction() as cursor:
        db.execute(cursor, "SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tablename IN ('app_users', 'restaurant_tables', 'bookings')")
        assert cursor.fetchone()[0] == 3
        db.execute(cursor, "SELECT contype, pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = %s AND conrelid = 'bookings'::regclass", ("bookings_no_overlap",))
        row = cursor.fetchone()
        assert row is not None, "GiST exclusion constraint is required"
        kind, definition = row
        assert kind == "x"
        definition = definition.lower()
        assert all(fragment in definition for fragment in ("using gist", "table_id with =", "tstzrange", "with &&", "[)"))


def test_existing_core_constraints_are_accepted(db):
    """Каталог действующей тестовой схемы проходит проверку без ложного отказа."""
    with db.transaction() as cursor:
        _validate_core_constraints(db, cursor)


@pytest.mark.parametrize("mutation", ("weak_capacity", "weak_interval", "missing_pk"))
def test_schema_rejects_catalog_mutation(db, mutation):
    """Изменить ровно одно свойство реального каталога после успешного контроля."""
    with db.transaction() as cursor:
        _validate_core_constraints(db, cursor)

        class MutatedCursor:
            """Передать действующие строки PostgreSQL, изменив одно ограничение."""

            def __init__(self):
                self.reads = 0

            def execute(self, sql, params=()):
                """Выполнить каталоговый запрос тем же подключением."""
                cursor.execute(sql, params)

            def fetchall(self):
                """Подменить только первую выдачу ограничений."""
                rows = [list(row) for row in cursor.fetchall()]
                self.reads += 1
                if self.reads == 1:
                    if mutation == "missing_pk":
                        rows = [row for row in rows if not (row[0] == "app_users" and row[1] == "p")]
                    else:
                        target = "capacity > 0" if mutation == "weak_capacity" else "start_at < end_at"
                        replacement = "CHECK (((capacity > 0) OR (capacity = 0)))" if mutation == "weak_capacity" else "CHECK (((start_at < end_at) OR (start_at = end_at)))"
                        found = False
                        for row in rows:
                            if row[1] == "c" and target in row[2]:
                                row[2] = replacement
                                found = True
                                break
                        assert found
                return rows

        with pytest.raises(RuntimeError, match="ограничений"):
            _validate_core_constraints(db, MutatedCursor())


def test_schema_rejects_constraint_installation_error():
    """Ошибка установки GiST не должна превращаться в успешную схему."""
    cursor = Mock()
    cursor.fetchone.return_value = None
    database = Mock()
    database.transaction.return_value = nullcontext(cursor)

    def execute(_cursor, sql, _params=()):
        """Сымитировать отказ PostgreSQL при создании расширения."""
        if "CREATE EXTENSION" in sql:
            raise pg8000.dbapi.DatabaseError({"C": "42501"})

    database.execute.side_effect = execute
    with pytest.raises((RuntimeError, pg8000.dbapi.DatabaseError)):
        initialize_schema(database)


def test_schema_rejects_same_named_check_constraint():
    """Одноимённый CHECK не должен считаться GiST exclusion constraint."""
    cursor = Mock()
    cursor.fetchone.return_value = ("c", True, "CHECK (true)", None, None, None)
    database = Mock()
    database.transaction.return_value = nullcontext(cursor)
    with pytest.raises((RuntimeError, pg8000.dbapi.DatabaseError)):
        initialize_schema(database)


def test_seed_idempotence_from_empty_test_schema(db):
    """Два вызова seed на пустых временных таблицах дают один набор."""
    with db.transaction() as cursor:
        db.execute(cursor, "CREATE TEMP TABLE app_users (id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE) ON COMMIT DROP")
        db.execute(cursor, "CREATE TEMP TABLE restaurant_tables (id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY, number INTEGER NOT NULL UNIQUE, capacity INTEGER NOT NULL) ON COMMIT DROP")
        db.execute(cursor, "CREATE TEMP TABLE bookings (id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES app_users(id), table_id BIGINT NOT NULL REFERENCES restaurant_tables(id), start_at TIMESTAMPTZ NOT NULL, end_at TIMESTAMPTZ NOT NULL) ON COMMIT DROP")
        proxy = Mock()
        proxy.transaction.return_value = nullcontext(cursor)
        proxy.execute.side_effect = db.execute

        def counts():
            """Посчитать записи только во временных таблицах подключения."""
            result = []
            for name in ("app_users", "restaurant_tables", "bookings"):
                db.execute(cursor, f"SELECT count(*) FROM {name}")
                result.append(cursor.fetchone()[0])
            return tuple(result)

        assert counts() == (0, 0, 0)
        seed_data(proxy)
        assert counts() == (3, 3, 2)
        seed_data(proxy)
        assert counts() == (3, 3, 2)



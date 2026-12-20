"""Операции CRUD и проверка доступности столов без графического интерфейса."""

import logging
from datetime import datetime, timedelta

from models.booking import Booking, BLOCKING_STATUSES, STATUS_TRANSITIONS, utc_interval
from models.table import Table
from models.user import User
from postgres_driver import Database


LOGGER = logging.getLogger(__name__)


def _user(row: tuple) -> User:
    """Преобразовать строку БД в пользователя."""
    return User(*row)


def _table(row: tuple) -> Table:
    """Преобразовать строку БД в стол."""
    return Table(*row)


def _booking(row: tuple) -> Booking:
    """Преобразовать строку БД в бронирование."""
    return Booking(*row)


class Backend:
    """Предоставляет CRUD для пользователей, столов и бронирований."""

    def __init__(self, database: Database) -> None:
        """Сохранить слой транзакций."""
        LOGGER.info("Backend.__init__")
        self.db = database

    def create_user(self, name: str, email: str) -> User:
        """Создать пользователя; email должен быть уникальным."""
        LOGGER.info("Backend.create_user")
        User.validate_input(name, email)
        with self.db.transaction() as cursor:
            self.db.execute(cursor, "INSERT INTO app_users (name, email) VALUES (%s, %s) RETURNING id, name, email", (name.strip(), email.strip()))
            return _user(cursor.fetchone())

    def get_user(self, user_id: int) -> User | None:
        """Вернуть пользователя по id или None."""
        LOGGER.info("Backend.get_user")
        with self.db.transaction() as cursor:
            self.db.execute(cursor, "SELECT id, name, email FROM app_users WHERE id = %s", (user_id,))
            row = cursor.fetchone()
            return _user(row) if row else None

    def list_users(self) -> list[User]:
        """Вернуть пользователей по возрастанию id."""
        LOGGER.info("Backend.list_users")
        with self.db.transaction() as cursor:
            self.db.execute(cursor, "SELECT id, name, email FROM app_users ORDER BY id")
            return [_user(row) for row in cursor.fetchall()]

    def update_user(self, user_id: int, name: str, email: str) -> User | None:
        """Обновить пользователя или вернуть None, если его нет."""
        LOGGER.info("Backend.update_user")
        User.validate_input(name, email)
        with self.db.transaction() as cursor:
            self.db.execute(cursor, "UPDATE app_users SET name = %s, email = %s WHERE id = %s RETURNING id, name, email", (name.strip(), email.strip(), user_id))
            row = cursor.fetchone()
            return _user(row) if row else None

    def delete_user(self, user_id: int) -> bool:
        """Удалить пользователя; FK запрещает удаление с бронированиями."""
        LOGGER.info("Backend.delete_user")
        with self.db.transaction() as cursor:
            self.db.execute(cursor, "DELETE FROM app_users WHERE id = %s", (user_id,))
            return cursor.rowcount > 0

    def create_table(self, number: int, capacity: int) -> Table:
        """Создать стол с уникальным положительным номером."""
        LOGGER.info("Backend.create_table")
        Table(1, number, capacity)
        with self.db.transaction() as cursor:
            self.db.execute(cursor, "INSERT INTO restaurant_tables (number, capacity) VALUES (%s, %s) RETURNING id, number, capacity", (number, capacity))
            return _table(cursor.fetchone())

    def get_table(self, table_id: int) -> Table | None:
        """Вернуть стол по id или None."""
        LOGGER.info("Backend.get_table")
        with self.db.transaction() as cursor:
            self.db.execute(cursor, "SELECT id, number, capacity FROM restaurant_tables WHERE id = %s", (table_id,))
            row = cursor.fetchone()
            return _table(row) if row else None

    def list_tables(self) -> list[Table]:
        """Вернуть столы по возрастанию номера."""
        LOGGER.info("Backend.list_tables")
        with self.db.transaction() as cursor:
            self.db.execute(cursor, "SELECT id, number, capacity FROM restaurant_tables ORDER BY number")
            return [_table(row) for row in cursor.fetchall()]

    def update_table(self, table_id: int, number: int, capacity: int) -> Table | None:
        """Изменить номер и вместимость существующего стола."""
        LOGGER.info("Backend.update_table")
        Table(1, number, capacity)
        with self.db.transaction() as cursor:
            self.db.execute(cursor, "UPDATE restaurant_tables SET number = %s, capacity = %s WHERE id = %s RETURNING id, number, capacity", (number, capacity, table_id))
            row = cursor.fetchone()
            return _table(row) if row else None

    def delete_table(self, table_id: int) -> bool:
        """Удалить стол; FK запрещает удаление с бронированиями."""
        LOGGER.info("Backend.delete_table")
        with self.db.transaction() as cursor:
            self.db.execute(cursor, "DELETE FROM restaurant_tables WHERE id = %s", (table_id,))
            return cursor.rowcount > 0

    def _available(self, cursor, table_id: int, start_at: datetime, end_at: datetime, exclude_booking_id: int | None = None) -> bool:
        """Проверить пересечение интервалов в текущей транзакции."""
        LOGGER.info("Backend._available")
        sql = "SELECT id FROM bookings WHERE table_id = %s AND status IN ('PENDING', 'CONFIRMED', 'SEATED') AND start_at < %s AND end_at > %s"
        params: tuple = (table_id, end_at, start_at)
        if exclude_booking_id is not None:
            sql += " AND id <> %s"
            params += (exclude_booking_id,)
        sql += " LIMIT 1"
        self.db.execute(cursor, sql, params)
        return cursor.fetchone() is None

    def check_table_availability(self, table_id: int, start_at: datetime, end_at: datetime, *, exclude_booking_id: int | None = None) -> bool:
        """Проверить [start, end); результат может устареть до записи."""
        LOGGER.info("Backend.check_table_availability")
        start, end = utc_interval(start_at, end_at)
        with self.db.transaction() as cursor:
            self.db.execute(cursor, "SELECT id FROM restaurant_tables WHERE id = %s", (table_id,))
            if cursor.fetchone() is None:
                raise ValueError("Стол не найден")
            return self._available(cursor, table_id, start, end, exclude_booking_id)

    def create_booking(self, user_id: int, table_id: int, start_at: datetime, end_at: datetime, status: str = "CONFIRMED") -> Booking:
        """Под блокировкой стола создать бронирование без пересечения."""
        LOGGER.info("Backend.create_booking")
        start, end = utc_interval(start_at, end_at)
        if end - start >= timedelta(days=1):
            raise ValueError("Длительность брони должна быть меньше 24 часов")
        if status not in ("PENDING", "CONFIRMED"):
            raise ValueError("Новая бронь может ожидать подтверждения или быть подтверждена")
        with self.db.transaction() as cursor:
            self.db.execute(cursor, "SELECT id FROM restaurant_tables WHERE id = %s FOR UPDATE", (table_id,))
            if cursor.fetchone() is None:
                raise ValueError("Стол не найден")
            if not self._available(cursor, table_id, start, end):
                raise ValueError("Стол занят в указанное время")
            self.db.execute(cursor, "INSERT INTO bookings (user_id, table_id, start_at, end_at, status) VALUES (%s, %s, %s, %s, %s) RETURNING id, user_id, table_id, start_at, end_at, status", (user_id, table_id, start, end, status))
            return _booking(cursor.fetchone())

    def get_booking(self, booking_id: int) -> Booking | None:
        """Вернуть бронирование по id или None."""
        LOGGER.info("Backend.get_booking")
        with self.db.transaction() as cursor:
            self.db.execute(cursor, "SELECT id, user_id, table_id, start_at, end_at, status FROM bookings WHERE id = %s", (booking_id,))
            row = cursor.fetchone()
            return _booking(row) if row else None

    def list_bookings(self) -> list[Booking]:
        """Вернуть бронирования по времени начала и id."""
        LOGGER.info("Backend.list_bookings")
        with self.db.transaction() as cursor:
            self.db.execute(cursor, "SELECT id, user_id, table_id, start_at, end_at, status FROM bookings ORDER BY start_at, id")
            return [_booking(row) for row in cursor.fetchall()]

    def get_all_bookings(self) -> list[Booking]:
        """Вернуть все бронирования через существующий метод списка."""
        LOGGER.info("Backend.get_all_bookings")
        return self.list_bookings()

    def update_booking(self, booking_id: int, user_id: int, table_id: int, start_at: datetime, end_at: datetime) -> Booking | None:
        """Изменить бронь, исключив саму бронь при проверке пересечений."""
        LOGGER.info("Backend.update_booking")
        start, end = utc_interval(start_at, end_at)
        if end - start >= timedelta(days=1):
            raise ValueError("Длительность брони должна быть меньше 24 часов")
        with self.db.transaction() as cursor:
            self.db.execute(cursor, "SELECT status FROM bookings WHERE id = %s FOR UPDATE", (booking_id,))
            row = cursor.fetchone()
            if row is None:
                return None
            if row[0] not in BLOCKING_STATUSES:
                raise ValueError("Нельзя изменить завершённую или отменённую бронь")
            self.db.execute(cursor, "SELECT id FROM restaurant_tables WHERE id = %s FOR UPDATE", (table_id,))
            if cursor.fetchone() is None:
                raise ValueError("Стол не найден")
            if not self._available(cursor, table_id, start, end, booking_id):
                raise ValueError("Стол занят в указанное время")
            self.db.execute(cursor, "UPDATE bookings SET user_id = %s, table_id = %s, start_at = %s, end_at = %s WHERE id = %s RETURNING id, user_id, table_id, start_at, end_at, status", (user_id, table_id, start, end, booking_id))
            return _booking(cursor.fetchone())

    def change_booking_status(self, booking_id: int, status: str) -> Booking | None:
        """Сменить статус брони только по разрешённому переходу."""
        LOGGER.info("Backend.change_booking_status")
        if status not in STATUS_TRANSITIONS:
            raise ValueError("Недопустимый статус бронирования")
        with self.db.transaction() as cursor:
            self.db.execute(cursor, "SELECT table_id, status FROM bookings WHERE id = %s FOR UPDATE", (booking_id,))
            row = cursor.fetchone()
            if row is None:
                return None
            table_id, current = row
            if status not in STATUS_TRANSITIONS[current]:
                raise ValueError("Недопустимый переход статуса бронирования")
            self.db.execute(cursor, "SELECT id FROM restaurant_tables WHERE id = %s FOR UPDATE", (table_id,))
            self.db.execute(cursor, "UPDATE bookings SET status = %s WHERE id = %s RETURNING id, user_id, table_id, start_at, end_at, status", (status, booking_id))
            return _booking(cursor.fetchone())

    def delete_booking(self, booking_id: int) -> bool:
        """Удалить бронирование по id."""
        LOGGER.info("Backend.delete_booking")
        with self.db.transaction() as cursor:
            self.db.execute(cursor, "DELETE FROM bookings WHERE id = %s", (booking_id,))
            return cursor.rowcount > 0

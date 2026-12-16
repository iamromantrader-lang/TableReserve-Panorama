"""Подключение к PostgreSQL, транзакции и безопасный журнал SQL."""

import logging
import os
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator, Sequence

import pg8000.dbapi
from dotenv import load_dotenv


LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DatabaseConfig:
    """Настройки подключения без вывода пароля в журнал."""

    host: str
    port: int
    name: str
    user: str
    password: str = field(repr=False)

    @classmethod
    def from_env(cls, *, name: str | None = None) -> "DatabaseConfig":
        """Прочитать локальный .env и переменные окружения."""
        LOGGER.info("DatabaseConfig.from_env")
        load_dotenv(Path(__file__).with_name(".env"), override=False)
        return cls(
            host=os.getenv("DB_HOST", "127.0.0.1"),
            port=int(os.getenv("DB_PORT", "5433")),
            name=name or os.getenv("DB_NAME", "table_reserve"),
            user=os.getenv("DB_USER", "table_reserve_app"),
            password=os.getenv("DB_PASSWORD", ""),
        )


class Database:
    """Выдаёт курсор в транзакции и закрывает соединение после неё."""

    def __init__(self, config: DatabaseConfig, *, expected_database: str | None = None) -> None:
        """Сохранить настройки и необязательную защиту имени базы."""
        LOGGER.info("Database.__init__")
        self.config = config
        self.expected_database = expected_database

    @contextmanager
    def transaction(self) -> Iterator[pg8000.dbapi.Cursor]:
        """Выполнить блок атомарно с commit либо rollback."""
        LOGGER.info("Database.transaction")
        connection = pg8000.dbapi.connect(
            host=self.config.host,
            port=self.config.port,
            database=self.config.name,
            user=self.config.user,
            password=self.config.password,
            timeout=10,
        )
        try:
            cursor = connection.cursor()
            try:
                if self.expected_database is not None:
                    self.execute(cursor, "SELECT current_database()")
                    actual = cursor.fetchone()[0]
                    if actual != self.expected_database:
                        raise RuntimeError("Подключение открыто не к ожидаемой базе")
                # UTC сохраняет крайние TIMESTAMPTZ в диапазоне Python datetime.
                self.execute(cursor, "SET LOCAL TIME ZONE 'UTC'")
                yield cursor
                connection.commit()
            except BaseException:
                connection.rollback()
                raise
            finally:
                cursor.close()
        finally:
            connection.close()

    @staticmethod
    def execute(cursor: pg8000.dbapi.Cursor, sql: str, params: Sequence[object] = ()) -> None:
        """Выполнить SQL с привязкой параметров, журналируя лишь шаблон."""
        LOGGER.debug("SQL template: %s", " ".join(sql.split()))
        cursor.execute(sql, tuple(params))

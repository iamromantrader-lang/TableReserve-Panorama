"""Единая точка входа приложения и контролируемая подготовка схемы."""

import logging
import tkinter as tk

from postgres_driver import Database, DatabaseConfig
from schema import initialize_schema, seed_data
from ui.shell import Application


LOGGER = logging.getLogger(__name__)


def prepare_database(database: Database) -> bool:
    """Проверить целевую базу и создать seed только при первой схеме."""
    LOGGER.info("app.prepare_database")
    if database.config.port != 5433:
        raise RuntimeError("Приложение ожидает PostgreSQL на порту 5433")
    if database.expected_database not in {"table_reserve", "table_reserve_test"}:
        raise RuntimeError("Не задана защита имени базы")
    if database.config.name != database.expected_database:
        raise RuntimeError("Настройка базы не совпадает с ожидаемым именем")
    with database.transaction() as cursor:
        database.execute(cursor, "SELECT current_database()")
        if cursor.fetchone()[0] != database.expected_database:
            raise RuntimeError("Подключение открыто не к ожидаемой базе")
        database.execute(cursor, """
            SELECT to_regclass('app_users'), to_regclass('restaurant_tables'),
                   to_regclass('bookings')
        """)
        first_schema = all(item is None for item in cursor.fetchone())
        initialize_schema(database, cursor=cursor)
        if first_schema:
            seed_data(database, cursor=cursor)
    return first_schema


def main() -> None:
    """Создать окно; подключение и подготовку БД выполнить в фоне."""
    LOGGER.info("app.main")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    logging.getLogger("postgres_driver").setLevel(logging.DEBUG)
    config = DatabaseConfig.from_env()
    if config.name != "table_reserve" or config.port != 5433:
        raise RuntimeError("Точка входа ожидает table_reserve на порту 5433")
    database = Database(config, expected_database="table_reserve")
    root = tk.Tk()
    Application(root, database, prepare_database)
    root.mainloop()


if __name__ == "__main__":
    main()

"""Главная панель с числами, последними бронями и быстрыми действиями."""

import logging
import tkinter as tk
from tkinter import ttk

from ui import components, theme
from ui.formatting import display_stamp, friendly_error
from ui.screens.base import Screen


LOGGER = logging.getLogger(__name__)


class DashboardScreen(Screen):
    """Показывает сводку Backend без изменения данных."""

    def __init__(self, parent, app) -> None:
        """Создать карточки и таблицу последних броней."""
        LOGGER.info("DashboardScreen.__init__")
        super().__init__(parent, app)
        components.header(self, "Главная", "Обзор бронирований и состояния базы").pack(fill="x")
        cards = ttk.Frame(self)
        cards.pack(fill="x", pady=(22, 18))
        self.values = {}
        for key, title in (("users", "Пользователи"), ("tables", "Столики"), ("bookings", "Брони")):
            card = ttk.Frame(cards, style="Panel.TFrame", padding=18)
            card.pack(side="left", fill="x", expand=True, padx=(0, 12))
            ttk.Label(card, text=title, style="PanelMuted.TLabel").pack(anchor="w")
            value = ttk.Label(card, text="—", style="CardValue.TLabel")
            value.pack(anchor="w", pady=(8, 0))
            self.values[key] = value
        db_card = ttk.Frame(cards, style="Panel.TFrame", padding=18)
        db_card.pack(side="left", fill="x", expand=True)
        ttk.Label(db_card, text="База данных", style="PanelMuted.TLabel").pack(anchor="w")
        self.db_state = tk.Label(db_card, text="● Подключена", bg=theme.PANEL, fg=theme.GREEN,
                                 font=(theme.FONT, 15, "bold"), anchor="w")
        self.db_state.pack(anchor="w", pady=(10, 0))
        actions = components.toolbar(self)
        ttk.Button(actions, text="Новая бронь", style="Accent.TButton",
                   command=lambda: self.app.show("bookings", open_create=True)).pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Проверить доступность",
                   command=lambda: self.app.show("availability")).pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Добавить пользователя",
                   command=lambda: self.app.show("users", open_create=True)).pack(side="left")
        ttk.Button(actions, text="Обновить", command=self.refresh).pack(side="right")
        ttk.Label(self, text="Последние бронирования", font=(theme.FONT, 14, "bold")).pack(anchor="w", pady=(8, 12))
        self.view = components.table_view(self, ("user", "table", "time"),
                                          ("Пользователь", "Столик", "Начало · Москва"))
        self.status = components.status_label(self)
        self.refresh()

    def refresh(self) -> None:
        """Загрузить числа и последние брони в фоновом потоке."""
        LOGGER.info("DashboardScreen.refresh")
        backend = self.backend

        def work():
            """Получить сводку из Backend."""
            LOGGER.info("DashboardScreen.refresh.work")
            return (backend.list_users(), backend.list_tables(), backend.list_bookings())

        self.note("Загрузка…", ok=False)
        self.run(work, self._loaded, self._load_error)

    def _load_error(self, error: Exception) -> None:
        """Показать недоступность БД после ошибки обновления."""
        LOGGER.info("DashboardScreen._load_error")
        self.db_state.configure(text="● Нет соединения", fg=theme.RED)
        self.note(friendly_error(error), ok=False)

    def _loaded(self, data: tuple) -> None:
        """Обновить карточки и последние строки."""
        LOGGER.info("DashboardScreen._loaded")
        users, tables, bookings = data
        self.values["users"].configure(text=str(len(users)))
        self.values["tables"].configure(text=str(len(tables)))
        self.values["bookings"].configure(text=str(len(bookings)))
        user_names = {user.id: user.name for user in users}
        table_numbers = {table.id: table.number for table in tables}
        self.view.delete(*self.view.get_children())
        for booking in sorted(bookings, key=lambda item: item.start_at, reverse=True)[:8]:
            self.view.insert("", "end", values=(
                user_names.get(booking.user_id, "Удалён"),
                f"№ {table_numbers.get(booking.table_id, '?')}",
                display_stamp(booking.start_at),
            ))
        self.db_state.configure(text="● Подключена", fg=theme.GREEN)
        self.note("Данные обновлены")

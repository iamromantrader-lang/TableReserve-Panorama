"""Главное окно, навигация и безопасное выполнение операций вне Tk потока."""

import logging
import queue
import tkinter as tk
from concurrent.futures import Future, ThreadPoolExecutor
from tkinter import messagebox, ttk
from typing import Callable

from backend import Backend
from postgres_driver import Database
from ui import theme
from ui.dialogs import FormDialog
from ui.formatting import friendly_error


LOGGER = logging.getLogger(__name__)


class Application:
    """Связывает экраны с Backend и доставляет результаты в Tk поток."""

    def __init__(self, root: tk.Tk, database: Database, prepare: Callable[[Database], bool]) -> None:
        """Построить оболочку и начать фоновую подготовку БД."""
        LOGGER.info("Application.__init__")
        self.root = root
        self.database = database
        self.prepare = prepare
        self.backend = Backend(database)
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="table-reserve-db")
        self.results: queue.Queue[Future] = queue.Queue()
        self.pending: dict[Future, tuple[Callable | None, Callable | None]] = {}
        self.closed = False
        self.ready = False
        self.poll_id: str | None = None
        self.current_screen: ttk.Frame | None = None
        self.nav_buttons: dict[str, ttk.Button] = {}
        self.root.title("TableReserve — бронирование столов")
        self.root.geometry("1280x700")
        self.root.minsize(1024, 600)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        theme.apply_theme(root)
        self._layout()
        self._poll()
        self.submit(lambda: prepare(database), self._startup_ok, self._startup_error)

    def _layout(self) -> None:
        """Разместить боковое меню и основную область."""
        LOGGER.info("Application._layout")
        sidebar = ttk.Frame(self.root, style="Panel.TFrame", width=theme.SIDEBAR_WIDTH)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        mark = tk.Canvas(sidebar, width=70, height=34, bg=theme.PANEL, highlightthickness=0)
        mark.pack(pady=(17, 0))
        mark.create_arc(13, 7, 57, 34, start=0, extent=180, style="arc", outline=theme.GOLD, width=2)
        mark.create_line(8, 29, 62, 29, fill=theme.GOLD, width=2)
        mark.create_oval(33, 2, 37, 6, outline=theme.GOLD, width=2)
        tk.Label(sidebar, text="TableReserve", bg=theme.PANEL, fg=theme.TEXT,
                 font=(theme.FONT, 19, "bold")).pack(pady=(0, 2))
        tk.Label(sidebar, text="P A N O R A M A", bg=theme.PANEL,
                 fg=theme.GOLD, font=(theme.FONT, 9, "bold")).pack(pady=(0, 16))
        tk.Frame(sidebar, bg=theme.BORDER, height=1).pack(fill="x", padx=16, pady=(0, 15))
        for key, title in (
            ("dashboard", "⌂    Главная"), ("users", "♙    Пользователи"),
            ("tables", "▦    Столики"), ("bookings", "▣    Бронирования"),
            ("availability", "◷    Доступность"),
            ("hall", "▦    Схема зала"),
            ("calendar", "▦    Календарь"),
            ("analytics", "▥    Аналитика"),
        ):
            button = ttk.Button(sidebar, text=title, style="Nav.TButton", command=lambda name=key: self.show(name))
            button.pack(fill="x", padx=14, pady=4)
            button.state(["disabled"])
            self.nav_buttons[key] = button
        self.db_label = tk.Label(sidebar, text="● Подключение...", bg=theme.PANEL,
                                 fg=theme.MUTED, font=(theme.FONT, 10), anchor="w", wraplength=190)
        self.db_label.pack(side="bottom", fill="x", padx=20, pady=24)
        self.content = ttk.Frame(self.root, padding=(theme.CONTENT_PAD, theme.CONTENT_PAD))
        self.content.pack(side="left", fill="both", expand=True)
        ttk.Label(self.content, text="Подключение к базе данных…", style="Title.TLabel").pack(anchor="w")
        ttk.Label(self.content, text="Подготовка схемы выполняется в фоне.", style="Muted.TLabel").pack(anchor="w", pady=12)

    def submit(self, work: Callable, success: Callable | None = None, error: Callable | None = None) -> None:
        """Поставить работу в очередь без блокировки главного цикла Tk."""
        LOGGER.info("Application.submit")
        if self.closed:
            return
        future = self.executor.submit(work)
        self.pending[future] = (success, error)
        result_queue = self.results
        future.add_done_callback(lambda completed, target=result_queue: target.put(completed))

    def _poll(self) -> None:
        """Обработать готовые фоновые результаты только в Tk потоке."""
        LOGGER.debug("Application._poll")
        if self.closed:
            return
        while True:
            try:
                future = self.results.get_nowait()
            except queue.Empty:
                break
            success, error = self.pending.pop(future, (None, None))
            if future.cancelled():
                continue
            try:
                try:
                    value = future.result()
                except Exception as exc:
                    LOGGER.warning("Background operation failed: %s", type(exc).__name__)
                    if error is not None:
                        error(exc)
                    else:
                        messagebox.showerror("Ошибка", friendly_error(exc), parent=self.root)
                else:
                    if success is not None:
                        success(value)
            except Exception as exc:
                LOGGER.warning("UI callback failed: %s", type(exc).__name__)
        self.poll_id = self.root.after(70, self._poll)

    def _startup_ok(self, seeded: bool) -> None:
        """Открыть навигацию после успешной подготовки БД."""
        LOGGER.info("Application._startup_ok")
        self.ready = True
        for button in self.nav_buttons.values():
            button.state(["!disabled"])
        self.db_label.configure(text="● База подключена", fg=theme.GREEN)
        self.show("dashboard")

    def _startup_error(self, error: Exception) -> None:
        """Показать ошибку подключения без вывода секретов."""
        LOGGER.info("Application._startup_error")
        self.db_label.configure(text="● База недоступна", fg=theme.RED)
        for widget in self.content.winfo_children():
            widget.destroy()
        ttk.Label(self.content, text="Не удалось запустить приложение", style="Title.TLabel").pack(anchor="w")
        ttk.Label(self.content, text=friendly_error(error), style="Muted.TLabel", wraplength=800).pack(anchor="w", pady=12)
        ttk.Button(self.content, text="Повторить", style="Accent.TButton",
                   command=lambda: self.submit(lambda db=self.database, prepare=self.prepare: prepare(db),
                                               self._startup_ok, self._startup_error)).pack(anchor="w")

    def show(self, name: str, **kwargs) -> None:
        """Показать выбранный экран, когда БД готова."""
        LOGGER.info("Application.show")
        if not self.ready or self.closed:
            return
        from ui.screens.availability import AvailabilityScreen
        from ui.screens.bookings import BookingsScreen
        from ui.screens.dashboard import DashboardScreen
        from ui.screens.tables import TablesScreen
        from ui.screens.users import UsersScreen
        from ui.screens.hall import HallScreen
        from ui.screens.calendar import CalendarScreen
        from ui.screens.analytics import AnalyticsScreen

        screens = {"dashboard": DashboardScreen, "users": UsersScreen,
                   "tables": TablesScreen, "bookings": BookingsScreen,
                   "availability": AvailabilityScreen, "hall": HallScreen,
                   "calendar": CalendarScreen, "analytics": AnalyticsScreen}
        for widget in self.content.winfo_children():
            widget.destroy()
        for key, button in self.nav_buttons.items():
            button.configure(style="Active.Nav.TButton" if key == name else "Nav.TButton")
        screen = screens[name](self.content, self, **kwargs)
        screen.pack(fill="both", expand=True)
        self.current_screen = screen

    def close(self) -> None:
        """Остановить новые задачи и закрыть окно без вызовов Tk из потоков."""
        LOGGER.info("Application.close")
        if self.closed:
            return
        stack = [self.root]
        while stack:
            for widget in stack.pop().winfo_children():
                if isinstance(widget, FormDialog) and widget._busy:
                    widget.busy_note.configure(text="Дождитесь завершения сохранения.")
                    widget.lift()
                    return
                stack.append(widget)
        self.closed = True
        if self.poll_id is not None:
            self.root.after_cancel(self.poll_id)
        for future in tuple(self.pending):
            future.cancel()
        self.pending.clear()
        while True:
            try:
                self.results.get_nowait()
            except queue.Empty:
                break
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()

"""Базовый экран и доставка фоновых результатов в живые виджеты."""

import logging
from tkinter import messagebox, ttk
from typing import Callable

from ui import theme
from ui.formatting import friendly_error


LOGGER = logging.getLogger(__name__)


class Screen(ttk.Frame):
    """Общий контейнер экранов приложения."""

    def __init__(self, parent, app) -> None:
        """Сохранить ссылку на оболочку и Backend."""
        LOGGER.info("Screen.__init__")
        super().__init__(parent)
        self.app = app
        self.backend = app.backend
        self.status = None

    def run(self, work: Callable, success: Callable | None = None,
            failure: Callable[[Exception], None] | None = None) -> None:
        """Выполнить работу в фоне и обновить только существующий экран."""
        LOGGER.info("Screen.run")

        def on_success(value) -> None:
            """Передать результат открытому экрану."""
            LOGGER.info("Screen.run.on_success")
            if self.winfo_exists() and success is not None:
                success(value)

        def on_error(error: Exception) -> None:
            """Показать безопасный текст ошибки на открытом экране."""
            LOGGER.info("Screen.run.on_error")
            if self.winfo_exists():
                if failure is not None:
                    failure(error)
                else:
                    messagebox.showerror("Ошибка", friendly_error(error), parent=self)

        self.app.submit(work, on_success, on_error)

    def note(self, text: str, *, ok: bool = True, loading: bool = False) -> None:
        """Показать короткое сообщение внизу экрана."""
        LOGGER.info("Screen.note")
        if self.status is not None:
            self.status.configure(text=text, fg=theme.WARN if loading else theme.GREEN if ok else theme.RED)

    def save(self, work: Callable, dialog, message: str, *, duplicate_message: str | None = None) -> None:
        """Сохранить форму через Backend и обновить экран после ответа."""
        LOGGER.info("Screen.save")
        dialog.set_busy(True)

        def on_success(value) -> None:
            """Закрыть форму и перезагрузить данные."""
            LOGGER.info("Screen.save.on_success")
            if value is None:
                if dialog.winfo_exists():
                    dialog.set_busy(False)
                    messagebox.showwarning("Запись не найдена", "Запись уже удалена. Обновите список.", parent=dialog)
                if self.winfo_exists():
                    self.refresh()
                return
            if dialog.winfo_exists():
                dialog.destroy()
            if self.winfo_exists():
                self.refresh()
                self.note(message)

        def on_error(error: Exception) -> None:
            """Оставить форму открытой и показать безопасную ошибку."""
            LOGGER.info("Screen.save.on_error")
            if dialog.winfo_exists():
                dialog.set_busy(False)
                messagebox.showerror("Ошибка", friendly_error(error, duplicate_message=duplicate_message), parent=dialog)

        self.app.submit(work, on_success, on_error)

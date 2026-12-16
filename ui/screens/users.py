"""Экран пользователей с просмотром, поиском и полным CRUD."""

import logging
import tkinter as tk
from tkinter import messagebox, ttk

from models.user import User
from ui import components
from ui.dialogs import FormDialog
from ui.screens.base import Screen


LOGGER = logging.getLogger(__name__)


class UsersScreen(Screen):
    """Показывает пользователей и команды управления ими."""

    def __init__(self, parent, app, *, open_create: bool = False) -> None:
        """Построить таблицу и загрузить список в фоне."""
        LOGGER.info("UsersScreen.__init__")
        super().__init__(parent, app)
        self.users: list[User] = []
        components.header(self, "Пользователи", "Имена, контакты и бронирования гостей").pack(fill="x")
        controls = components.toolbar(self)
        self.search = tk.StringVar()
        search_entry = ttk.Entry(controls, textvariable=self.search, width=34)
        search_entry.pack(side="left", padx=(0, 10))
        self.search.trace_add("write", lambda *_: self._render())
        ttk.Button(controls, text="Обновить", command=self.refresh).pack(side="left")
        ttk.Button(controls, text="Добавить", style="Accent.TButton", command=self._create).pack(side="right")
        ttk.Button(controls, text="Удалить", style="Danger.TButton", command=self._delete).pack(side="right", padx=8)
        ttk.Button(controls, text="Изменить", command=self._edit).pack(side="right")
        self.view = components.table_view(self, ("name", "email"), ("Имя", "Email"))
        self.view.bind("<<TreeviewSelect>>", self._detail)
        self.view.bind("<Double-1>", lambda _event: self._edit())
        self.detail = ttk.Label(self, text="Выберите пользователя для просмотра", style="Muted.TLabel")
        self.detail.pack(anchor="w", pady=(12, 0))
        self.status = components.status_label(self)
        self.refresh()
        if open_create:
            self.after_idle(self._create)

    def refresh(self, *, message: str | None = None, ok: bool = True) -> None:
        """Загрузить пользователей через Backend вне Tk потока."""
        LOGGER.info("UsersScreen.refresh")
        self.note("Загрузка…", ok=False)
        self.run(self.backend.list_users, lambda users: (self._loaded(users), self.note(message, ok=ok) if message is not None else None))

    def _loaded(self, users: list[User]) -> None:
        """Обновить локальный список и таблицу."""
        LOGGER.info("UsersScreen._loaded")
        self.users = users
        self._render()
        self.note("Данные обновлены")

    def _render(self) -> None:
        """Отфильтровать строки по имени или email."""
        LOGGER.info("UsersScreen._render")
        if not hasattr(self, "view"):
            return
        query = self.search.get().strip().casefold()
        self.view.delete(*self.view.get_children())
        for user in self.users:
            if query in user.name.casefold() or query in user.email.casefold():
                self.view.insert("", "end", iid=str(user.id), values=(user.name, user.email))

    def _selected(self) -> User | None:
        """Вернуть выделенного пользователя из локального списка."""
        LOGGER.info("UsersScreen._selected")
        selection = self.view.selection()
        if not selection:
            return None
        return next((user for user in self.users if user.id == int(selection[0])), None)

    def _detail(self, _event=None) -> None:
        """Показать данные выделенного пользователя."""
        LOGGER.info("UsersScreen._detail")
        user = self._selected()
        if user:
            self.detail.configure(text=f"Пользователь: {user.name}  ·  {user.email}")

    def _create(self) -> None:
        """Открыть форму нового пользователя."""
        LOGGER.info("UsersScreen._create")
        self._form(None)

    def _edit(self) -> None:
        """Открыть форму выбранного пользователя."""
        LOGGER.info("UsersScreen._edit")
        user = self._selected()
        if user is None:
            messagebox.showinfo("Выбор", "Выберите пользователя в таблице.", parent=self)
            return
        self._form(user)

    def _form(self, user: User | None) -> None:
        """Проверить поля и передать сохранение в Backend."""
        LOGGER.info("UsersScreen._form")

        def submit(values: dict[str, str], dialog: FormDialog) -> None:
            """Проверить значения перед фоновым сохранением."""
            LOGGER.info("UsersScreen._form.submit")
            try:
                User.validate_input(values["name"], values["email"])
            except ValueError as error:
                messagebox.showerror("Проверьте поля", str(error), parent=dialog)
                return
            backend = self.backend
            if user is None:
                work = lambda: backend.create_user(values["name"], values["email"])
            else:
                work = lambda: backend.update_user(user.id, values["name"], values["email"])
            self.save(work, dialog, "Пользователь сохранён",
                      duplicate_message="Пользователь с таким email уже существует.")

        FormDialog(self, "Новый пользователь" if user is None else "Изменить пользователя", [
            ("name", "Имя", user.name if user else "", None),
            ("email", "Email", user.email if user else "", None),
        ], submit)

    def _delete(self) -> None:
        """Подтвердить удаление выбранного пользователя."""
        LOGGER.info("UsersScreen._delete")
        user = self._selected()
        if user is None:
            messagebox.showinfo("Выбор", "Выберите пользователя в таблице.", parent=self)
            return
        if not messagebox.askyesno("Удаление", "Удалить пользователя? Брони могут запрещать удаление.", parent=self):
            return
        backend = self.backend
        self.run(lambda: backend.delete_user(user.id), lambda result: self.refresh(message="Пользователь удалён" if result else "Пользователь уже удалён", ok=bool(result)))

"""Экран ресторанных столов с полным CRUD."""

import logging
from tkinter import messagebox, ttk

from models.table import Table
from ui import components
from ui.dialogs import FormDialog
from ui.screens.base import Screen


LOGGER = logging.getLogger(__name__)


class TablesScreen(Screen):
    """Показывает номера и вместимость столов."""

    def __init__(self, parent, app) -> None:
        """Создать таблицу и загрузить данные в фоне."""
        LOGGER.info("TablesScreen.__init__")
        super().__init__(parent, app)
        self.tables: list[Table] = []
        components.header(self, "Столики", "Номера и вместимость зала").pack(fill="x")
        controls = components.toolbar(self)
        ttk.Button(controls, text="Обновить", command=self.refresh).pack(side="left")
        ttk.Button(controls, text="Добавить", style="Accent.TButton", command=self._create).pack(side="right")
        self.delete_button = ttk.Button(controls, text="Удалить", style="Danger.TButton", command=self._delete)
        self.delete_button.pack(side="right", padx=8)
        self.edit_button = ttk.Button(controls, text="Изменить", command=self._edit)
        self.edit_button.pack(side="right")
        self.edit_button.state(["disabled"])
        self.delete_button.state(["disabled"])
        self.view = components.table_view(self, ("number", "capacity"), ("Номер", "Мест"))
        self.view.bind("<Double-1>", lambda _event: self._edit())
        self.view.bind("<Return>", lambda _event: self._edit())
        self.view.bind("<<TreeviewSelect>>", self._selection_changed, add="+")
        self.status = components.status_label(self)
        components.expand_table(self.view)
        self.refresh()

    def refresh(self, *, message: str | None = None, ok: bool = True) -> None:
        """Получить актуальные столы из Backend."""
        LOGGER.info("TablesScreen.refresh")
        self.note("Загрузка…", loading=True)
        self.run(self.backend.list_tables, lambda tables: (self._loaded(tables), self.note(message, ok=ok) if message is not None else None))

    def _loaded(self, tables: list[Table]) -> None:
        """Показать загруженные столы."""
        LOGGER.info("TablesScreen._loaded")
        self.tables = tables
        self.view.delete(*self.view.get_children())
        self._selection_changed()
        for table in tables:
            self.view.insert("", "end", iid=str(table.id), values=(table.number, table.capacity))
        components.stripe_rows(self.view)
        self.note("Данные обновлены")

    def _selection_changed(self, _event=None) -> None:
        """Включить действия только для выбранной существующей строки."""
        enabled = self._selected() is not None
        state = ["!disabled"] if enabled else ["disabled"]
        self.edit_button.state(state)
        self.delete_button.state(state)

    def _selected(self) -> Table | None:
        """Вернуть выбранный стол или None."""
        LOGGER.info("TablesScreen._selected")
        selection = self.view.selection()
        if not selection:
            return None
        return next((table for table in self.tables if table.id == int(selection[0])), None)

    def _create(self) -> None:
        """Открыть форму нового стола."""
        LOGGER.info("TablesScreen._create")
        self._form(None)

    def _edit(self) -> None:
        """Открыть форму выбранного стола."""
        LOGGER.info("TablesScreen._edit")
        table = self._selected()
        if table is None:
            messagebox.showinfo("Выбор", "Выберите столик в таблице.", parent=self)
            return
        self._form(table)

    def _form(self, table: Table | None) -> None:
        """Проверить поля и передать сохранение в Backend."""
        LOGGER.info("TablesScreen._form")

        def submit(values: dict[str, str], dialog: FormDialog) -> None:
            """Проверить номер и вместимость до записи."""
            LOGGER.info("TablesScreen._form.submit")
            try:
                number = int(values["number"])
                capacity = int(values["capacity"])
                Table(1, number, capacity)
            except ValueError:
                messagebox.showerror("Проверьте поля", "Номер и число мест должны быть положительными целыми числами.", parent=dialog)
                return
            backend = self.backend
            if table is None:
                work = lambda: backend.create_table(number, capacity)
            else:
                work = lambda: backend.update_table(table.id, number, capacity)
            self.save(work, dialog, "Столик сохранён")

        FormDialog(self, "Новый столик" if table is None else "Изменить столик", [
            ("number", "Номер", str(table.number) if table else "", None),
            ("capacity", "Мест", str(table.capacity) if table else "", None),
        ], submit)

    def _delete(self) -> None:
        """Подтвердить удаление выбранного стола."""
        LOGGER.info("TablesScreen._delete")
        table = self._selected()
        if table is None:
            messagebox.showinfo("Выбор", "Выберите столик в таблице.", parent=self)
            return
        if not messagebox.askyesno("Удаление", "Удалить столик? Брони могут запрещать удаление.", parent=self):
            return
        backend = self.backend
        self.run(lambda: backend.delete_table(table.id), lambda result: self.refresh(message="Столик удалён" if result else "Столик уже удалён", ok=bool(result)))

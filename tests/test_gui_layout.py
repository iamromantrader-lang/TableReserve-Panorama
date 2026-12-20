"""Проверка расположения основных элементов при разных размерах окна и Tk scaling."""

import tkinter as tk
from tkinter import ttk
from tkinter import font as tkfont

import pytest

from test_gui import gui, spin


EXPECTED_ACTIONS = {
    "dashboard": {"Новая бронь", "Проверить доступность", "Добавить пользователя", "Обновить"},
    "users": {"Обновить", "Добавить", "Удалить", "Изменить"},
    "tables": {"Обновить", "Добавить", "Удалить", "Изменить"},
    "bookings": {"Обновить", "Новая бронь", "Удалить", "Изменить"},
    "availability": {"Проверить", "Создать бронь"},
    "hall": {"Показать", "Создать бронь", "Брони стола"},
    "calendar": {"Сегодня", "Обновить"},
    "analytics": {"Обновить"},
}



def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


def visible_bounds(widget, root):
    """Пересечение геометрии виджета с окном и каждым родителем."""
    bounds = (widget.winfo_rootx(), widget.winfo_rooty(),
              widget.winfo_rootx() + widget.winfo_width(),
              widget.winfo_rooty() + widget.winfo_height())
    parent = widget.master
    while True:
        bounds = (max(bounds[0], parent.winfo_rootx()),
                  max(bounds[1], parent.winfo_rooty()),
                  min(bounds[2], parent.winfo_rootx() + parent.winfo_width()),
                  min(bounds[3], parent.winfo_rooty() + parent.winfo_height()))
        if parent == root:
            return bounds
        parent = parent.master


def assert_fully_visible(widget, root, context, *, requested=True):
    assert widget.winfo_ismapped(), context
    width, height = widget.winfo_width(), widget.winfo_height()
    if requested:
        assert width >= widget.winfo_reqwidth(), (*context, "width", width, widget.winfo_reqwidth())
        assert height >= widget.winfo_reqheight(), (*context, "height", height, widget.winfo_reqheight())
    left, top, right, bottom = visible_bounds(widget, root)
    assert right - left == width and bottom - top == height, (*context, "clipped", (width, height), (right-left, bottom-top))


@pytest.mark.parametrize("gui", (1.0, 1.25, 1.5), indirect=True)
def test_navigation_and_actions_fit_window_at_common_sizes(gui):
    root, app, messages = gui
    scaling = float(root.tk.call("tk", "scaling"))
    for width, height in ((1024, 768), (1280, 720), (1366, 768), (1920, 1080)):
        root.geometry(f"{width}x{height}+0+0")
        root.update()
        actual = (root.winfo_width(), root.winfo_height())
        assert actual == (width, height), (scaling, (width, height), actual)
        for name in app.nav_buttons:
            app.show(name)
            spin(root, lambda: not app.pending)
            root.update()
            assert set(app.nav_buttons) == set(EXPECTED_ACTIONS)
            sidebar = next(iter(app.nav_buttons.values())).master
            for widget in descendants(sidebar):
                if isinstance(widget, tk.Label):
                    assert_fully_visible(widget, root, (scaling, width, height, "sidebar", str(widget)))
            for button in app.nav_buttons.values():
                assert_fully_visible(button, root, (scaling, width, height, name, button.cget("text")))
            actions = {button.cget("text"): button for button in descendants(app.current_screen)
                       if isinstance(button, ttk.Button)}
            assert EXPECTED_ACTIONS[name] <= actions.keys()
            for text in EXPECTED_ACTIONS[name]:
                button = actions[text]
                assert_fully_visible(button, root, (scaling, width, height, name, text))
            for button in (widget for widget in descendants(app.current_screen)
                           if isinstance(widget, ttk.Button)):
                assert_fully_visible(button, root, (scaling, width, height, name, button.cget("text")))
            screen = app.current_screen
            if name == "hall":
                canvas = screen.canvas
                image = next(item for item in canvas.find_all() if canvas.type(item) == "image")
                image_x, image_y = canvas.coords(image)
                assert image_x >= 0 and image_y >= 0
                assert image_x + screen.photo.width() <= canvas.winfo_width()
                assert image_y + screen.photo.height() <= canvas.winfo_height()
                assert abs(screen.photo.width() / screen.photo.height() - 1065 / 1477) < 0.003
                from ui.screens.hall import SLOTS
                for number, x, y in SLOTS:
                    marker = next(item for item in canvas.find_withtag(f"table_{number}")
                                  if canvas.type(item) == "text")
                    marker_x, marker_y = canvas.coords(marker)
                    assert abs(marker_x - (image_x + x * screen.photo.width() / 1065)) < 1
                    assert abs(marker_y - (image_y + y * screen.photo.height() / 1477)) < 1
                first = next(item for item in canvas.find_withtag("table_1") if canvas.type(item) == "text")
                click_x, click_y = canvas.coords(first)
                canvas.event_generate("<Button-1>", x=round(click_x), y=round(click_y))
                assert screen.selected == 1
            if name == "calendar":
                from ui.datetime_inputs import WEEKDAYS
                labels = [screen.days_header.itemcget(item, "text") for item in screen.days_header.find_all()
                          if screen.days_header.type(item) == "text"]
                assert {label.split()[0] for label in labels if label.split() and label.split()[0] in WEEKDAYS} == set(WEEKDAYS)
                assert screen.days_header.winfo_y() + screen.days_header.winfo_height() <= screen.canvas.winfo_y()
            assert_fully_visible(screen.status, root, (scaling, width, height, name, "status"))
            if name == "users":
                assert_fully_visible(screen.detail, root, (scaling, width, height, name, "detail"))
            for widget in descendants(screen):
                if isinstance(widget, (ttk.Label, ttk.Entry, ttk.Combobox, tk.Label)):
                    assert_fully_visible(widget, root, (scaling, width, height, name, str(widget)))
                elif isinstance(widget, ttk.Treeview):
                    assert_fully_visible(widget, root, (scaling, width, height, name, "table"), requested=False)
    assert messages == []


@pytest.mark.parametrize("gui", (1.0, 1.25, 1.5), indirect=True)
def test_hall_date_and_durations_fit_visible_panel(gui):
    root, app, _ = gui
    for width, height in ((1024, 768), (1366, 768), (1920, 1080)):
        root.geometry(f"{width}x{height}+0+0")
        root.update()
        app.show("hall")
        spin(root, lambda: not app.pending)
        screen = app.current_screen
        root.update()
        assert screen.fields["date"].get() == screen.fields["date"].entry.get()
        assert len(screen.fields["date"].get()) == 10
        entry = screen.fields["date"].entry
        assert tkfont.nametofont(entry.cget("font")).measure(entry.get()) <= entry.winfo_width() - 8
        for label in (widget for widget in descendants(screen) if isinstance(widget, ttk.Label)
                      and widget.cget("text") in ("Дата", "Начало", "Окончание")):
            assert_fully_visible(label, root, (width, height, label.cget("text")))
            assert label.winfo_reqwidth() <= label.winfo_width()
        for field in screen.fields.values():
            assert_fully_visible(field, root, (width, height, "field", str(field)))
        buttons = {widget.cget("text"): widget for widget in descendants(screen)
                   if isinstance(widget, ttk.Button)}
        for label in ("30 мин", "1 ч", "90 мин", "2 ч", "150 мин", "3 ч", "4 ч"):
            assert_fully_visible(buttons[label], root, (width, height, label))

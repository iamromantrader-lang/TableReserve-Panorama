"""Точечные проверки новых виджетов без обращения к базе."""

import calendar
import gc
import tkinter as tk
from datetime import date

import pytest

from ui.datetime_inputs import DateInput, DurationPicker, TimeInput, WEEKDAYS, booking_interval, duration_end, month_grid, shifted_month


def test_booking_interval_rolls_over_and_rejects_equal_clocks():
    start, end = booking_interval("29.02.2024", "23:45", "00:15")
    assert end.date().isoformat() == "2024-03-01"
    assert (end - start).total_seconds() == 1800
    with pytest.raises(ValueError, match="отличаться"):
        booking_interval("29.02.2024", "12:00", "12:00")


def test_booking_interval_parses_end_on_actual_day_across_dst_gap():
    with pytest.raises(ValueError, match="неоднозначно|не существует"):
        booking_interval("27.03.2010", "23:30", "02:30")
    start, end = booking_interval("27.03.2010", "23:30", "03:30")
    assert end.date() == date(2010, 3, 28)
    assert end.strftime("%H:%M") == "03:30"


def test_booking_interval_rejects_overflow_and_real_full_day():
    with pytest.raises(ValueError, match="диапазона"):
        booking_interval("31.12.9999", "23:30", "00:30")
    with pytest.raises(ValueError, match="24 часов"):
        booking_interval("30.10.2010", "03:30", "03:15")
from ui.dialogs import FormDialog
from ui.formatting import parse_date, parse_local
from ui.theme import apply_theme


def test_calendar_starts_monday_and_handles_leap_year():
    assert WEEKDAYS[0] == "Пн"
    assert calendar.Calendar(firstweekday=0).monthdatescalendar(2024, 2)[0][0].weekday() == 0
    assert parse_date("29.02.2024") == date(2024, 2, 29)
    with pytest.raises(ValueError):
        parse_date("29.02.2025")
    assert shifted_month(2024, 12, 1) == (2025, 1)
    assert shifted_month(2024, 1, -1) == (2023, 12)


def test_calendar_grid_at_supported_year_boundaries():
    december = month_grid(9999, 12)
    january = month_grid(1, 1)
    assert [number for week in december for number in week if number] == list(range(1, 32))
    assert [number for week in january for number in week if number] == list(range(1, 32))
    assert all(len(week) == 7 for week in december + january)
    assert shifted_month(9999, 12, 1) == (9999, 12)
    assert shifted_month(1, 1, -1) == (1, 1)


@pytest.mark.parametrize("minutes, expected", [
    (30, "00:15"), (60, "00:45"), (90, "01:15"), (120, "01:45"),
    (150, "02:15"), (180, "02:45"), (240, "03:45"),
])
def test_duration_crosses_midnight(minutes, expected):
    assert duration_end("29.02.2024", "23:45", minutes) == ("01.03.2024", expected)


def test_duration_rejects_bad_start():
    with pytest.raises(ValueError):
        duration_end("31.02.2024", "23:45", 60)


@pytest.mark.parametrize("clock", ("1:05", "10:5", "24:00", "23:60", ""))
def test_manual_time_requires_valid_hh_mm(clock):
    with pytest.raises(ValueError):
        parse_local("29.02.2024", clock)


def test_widgets_allow_manual_edit_and_explicit_duration():
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    frame = fields = picker = popup = None
    try:
        apply_theme(root)
        frame = tk.Frame(root)
        frame.pack()
        fields = {
            "start_date": DateInput(frame, "29.02.2024"),
            "start_time": TimeInput(frame, "23:45"),
            "end_date": DateInput(frame, "01.03.2024"),
            "end_time": TimeInput(frame, "00:45"),
        }
        for field in fields.values():
            field.pack()
        picker = DurationPicker(frame, fields)
        picker.pack()
        picker.select(90)
        assert fields["end_date"].get() == "01.03.2024"
        assert fields["end_time"].get() == "01:15"
        fields["end_time"].delete(0, "end")
        fields["end_time"].insert(0, "01:17")
        assert fields["end_time"].get() == "01:17"
        fields["start_date"].open_calendar()
        popup = fields["start_date"].popup
        assert (popup.year, popup.month) == (2024, 2)
        popup._move(1)
        assert popup.cursor == date(2024, 3, 1)
        popup._choose(date(2024, 2, 29))
        assert fields["start_date"].get() == "29.02.2024"
        for boundary in ("01.01.0001", "31.12.9999"):
            fields["start_date"].delete(0, "end")
            fields["start_date"].insert(0, boundary)
            fields["start_date"].open_calendar()
            popup = fields["start_date"].popup
            assert (popup.year, popup.month) == (parse_date(boundary).year,
                                                 parse_date(boundary).month)
            popup._shift(-1 if popup.year == 1 else 1)
            assert (popup.year, popup.month) == (parse_date(boundary).year,
                                                 parse_date(boundary).month)
            popup.destroy()
    finally:
        root.destroy()
        del popup, picker, fields, frame, root
        gc.collect()


def test_booking_dialog_collects_date_and_time_widgets():
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    dialog = None
    try:
        apply_theme(root)
        received = []
        fields = [("start_date", "Дата начала", "29.02.2024", None),
                  ("start_time", "Начало", "23:45", None),
                  ("end_date", "Дата конца", "01.03.2024", None),
                  ("end_time", "Окончание", "00:45", None)]
        dialog = FormDialog(root, "Бронь", fields, lambda values, _: received.append(values))
        assert isinstance(dialog.inputs["start_date"], DateInput)
        assert isinstance(dialog.inputs["start_time"], TimeInput)
        dialog.inputs["end_time"].delete(0, "end")
        dialog.inputs["end_time"].insert(0, "00:47")
        dialog._save()
        assert received[0]["end_time"] == "00:47"
        dialog.destroy()
    finally:
        root.destroy()
        del dialog, root
        gc.collect()


def test_visible_dialog_calendar_keyboard_and_focus():
    """Проверить реальные события в видимой модальной форме."""
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    dialog = None
    try:
        apply_theme(root)
        dialog = FormDialog(root, "Дата", [("start_date", "Дата", "29.02.2024", None)], lambda *_: None)
        root.update()
        field = dialog.inputs["start_date"]
        field.entry.event_generate("<Button-1>", x=8, y=8, when="tail")
        root.update()
        popup = field.popup
        assert popup is not None and popup.winfo_exists()
        assert root.focus_get() == popup
        popup.event_generate("<Right>", when="tail")
        root.update()
        assert popup.cursor == date(2024, 3, 1)
        popup.event_generate("<Prior>", when="tail")
        root.update()
        assert (popup.year, popup.month) == (2024, 2)
        popup.event_generate("<Escape>", when="tail")
        root.update()
        assert not popup.winfo_exists()
        assert root.focus_get() == field.entry
        assert field.get() == "29.02.2024"
        field.open_calendar()
        root.update()
        assert root.focus_get() == field.popup
        field.popup.event_generate("<Return>", when="tail")
        root.update()
        assert field.get() == "29.02.2024"
    finally:
        if dialog is not None and dialog.winfo_exists():
            dialog.destroy()
        root.destroy()

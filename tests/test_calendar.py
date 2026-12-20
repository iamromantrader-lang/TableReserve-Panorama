"""Границы календаря, реальные данные и переходы по блокам."""

from datetime import date, datetime, timedelta, timezone
import pytest

from models.booking import Booking, STATUS_LABELS
from models.table import Table
from ui.formatting import LOCAL_ZONE, format_date
from ui.screens.calendar import COLORS, booking_segments, load_slices, period_days, segment_lanes
from ui import theme
from test_gui import gui, own_data, spin


def test_period_and_midnight_segments():
    monday = date(2098, 6, 2)
    week = period_days(monday, "Неделя")
    assert len(week) == 7 and week[0].weekday() == 0
    assert period_days(monday, "День") == (monday,)
    start = datetime(2098, 6, 1, 23, 30, tzinfo=LOCAL_ZONE)
    end = start + timedelta(hours=2)
    booking = Booking(1, 1, 1, start, end)
    segments = booking_segments([booking], (start.date(), end.date()))
    assert len(segments) == 2
    assert segments[0][2].date() == end.date()
    assert segments[1][1].hour == 0
    assert booking_segments([booking], (end.date() + timedelta(days=1),)) == []
    assert set(COLORS) == {"PENDING", "CONFIRMED", "SEATED", "COMPLETED", "CANCELLED", "NO_SHOW"}
    assert COLORS == theme.STATUS_COLORS


def test_three_overlapping_blocks_have_stable_lanes():
    start = datetime(2098, 6, 2, 12, tzinfo=LOCAL_ZONE)
    bookings = [Booking(index, 1, index, start + timedelta(minutes=offset),
                        start + timedelta(minutes=offset + duration))
                for index, offset, duration in ((1, 0, 90), (2, 15, 60), (3, 30, 30), (4, 90, 30))]
    placed = segment_lanes(booking_segments(bookings, (start.date(),)))
    assert [(item[3].id, lane, count) for item, lane, count in placed] == [
        (1, 0, 3), (2, 1, 3), (3, 2, 3), (4, 0, 1)]


def test_load_slices_follow_real_intervals_and_ignore_inactive():
    start = datetime(2098, 6, 2, 10, tzinfo=LOCAL_ZONE)
    bookings = [Booking(1, 1, 1, start, start + timedelta(hours=2)),
                Booking(2, 1, 2, start + timedelta(hours=1), start + timedelta(hours=3)),
                Booking(3, 1, 3, start, start + timedelta(hours=3), status="CANCELLED")]
    slices = list(load_slices(booking_segments(bookings, (start.date(),))))
    assert [(item[1].hour, item[2].hour, {booking.id for booking in item[3]}) for item in slices] == [
        (10, 11, {1}), (11, 12, {1, 2}), (12, 13, {2})]


def test_week_boundary_and_half_open():
    sunday = date(2098, 6, 8)
    start = datetime.combine(sunday, datetime.min.time(), LOCAL_ZONE) + timedelta(hours=23)
    booking = Booking(2, 1, 1, start, start + timedelta(hours=1))
    assert len(booking_segments([booking], period_days(sunday, "Неделя"))) == 1
    assert booking_segments([booking], (sunday + timedelta(days=1),)) == []


def test_dense_week_labels_fit_aggregate_at_narrow_width(gui):
    root, app, _ = gui
    app.show("calendar")
    screen = app.current_screen
    spin(root, lambda: not app.pending)
    root.geometry("1024x768")
    root.update()
    start = datetime(2098, 6, 2, 10, tzinfo=LOCAL_ZONE)
    screen.day.delete(0, "end")
    screen.day.insert(0, format_date(start.date()))
    screen.tables = [Table(index, index, 4) for index in range(1, 15)]
    screen.bookings = [Booking(index, 1, index, start, start + timedelta(hours=1)) for index in range(1, 15)]
    screen._render()
    blocks = [item for item in screen.canvas.find_all() if "load_" in " ".join(screen.canvas.gettags(item))
              and screen.canvas.type(item) == "rectangle"]
    assert blocks
    for block in blocks:
        tag = next(tag for tag in screen.canvas.gettags(block) if tag.startswith("load_"))
        left, top, right, bottom = screen.canvas.coords(block)
        for item in screen.canvas.find_withtag(tag):
            if screen.canvas.type(item) == "text":
                text_left, text_top, text_right, text_bottom = screen.canvas.bbox(item)
                assert left <= text_left <= text_right <= right
                assert top <= text_top <= text_bottom <= bottom


@pytest.mark.parametrize("count", (0, 1, 2, 5, 10, 14))
def test_week_density_scrolling_and_group_click(gui, monkeypatch, count):
    root, app, _ = gui
    app.show("calendar")
    screen = app.current_screen
    spin(root, lambda: not app.pending)
    start = datetime(2098, 6, 2, 10, tzinfo=LOCAL_ZONE)
    screen.day.delete(0, "end")
    screen.day.insert(0, format_date(start.date()))
    screen.tables = [Table(index, index, 4) for index in range(1, 15)]
    screen.bookings = [Booking(index, 1, index, start, start + timedelta(hours=1))
                       for index in range(1, count + 1)]
    opened = []
    monkeypatch.setattr(screen, "_open_group", lambda records: opened.append(tuple(records)))
    for width, height in ((1024, 768), (1366, 768), (1920, 1080)):
        root.geometry(f"{width}x{height}")
        root.update()
        screen._render()
        blocks = [item for item in screen.canvas.find_all()
                  if screen.canvas.type(item) == "rectangle" and
                  any(tag.startswith("load_") for tag in screen.canvas.gettags(item))]
        assert bool(blocks) == (count >= 2 and (screen.canvas.winfo_width() - 3) / 7 < count * 68)
        assert len(screen.days_header.find_all()) > 0
        assert len(screen.ruler.find_all()) > 0
        screen.canvas.yview_moveto(0.5)
        root.update()
        assert screen.days_header.yview() == (0.0, 1.0)
        if blocks:
            block = blocks[0]
            left, top, right, bottom = screen.canvas.coords(block)
            screen.canvas.yview_moveto(0)
            root.update()
            screen.canvas.event_generate("<Button-1>", x=round((left + right) / 2),
                                         y=round((top + bottom) / 2))
            assert opened and len(opened[-1]) == count


def test_group_list_and_scroll_sync(gui):
    root, app, _ = gui
    app.show("calendar")
    screen = app.current_screen
    spin(root, lambda: not app.pending)
    start = datetime(2098, 6, 2, 10, tzinfo=LOCAL_ZONE)
    screen.tables = [Table(index, index, 4) for index in range(1, 15)]
    booking = Booking(1, 1, 1, start, start + timedelta(hours=1))
    screen._open_group((booking,))
    dialog = next(item for item in screen.winfo_children() if item.winfo_class() == "Toplevel")
    listing = next(item for item in dialog.winfo_children()[0].winfo_children()[0].winfo_children()
                   if item.winfo_class() == "Treeview")
    row = listing.item("1", "values")
    assert row[0] == "№1" and "10:00" in row[2] and "11:00" in row[3]
    assert row[4] == STATUS_LABELS[booking.status]
    assert any(user.name == row[1] for user in screen.users if user.id == 1) or row[1] == "ID 1"
    screen._open_group((booking,))
    assert len([item for item in screen.winfo_children() if item.winfo_class() == "Toplevel"]) == 1
    dialog.destroy()
    screen.canvas.configure(scrollregion=(0, 0, 2000, 24 * 56))
    screen.days_header.configure(scrollregion=(0, 0, 2000, 32))
    screen._scroll_x("moveto", 0.3)
    screen._scroll_y("moveto", 0.4)
    root.update()
    assert abs(screen.days_header.xview()[0] - screen.canvas.xview()[0]) < 0.01
    assert abs(screen.ruler.yview()[0] - screen.canvas.yview()[0]) < 0.01


def test_calendar_block_click_does_not_create_booking(gui, monkeypatch):
    root, app, _ = gui
    app.show("calendar")
    screen = app.current_screen
    spin(root, lambda: not app.pending)
    start = datetime(2098, 6, 2, 10, tzinfo=LOCAL_ZONE)
    screen.day.delete(0, "end")
    screen.day.insert(0, format_date(start.date()))
    screen.tables = [Table(index, index, 4) for index in range(1, 15)]
    screen.bookings = [Booking(index, 1, index, start, start + timedelta(hours=1))
                       for index in range(1, 15)]
    screen._render()
    errors = []
    monkeypatch.setattr("ui.screens.calendar.messagebox.showinfo", lambda *args, **kwargs: errors.append(args))
    block = next(item for item in screen.canvas.find_all() if "load_" in "".join(screen.canvas.gettags(item))
                 and screen.canvas.type(item) == "rectangle")
    left, top, right, bottom = screen.canvas.coords(block)
    screen.canvas.yview_moveto(0.35)
    root.update()
    for _ in range(2):
        screen.canvas.event_generate("<Button-1>", x=int((left + right) / 2 - screen.canvas.canvasx(0)),
                                     y=int((top + bottom) / 2 - screen.canvas.canvasy(0)))
    assert not errors
    assert len([item for item in screen.winfo_children() if item.winfo_class() == "Toplevel"]) == 1
    screen.group_dialog.destroy()


def test_individual_and_empty_clicks_are_exclusive(gui, monkeypatch):
    root, app, _ = gui
    app.show("calendar")
    screen = app.current_screen
    spin(root, lambda: not app.pending)
    start = datetime(2098, 6, 2, 10, tzinfo=LOCAL_ZONE)
    screen.day.delete(0, "end")
    screen.day.insert(0, format_date(start.date()))
    screen.mode.set("День")
    screen.bookings = [Booking(999, 1, 1, start, start + timedelta(hours=1))]
    screen._render()
    opened, empty = [], []
    monkeypatch.setattr(screen, "_open", lambda booking: opened.append(booking.id))
    monkeypatch.setattr(screen, "_empty_click", lambda *args: empty.append(True))
    block = next(item for item in screen.canvas.find_withtag("booking_999")
                 if screen.canvas.type(item) == "rectangle")
    x1, y1, x2, y2 = screen.canvas.coords(block)
    screen.canvas.yview_moveto(0.35)
    root.update()
    x, y = int((x1 + x2) / 2 - screen.canvas.canvasx(0)), int((y1 + y2) / 2 - screen.canvas.canvasy(0))
    screen.canvas.event_generate("<Button-1>", x=x, y=y)
    assert opened == [999]
    assert not empty
    screen.canvas.event_generate("<Button-1>", x=x, y=y + 2 * 56)
    assert empty == [True]


def test_group_dialog_buttons_open_once_and_close(gui, monkeypatch):
    root, app, _ = gui
    app.show("calendar")
    screen = app.current_screen
    spin(root, lambda: not app.pending)
    start = datetime(2098, 6, 2, 10, tzinfo=LOCAL_ZONE)
    booking = Booking(999, 1, 1, start, start + timedelta(hours=1))
    screen._open_group((booking,))
    dialog = screen.group_dialog
    body = dialog.winfo_children()[0]
    actions = body.winfo_children()[-1]
    buttons = {child.cget("text"): child for child in actions.winfo_children()}
    assert set(buttons) == {"Открыть бронь", "Закрыть"}
    buttons["Закрыть"].invoke()
    assert not dialog.winfo_exists()
    screen._open_group((booking,))
    dialog = screen.group_dialog
    body = dialog.winfo_children()[0]
    listing = next(child for child in body.winfo_children()[0].winfo_children()
                   if child.winfo_class() == "Treeview")
    listing.selection_set("999")
    calls = []
    monkeypatch.setattr(app, "show", lambda *args, **kwargs: calls.append((args, kwargs)))
    actions = body.winfo_children()[-1]
    next(child for child in actions.winfo_children() if child.cget("text") == "Открыть бронь").invoke()
    assert len(calls) == 1 and calls[0][1]["focus_booking_id"] == 999
    assert not dialog.winfo_exists()


@pytest.mark.parametrize("gui", (1.0, 1.25, 1.5), indirect=True)
def test_group_dialog_actions_stay_visible_when_resized(gui):
    root, app, _ = gui
    for width, height in ((1024, 768), (1366, 768), (1920, 1080)):
        root.geometry(f"{width}x{height}+0+0")
        root.update()
        app.show("calendar")
        screen = app.current_screen
        spin(root, lambda: not app.pending)
        start = datetime(2098, 6, 2, 10, tzinfo=LOCAL_ZONE)
        bookings = tuple(Booking(i, 1, i, start, start + timedelta(hours=1)) for i in range(1, 15))
        screen._open_group(bookings)
        dialog = screen.group_dialog
        dialog.update()
        assert dialog.minsize()[0] <= dialog.winfo_screenwidth() - 40
        assert dialog.minsize()[1] <= dialog.winfo_screenheight() - 80
        assert abs((dialog.winfo_rootx() + dialog.winfo_width() / 2) -
                   (screen.winfo_rootx() + screen.winfo_width() / 2)) <= 12
        assert abs((dialog.winfo_rooty() + dialog.winfo_height() / 2) -
                   (screen.winfo_rooty() + screen.winfo_height() / 2)) <= 35
        body = dialog.winfo_children()[0]
        actions = body.winfo_children()[-1]
        listing = next(child for child in body.winfo_children()[0].winfo_children()
                       if child.winfo_class() == "Treeview")
        for size in ((dialog.winfo_width(), dialog.winfo_height()),
                     dialog.minsize(),
                     (dialog.winfo_width(), dialog.winfo_height() + 100),
                     (dialog.winfo_width(), dialog.winfo_height())):
            dialog.geometry(f"{size[0]}x{size[1]}")
            dialog.update()
            for button in actions.winfo_children():
                assert button.winfo_ismapped()
                assert button.winfo_rooty() + button.winfo_height() <= dialog.winfo_rooty() + dialog.winfo_height()
                assert button.winfo_width() >= button.winfo_reqwidth()
            assert listing.winfo_height() > 0
            assert listing.yview()[1] < 1.0
            before = listing.yview()[0]
            listing.yview_scroll(3, "units")
            dialog.update()
            assert listing.yview()[0] > before
            listing.yview_moveto(0)
        assert next(child for child in actions.winfo_children()
                    if child.cget("text") == "Открыть бронь").cget("style") == "Accent.TButton"
        dialog.destroy()


@pytest.mark.parametrize("scale", (1.0, 1.25, 1.5))
def test_day_text_fits_booking_at_tk_scales(gui, scale):
    root, app, _ = gui
    original = float(root.tk.call("tk", "scaling"))
    root.tk.call("tk", "scaling", scale)
    try:
        app.show("calendar")
        screen = app.current_screen
        spin(root, lambda: not app.pending)
        screen.mode.set("День")
        start = datetime(2098, 6, 2, 10, tzinfo=LOCAL_ZONE)
        screen.day.delete(0, "end")
        screen.day.insert(0, format_date(start.date()))
        screen.tables = [Table(index, index, 4) for index in range(1, 15)]
        screen.bookings = [Booking(index, 1, index, start, start + timedelta(hours=1))
                           for index in range(1, 15)]
        screen._render()
        for booking in screen.bookings:
            items = screen.canvas.find_withtag(f"booking_{booking.id}")
            block = next(item for item in items if screen.canvas.type(item) == "rectangle")
            left, top, right, bottom = screen.canvas.coords(block)
            for item in items:
                if screen.canvas.type(item) == "text":
                    x1, y1, x2, y2 = screen.canvas.bbox(item)
                    assert left <= x1 <= x2 <= right
                    assert top <= y1 <= y2 <= bottom
    finally:
        root.tk.call("tk", "scaling", original)


def test_calendar_backend_and_clicks(gui, own_data, monkeypatch):
    root, app, _ = gui
    user = app.backend.create_user("Calendar Test", own_data.email)
    table = app.backend.create_table(own_data.number, 4)
    own_data.user_ids.add(user.id)
    own_data.table_ids.add(table.id)
    start = datetime(2098, 6, 2, 12, tzinfo=timezone.utc)
    booking = app.backend.create_booking(user.id, table.id, start, start + timedelta(hours=1))
    own_data.booking_ids.add(booking.id)
    app.show("calendar")
    screen = app.current_screen
    screen.day.delete(0, "end")
    screen.day.insert(0, format_date(start.astimezone(LOCAL_ZONE).date()))
    spin(root, lambda: not app.pending)
    screen._render()
    assert screen.canvas.find_withtag(f"booking_{booking.id}")
    labels = screen.table_filter.cget("values")
    screen.table_filter.set(next(value for value in labels if value.startswith(f"Столик №{table.number} ·")))
    screen._render()
    app.backend.change_booking_status(booking.id, "SEATED")
    screen.refresh()
    spin(root, lambda: not app.pending)
    assert screen.canvas.itemcget(screen.canvas.find_withtag(f"booking_{booking.id}")[0], "fill") == COLORS["SEATED"]
    screen.status_filter.set(STATUS_LABELS["CONFIRMED"])
    screen.status_filter.event_generate("<<ComboboxSelected>>")
    assert not screen.canvas.find_withtag(f"booking_{booking.id}")
    screen.status_filter.set(STATUS_LABELS["SEATED"])
    screen.status_filter.event_generate("<<ComboboxSelected>>")
    assert screen.canvas.find_withtag(f"booking_{booking.id}")
    screen.mode.set("День")
    screen.mode.event_generate("<<ComboboxSelected>>")
    assert screen.heading.cget("text") == format_date(start.astimezone(LOCAL_ZONE).date())
    navigation = screen.day.master
    buttons = {child.cget("text"): child for child in navigation.winfo_children() if hasattr(child, "invoke")}
    buttons["‹"].invoke()
    assert not screen.canvas.find_withtag(f"booking_{booking.id}")
    buttons["›"].invoke()
    assert screen.canvas.find_withtag(f"booking_{booking.id}")
    buttons["Сегодня"].invoke()
    assert screen.day.get() == format_date(datetime.now(LOCAL_ZONE).date())
    screen.day.delete(0, "end")
    screen.day.insert(0, format_date(start.astimezone(LOCAL_ZONE).date()))
    screen.day.entry.focus_force()
    screen.day.entry.event_generate("<KeyRelease>", keysym="1")
    root.update()
    assert screen.canvas.find_withtag(f"booking_{booking.id}")
    screen.day.delete(0, "end")
    screen.day.insert(0, "bad")
    screen.day.entry.event_generate("<KeyRelease>", keysym="1")
    root.update()
    assert not screen.canvas.find_withtag(f"booking_{booking.id}")
    assert screen.heading.cget("text") == "Некорректная дата"
    screen.day.delete(0, "end")
    screen.day.insert(0, format_date(start.astimezone(LOCAL_ZONE).date()))
    screen.day.entry.event_generate("<KeyRelease>", keysym="1")
    root.update()
    screen.canvas.yview_moveto(0.6)
    root.update()
    block = screen.canvas.find_withtag(f"booking_{booking.id}")[0]
    x1, y1, x2, y2 = screen.canvas.coords(block)
    screen.canvas.event_generate("<Button-1>", x=int((x1 + x2) / 2 - screen.canvas.canvasx(0)),
                                 y=int((y1 + y2) / 2 - screen.canvas.canvasy(0)))
    spin(root, lambda: app.current_screen is not screen and not app.pending)
    assert app.current_screen.view.selection() == (str(booking.id),)
    app.show("calendar")
    screen = app.current_screen
    spin(root, lambda: not app.pending)
    screen.day.delete(0, "end")
    screen.day.insert(0, format_date(start.astimezone(LOCAL_ZONE).date()))
    screen._render()
    calls = []
    monkeypatch.setattr(app, "show", lambda name, **kwargs: calls.append((name, kwargs)))
    screen.table_filter.set(next(value for value in screen.table_filter.cget("values")
                                 if value.startswith(f"Столик №{table.number} ·")))
    screen._render()
    screen.canvas.yview_moveto(0.7)
    root.update()
    screen.canvas.event_generate("<Button-1>", x=18, y=int(17 * 56 - screen.canvas.canvasy(0)))
    assert calls[-1][0] == "bookings"
    assert calls[-1][1]["prefill"]["table_id"] == table.id

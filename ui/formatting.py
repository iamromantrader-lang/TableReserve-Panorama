"""Локальное время Москвы и безопасные тексты ошибок интерфейса."""

import logging
import re
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pg8000.dbapi


LOGGER = logging.getLogger(__name__)
LOCAL_ZONE = ZoneInfo("Europe/Moscow")
DATE_FORMAT = "%d.%m.%Y"
DATE_HINT = "ДД.ММ.ГГГГ"
DB_ERROR_MESSAGES = {
    "23505": "Такая запись уже существует. Проверьте email, номер столика или интервал брони.",
    "23503": "Запись связана с другими данными или выбранный пользователь либо столик не найден.",
    "23514": "Недопустимые значения. Проверьте поля и время бронирования.",
    "23P01": "Столик занят в выбранное время.",
    "23502": "Заполните все обязательные поля.",
}
GENERIC_DB_ERROR = "Не удалось выполнить операцию. Проверьте подключение и повторите попытку."


def parse_date(date_text: str) -> date:
    """Проверить и разобрать календарную дату в формате ДД.ММ.ГГГГ."""
    LOGGER.info("formatting.parse_date")
    text = date_text.strip()
    try:
        if not re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", text):
            raise ValueError
        return datetime.strptime(text, DATE_FORMAT).date()
    except ValueError as exc:
        raise ValueError(f"Укажите дату {DATE_HINT}") from exc


def format_date(value: date) -> str:
    """Показать календарную дату в российском формате."""
    LOGGER.info("formatting.format_date")
    return value.strftime(DATE_FORMAT)


def parse_local(date_text: str, time_text: str) -> datetime:
    """Разобрать локальную дату и время и вернуть aware datetime."""
    LOGGER.info("formatting.parse_local")
    try:
        day = parse_date(date_text)
        if not re.fullmatch(r"[0-2][0-9]:[0-5][0-9]", time_text.strip()):
            raise ValueError
        value = datetime.strptime(f"{format_date(day)} {time_text.strip()}", f"{DATE_FORMAT} %H:%M")
    except (ValueError, OverflowError) as exc:
        raise ValueError(f"Укажите дату {DATE_HINT} и время ЧЧ:ММ") from exc
    first = value.replace(tzinfo=LOCAL_ZONE, fold=0)
    second = value.replace(tzinfo=LOCAL_ZONE, fold=1)
    if first.utcoffset() != second.utcoffset():
        raise ValueError("Локальное время неоднозначно или не существует в этой зоне")
    try:
        roundtrip = first.astimezone(timezone.utc).astimezone(LOCAL_ZONE).replace(tzinfo=None)
    except OverflowError as exc:
        raise ValueError("Дата вне допустимого диапазона") from exc
    if roundtrip != value:
        raise ValueError("Локальное время не существует в этой зоне")
    return first


def local_date(value: datetime) -> str:
    """Показать дату в часовом поясе Москвы."""
    LOGGER.info("formatting.local_date")
    try:
        return format_date(value.astimezone(LOCAL_ZONE))
    except OverflowError as exc:
        raise ValueError("Дата вне допустимого диапазона") from exc


def local_time(value: datetime) -> str:
    """Показать время в часовом поясе Москвы."""
    LOGGER.info("formatting.local_time")
    try:
        return value.astimezone(LOCAL_ZONE).strftime("%H:%M")
    except OverflowError as exc:
        raise ValueError("Дата вне допустимого диапазона") from exc


def local_stamp(value: datetime) -> str:
    """Показать дату и время по Москве."""
    LOGGER.info("formatting.local_stamp")
    try:
        return value.astimezone(LOCAL_ZONE).strftime(f"{DATE_FORMAT} %H:%M")
    except OverflowError as exc:
        raise ValueError("Дата вне допустимого диапазона") from exc


def display_stamp(value: datetime) -> str:
    """Показать московское время, а на границе диапазона — исходное UTC."""
    LOGGER.info("formatting.display_stamp")
    try:
        return local_stamp(value)
    except ValueError:
        return value.astimezone(timezone.utc).strftime(f"{DATE_FORMAT} %H:%M UTC")


def display_date(value: datetime) -> str:
    """Вернуть дату для фильтра с UTC резервом на границе диапазона."""
    LOGGER.info("formatting.display_date")
    try:
        return local_date(value)
    except ValueError:
        return format_date(value.astimezone(timezone.utc))


def friendly_error(error: Exception, *, duplicate_message: str | None = None) -> str:
    """Показать понятную ошибку, не раскрывая SQL или параметры."""
    LOGGER.info("formatting.friendly_error")
    if isinstance(error, ValueError):
        return str(error)
    if isinstance(error, pg8000.dbapi.DatabaseError):
        details = error.args[0] if error.args else None
        state = details.get("C") if isinstance(details, dict) else None
        if state == "23505" and duplicate_message is not None:
            return duplicate_message
        return DB_ERROR_MESSAGES.get(state, GENERIC_DB_ERROR) if isinstance(state, str) else GENERIC_DB_ERROR
    if isinstance(error, RuntimeError):
        return str(error)
    return GENERIC_DB_ERROR


def places(count: int) -> str:
    """Вернуть число мест с правильным русским склонением."""
    tail = count % 100
    word = "место" if tail % 10 == 1 and tail != 11 else "места" if tail % 10 in (2, 3, 4) and tail not in (12, 13, 14) else "мест"
    return f"{count} {word}"

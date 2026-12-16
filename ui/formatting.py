"""Локальное время Москвы и безопасные тексты ошибок интерфейса."""

import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pg8000.dbapi


LOGGER = logging.getLogger(__name__)
LOCAL_ZONE = ZoneInfo("Europe/Moscow")
DB_ERROR_MESSAGES = {
    "23505": "Такая запись уже существует. Проверьте email, номер столика или интервал брони.",
    "23503": "Запись связана с другими данными или выбранный пользователь либо столик не найден.",
    "23514": "Недопустимые значения. Проверьте поля и время бронирования.",
    "23P01": "Столик занят в выбранное время.",
    "23502": "Заполните все обязательные поля.",
}
GENERIC_DB_ERROR = "Не удалось выполнить операцию. Проверьте подключение и повторите попытку."


def parse_local(date_text: str, time_text: str) -> datetime:
    """Разобрать локальную дату и время и вернуть aware datetime."""
    LOGGER.info("formatting.parse_local")
    try:
        value = datetime.strptime(f"{date_text.strip()} {time_text.strip()}", "%Y-%m-%d %H:%M")
    except (ValueError, OverflowError) as exc:
        raise ValueError("Укажите дату ГГГГ-ММ-ДД и время ЧЧ:ММ") from exc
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
        return value.astimezone(LOCAL_ZONE).strftime("%Y-%m-%d")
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
        return value.astimezone(LOCAL_ZONE).strftime("%d.%m.%Y %H:%M")
    except OverflowError as exc:
        raise ValueError("Дата вне допустимого диапазона") from exc


def display_stamp(value: datetime) -> str:
    """Показать московское время, а на границе диапазона — исходное UTC."""
    LOGGER.info("formatting.display_stamp")
    try:
        return local_stamp(value)
    except ValueError:
        return value.astimezone(timezone.utc).strftime("%d.%m.%Y %H:%M UTC")


def display_date(value: datetime) -> str:
    """Вернуть дату для фильтра с UTC резервом на границе диапазона."""
    LOGGER.info("formatting.display_date")
    try:
        return local_date(value)
    except ValueError:
        return value.astimezone(timezone.utc).strftime("%Y-%m-%d")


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

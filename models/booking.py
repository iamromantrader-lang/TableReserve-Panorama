"""Модель бронирования и правила временного интервала."""

import logging
from dataclasses import dataclass
from datetime import datetime, timezone


LOGGER = logging.getLogger(__name__)

STATUS_LABELS = {
    "PENDING": "Ожидает подтверждения", "CONFIRMED": "Подтверждена",
    "SEATED": "Гости прибыли", "COMPLETED": "Завершена",
    "CANCELLED": "Отменена", "NO_SHOW": "Неявка",
}
BLOCKING_STATUSES = ("PENDING", "CONFIRMED", "SEATED")
STATUS_TRANSITIONS = {
    "PENDING": ("CONFIRMED", "CANCELLED", "NO_SHOW"),
    "CONFIRMED": ("SEATED", "CANCELLED", "NO_SHOW"),
    "SEATED": ("COMPLETED",),
    "COMPLETED": (), "CANCELLED": (), "NO_SHOW": (),
}


def utc_interval(start_at: datetime, end_at: datetime) -> tuple[datetime, datetime]:
    """Вернуть полуоткрытый интервал в UTC или отклонить неверные даты."""
    if not isinstance(start_at, datetime) or not isinstance(end_at, datetime):
        raise ValueError("Начало и конец должны быть datetime")
    if start_at.tzinfo is None or end_at.tzinfo is None:
        raise ValueError("Начало и конец должны содержать часовой пояс")
    if start_at.utcoffset() is None or end_at.utcoffset() is None:
        raise ValueError("Начало и конец должны содержать часовой пояс")
    try:
        start, end = start_at.astimezone(timezone.utc), end_at.astimezone(timezone.utc)
    except OverflowError as exc:
        raise ValueError("Дата вне допустимого диапазона") from exc
    if start >= end:
        raise ValueError("Начало бронирования должно быть раньше конца")
    return start, end


@dataclass(frozen=True, slots=True)
class Booking:
    """Бронирование одного стола пользователем на интервал [start, end)."""

    id: int
    user_id: int
    table_id: int
    start_at: datetime
    end_at: datetime
    status: str = "CONFIRMED"

    def __post_init__(self) -> None:
        """Проверить ссылки и привести даты к UTC."""
        LOGGER.info("Booking.__post_init__")
        if min(self.id, self.user_id, self.table_id) <= 0:
            raise ValueError("Идентификаторы бронирования должны быть положительными")
        if self.status not in STATUS_LABELS:
            raise ValueError("Недопустимый статус бронирования")
        start, end = utc_interval(self.start_at, self.end_at)
        object.__setattr__(self, "start_at", start)
        object.__setattr__(self, "end_at", end)

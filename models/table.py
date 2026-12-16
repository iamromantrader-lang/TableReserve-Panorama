"""Модель ресторанного стола и проверка его полей."""

import logging
from dataclasses import dataclass


LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Table:
    """Ресторанный стол с номером и вместимостью."""

    id: int
    number: int
    capacity: int

    def __post_init__(self) -> None:
        """Проверить положительные идентификатор, номер и вместимость."""
        LOGGER.info("Table.__post_init__")
        if min(self.id, self.number, self.capacity) <= 0:
            raise ValueError("id, номер и вместимость стола должны быть положительными")

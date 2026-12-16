"""Модель пользователя и проверка его полей."""

import logging
import re
from dataclasses import dataclass


LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class User:
    """Пользователь приложения."""

    id: int
    name: str
    email: str

    def __post_init__(self) -> None:
        """Проверить обязательные значения без доступа к базе."""
        LOGGER.info("User.__post_init__")
        if self.id <= 0 or not self.name.strip() or not self.email.strip():
            raise ValueError("У пользователя должны быть id, имя и email")
        if len(self.name) > 200 or len(self.email) > 320 or "@" not in self.email:
            raise ValueError("Недопустимые имя или email")

    @classmethod
    def validate_input(cls, name: str, email: str) -> None:
        """Проверить новый адрес, не запрещая чтение старых записей базы."""
        LOGGER.info("User.validate_input")
        cls(1, name, email)
        if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email.strip()) is None:
            raise ValueError("Недопустимые имя или email")

"""Безопасное преобразование ошибок PostgreSQL в сообщения интерфейса."""

import pg8000.dbapi
import pytest

from ui.formatting import friendly_error


@pytest.mark.parametrize(("state", "fragment"), [
    ("23505", "уже существует"),
    ("23503", "связана"),
    ("23P01", "занят"),
])
def test_known_sqlstate_has_safe_specific_message(state, fragment):
    """Известный SQLSTATE даёт полезное сообщение без данных запроса."""
    marker = "PRIVATE-DB-DETAIL-7f6c"
    error = pg8000.dbapi.DatabaseError({"C": state, "M": marker, "D": marker})
    message = friendly_error(error)
    assert fragment in message
    assert marker not in message
    assert state not in message


@pytest.mark.parametrize("details", [
    {"C": "99999", "M": "PRIVATE-DB-DETAIL-7f6c"},
    {"M": "PRIVATE-DB-DETAIL-7f6c"},
    "PRIVATE-DB-DETAIL-7f6c",
])
def test_unknown_sqlstate_uses_safe_fallback(details):
    """Неизвестный или неполный ответ БД не раскрывает детали."""
    message = friendly_error(pg8000.dbapi.DatabaseError(details))
    assert "Не удалось выполнить операцию" in message
    assert "PRIVATE-DB-DETAIL-7f6c" not in message


def test_duplicate_email_message_only_for_unique_violation():
    """Текст для email применяется лишь к нарушению уникальности."""
    duplicate = pg8000.dbapi.DatabaseError({"C": "23505", "M": "PRIVATE-DB-DETAIL-7f6c"})
    other = pg8000.dbapi.DatabaseError({"C": "23503", "M": "PRIVATE-DB-DETAIL-7f6c"})
    message = "Пользователь с таким email уже существует."
    assert friendly_error(duplicate, duplicate_message=message) == message
    assert friendly_error(other, duplicate_message=message) != message

"""тесты подключения к базе"""
from sqlmodel import Session

from app.db import get_session


def test_get_session_yields_and_closes_session() -> None:
    """get_session отдает сессию и закрывает ее в конце"""
    generator = get_session()
    session = next(generator)
    assert isinstance(session, Session)
    generator.close()


def test_health_db(client) -> None:
    """эндпоинт /health/db отвечает ok"""
    assert client.get("/health/db").json() == {"db": "ok"}

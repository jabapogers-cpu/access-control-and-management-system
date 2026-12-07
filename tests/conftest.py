"""общие настройки для тестов

тесты работают на временной базе sqlite в памяти,
поэтому настоящий postgres они не трогают
"""
import os

# это нужно сделать до импорта приложения
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["SECRET_KEY"] = "test-secret-key-only-for-tests-0123456789"

import uuid
from collections.abc import Callable, Iterator
from datetime import date, datetime, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

import app.security as security
from app.clickhouse import get_event_store, to_aware
from app.db import get_session
from app.events import AccessEvent
from app.main import app
from app.messaging import get_publisher
from app.models import Role, User
from app.storage import get_storage

# в тестах пароли хэшируются быстрее
security.BCRYPT_ROUNDS = 4

PASSWORD = "Password123"


class FakeStorage:
    """подделка хранилища фотографий: файлы лежат в обычном словаре"""

    def __init__(self) -> None:
        """создает пустое хранилище"""
        self.files: dict[str, bytes] = {}
        self.broken = False  # если true, хранилище «не работает»

    def upload(self, key: str, data: bytes, content_type: str) -> None:
        """сохраняет файл"""
        if self.broken:
            raise RuntimeError("хранилище недоступно")
        self.files[key] = data

    def download(self, key: str) -> bytes:
        """возвращает файл"""
        if self.broken:
            raise RuntimeError("хранилище недоступно")
        return self.files[key]

    def delete(self, key: str) -> None:
        """удаляет файл"""
        if self.broken:
            raise RuntimeError("хранилище недоступно")
        self.files.pop(key, None)


class FakePublisher:
    """подделка очереди: события лежат в списке, как будто event-logger сразу записал их в журнал"""

    def __init__(self) -> None:
        """создает пустую очередь"""
        self.events: list[AccessEvent] = []
        self.broken = False  # если true, очередь «не работает»

    def publish(self, event: AccessEvent) -> None:
        """принимает событие"""
        if self.broken:
            raise RuntimeError("очередь недоступна")
        self.events.append(event)


class InMemoryEventStore:
    """подделка журнала clickhouse: читает события из fakepublisher с теми же правилами фильтров"""

    def __init__(self, publisher: FakePublisher) -> None:
        """запоминает очередь, из которой берет события"""
        self.publisher = publisher

    def search(
        self,
        employee_id: uuid.UUID | None,
        access_point_id: uuid.UUID | None,
        result: str | None,
        method: str | None,
        date_from: datetime | None,
        date_to: datetime | None,
        limit: int,
        offset: int,
    ) -> tuple[list[AccessEvent], int]:
        """ищет события по фильтрам (новые сверху)"""
        items = []
        for event in self.publisher.events:
            if employee_id and event.employee_id != employee_id:
                continue
            if access_point_id and event.access_point_id != access_point_id:
                continue
            if result and event.result != result:
                continue
            if method and event.method != method:
                continue
            if date_from and event.occurred_at < to_aware(date_from):
                continue
            if date_to and event.occurred_at > to_aware(date_to):
                continue
            items.append(event)
        items.sort(key=lambda e: (-e.occurred_at.timestamp(), str(e.event_id)))
        return items[offset : offset + limit], len(items)

    def attendance(
        self,
        date_from: date,
        date_to: date,
        employee_id: uuid.UUID | None,
    ) -> list[dict[str, Any]]:
        """считает первый и последний разрешенный проход по дням и сотрудникам"""
        groups: dict[tuple[date, uuid.UUID], list[AccessEvent]] = {}
        for event in self.publisher.events:
            if event.result != "granted" or event.employee_id is None:
                continue
            day = event.occurred_at.astimezone(timezone.utc).date()
            if not (date_from <= day <= date_to):
                continue
            if employee_id and event.employee_id != employee_id:
                continue
            groups.setdefault((day, event.employee_id), []).append(event)
        rows = []
        for (day, emp_id), events in sorted(groups.items(), key=lambda item: (item[0][0], str(item[0][1]))):
            times = [e.occurred_at for e in events]
            rows.append(
                {
                    "day": day,
                    "employee_id": emp_id,
                    "first_pass": min(times),
                    "last_pass": max(times),
                    "passes": len(events),
                }
            )
        return rows


@pytest.fixture(autouse=True)
def publisher() -> Iterator[FakePublisher]:
    """подставляет поддельную очередь и журнал, чтобы тесты не ходили в настоящие rabbitmq и clickhouse"""
    fake = FakePublisher()
    app.dependency_overrides[get_publisher] = lambda: fake
    app.dependency_overrides[get_event_store] = lambda: InMemoryEventStore(fake)
    yield fake
    app.dependency_overrides.pop(get_publisher, None)
    app.dependency_overrides.pop(get_event_store, None)


@pytest.fixture(autouse=True)
def storage() -> Iterator[FakeStorage]:
    """подставляет поддельное хранилище, чтобы тесты не ходили в настоящий minio"""
    fake = FakeStorage()
    app.dependency_overrides[get_storage] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_storage, None)


@pytest.fixture
def engine() -> Iterator[Engine]:
    """создает пустую временную базу и подменяет ею postgres"""
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(test_engine)

    def override_get_session() -> Iterator[Session]:
        """отдает сессию временной базы"""
        with Session(test_engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    yield test_engine
    app.dependency_overrides.clear()


@pytest.fixture
def add_user(engine: Engine) -> Callable[..., None]:
    """возвращает функцию, которая создает пользователя в базе"""

    def add(username: str, password: str, role_name: str) -> None:
        """создает роль (если ее нет) и пользователя с этой ролью"""
        with Session(engine) as session:
            role = session.exec(select(Role).where(Role.name == role_name)).first()
            if role is None:
                role = Role(name=role_name)
                session.add(role)
                session.commit()
                session.refresh(role)
            user = User(
                username=username,
                password_hash=security.hash_password(password),
                role_id=role.id,
            )
            session.add(user)
            session.commit()

    return add


@pytest.fixture
def anon_client(engine: Engine) -> TestClient:
    """клиент без авторизации"""
    return TestClient(app)


@pytest.fixture
def make_client(engine: Engine, add_user: Callable[..., None]) -> Callable[[str], TestClient]:
    """возвращает функцию, которая создает клиента, вошедшего под нужной ролью"""

    def make(role_name: str) -> TestClient:
        """создает пользователя с ролью, входит под ним и возвращает клиента"""
        username = f"{role_name}_user"
        add_user(username, PASSWORD, role_name)
        new_client = TestClient(app)
        response = new_client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": PASSWORD},
        )
        token = response.json()["access_token"]
        new_client.headers["Authorization"] = f"Bearer {token}"
        return new_client

    return make


@pytest.fixture
def client(make_client: Callable[[str], TestClient]) -> TestClient:
    """клиент, вошедший как администратор (его используют почти все тесты)"""
    return make_client("admin")


@pytest.fixture
def make_employee(client: TestClient) -> Callable[..., dict]:
    """возвращает функцию, которая создает сотрудника"""

    def make(name: str = "Сотрудник_1", position: str = "Инженер", hire_date: str = "2026-09-01") -> dict:
        """создает сотрудника через api и возвращает его данные"""
        response = client.post(
            "/api/v1/employees",
            json={"name": name, "position": position, "hire_date": hire_date},
        )
        assert response.status_code == 201
        return response.json()

    return make


@pytest.fixture
def device(client: TestClient) -> dict:
    """создает точку доступа и устройство на ней (в ответе есть api_key)"""
    access_point = client.post(
        "/api/v1/access-points",
        json={"name": "Турникет_1", "location": "Главный вход"},
    ).json()
    response = client.post(
        "/api/v1/devices",
        json={"access_point_id": access_point["id"], "device_type": "rfid_reader"},
    )
    assert response.status_code == 201
    return response.json()


@pytest.fixture
def bind_card(client: TestClient) -> Callable[..., dict]:
    """возвращает функцию, которая привязывает карту к сотруднику"""

    def bind(employee_id: str, card_uid: str = "04A1B2C3") -> dict:
        """привязывает карту через api и возвращает ее данные"""
        response = client.post(
            f"/api/v1/employees/{employee_id}/cards",
            json={"card_uid": card_uid},
        )
        assert response.status_code == 201
        return response.json()

    return bind

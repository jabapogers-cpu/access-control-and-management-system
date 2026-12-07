"""тесты сервисов

вместо настоящих репозиториев используются простые подделки,
которые хранят данные в обычных списках и словарях
"""
import uuid
from datetime import date

import pytest

from app.events import AccessEvent
from app.exceptions import (
    CardAlreadyBound,
    DeviceNotFound,
    EmployeeNotFound,
    EmptyCardUid,
    InvalidDeviceKey,
)
from app.models import Device, Employee, RfidCard
from app.schemas import EmployeeCreate
from app.security import hash_token
from app.services.access import AccessService
from app.services.cards import CardService
from app.services.employees import EmployeeService

KEY = "device-secret"


class FakeEmployees:
    """подделка репозитория сотрудников"""

    def __init__(self, *employees: Employee) -> None:
        """кладет сотрудников в словарь"""
        self.items = {employee.id: employee for employee in employees}

    def get(self, employee_id: uuid.UUID) -> Employee | None:
        """ищет сотрудника в словаре"""
        return self.items.get(employee_id)

    def save(self, employee: Employee) -> Employee:
        """сохраняет сотрудника в словаре"""
        self.items[employee.id] = employee
        return employee


class FakeCards:
    """подделка репозитория карт"""

    def __init__(self, *cards: RfidCard) -> None:
        """кладет карты в список"""
        self.items = list(cards)

    def get_by_uid(self, card_uid: str) -> RfidCard | None:
        """ищет карту по uid"""
        for card in self.items:
            if card.card_uid == card_uid:
                return card
        return None

    def save(self, card: RfidCard) -> RfidCard:
        """сохраняет карту в списке"""
        if card not in self.items:
            self.items.append(card)
        return card


class FakeDevices:
    """подделка репозитория устройств"""

    def __init__(self, device: Device) -> None:
        """запоминает единственное устройство"""
        self.device = device

    def get(self, device_id: uuid.UUID) -> Device | None:
        """возвращает устройство, если id совпал"""
        return self.device if device_id == self.device.id else None


class FakeRecorder:
    """подделка записи событий: просто запоминает события"""

    def __init__(self) -> None:
        """создает пустой список"""
        self.events: list[AccessEvent] = []

    def record(self, event: AccessEvent) -> None:
        """запоминает событие"""
        self.events.append(event)


def make_employee(status: str = "active") -> Employee:
    """создает сотрудника (в базу он не попадает)"""
    return Employee(name="Сотрудник_1", position="Инженер", hire_date=date(2026, 9, 1), status=status)


def make_access_service(
    employee_status: str = "active",
    card_status: str = "active",
    with_card: bool = True,
) -> tuple[AccessService, Device, Employee, FakeRecorder]:
    """собирает accessservice на подделках"""
    employee = make_employee(employee_status)
    cards = FakeCards(RfidCard(employee_id=employee.id, card_uid="AAAA", status=card_status)) if with_card else FakeCards()
    device = Device(access_point_id=uuid.uuid4(), device_type="rfid_reader", api_key_hash=hash_token(KEY))
    logs = FakeRecorder()
    service = AccessService(FakeDevices(device), cards, FakeEmployees(employee), logs)
    return service, device, employee, logs


# ----- проверка доступа по карте -----
def test_access_granted() -> None:
    """активный сотрудник с активной картой проходит, попытка пишется в журнал"""
    service, device, employee, logs = make_access_service()
    response = service.verify_card(device.id, KEY, "AAAA")
    assert response.allowed is True
    assert response.reason == "ok"
    assert [(e.employee_id, e.method, e.result) for e in logs.events] == [(employee.id, "card", "granted")]


def test_access_normalizes_uid() -> None:
    """uid с пробелами и маленькими буквами тоже подходит"""
    service, device, _, _ = make_access_service()
    assert service.verify_card(device.id, KEY, " aaaa ").allowed is True


def test_access_unknown_card() -> None:
    """неизвестная карта не проходит"""
    service, device, _, logs = make_access_service(with_card=False)
    response = service.verify_card(device.id, KEY, "AAAA")
    assert response.allowed is False
    assert response.reason == "unknown_card"
    assert [(e.employee_id, e.method, e.result) for e in logs.events] == [(None, "card", "denied")]


def test_access_blocked_card() -> None:
    """заблокированная карта не проходит"""
    service, device, _, _ = make_access_service(card_status="blocked")
    assert service.verify_card(device.id, KEY, "AAAA").reason == "card_blocked"


def test_access_blocked_employee() -> None:
    """заблокированный сотрудник не проходит"""
    service, device, _, _ = make_access_service(employee_status="blocked")
    assert service.verify_card(device.id, KEY, "AAAA").reason == "employee_blocked"


def test_access_wrong_key() -> None:
    """с неправильным ключом выбрасывается invaliddevicekey, журнал не меняется"""
    service, device, _, logs = make_access_service()
    with pytest.raises(InvalidDeviceKey):
        service.verify_card(device.id, "wrong", "AAAA")
    assert logs.events == []


def test_access_unknown_device() -> None:
    """неизвестное устройство дает devicenotfound"""
    service, _, _, _ = make_access_service()
    with pytest.raises(DeviceNotFound):
        service.verify_card(uuid.uuid4(), KEY, "AAAA")


# ----- сотрудники -----
def test_employee_create() -> None:
    """сервис создает сотрудника со статусом active"""
    service = EmployeeService(FakeEmployees(), FakeCards())
    employee = service.create(
        EmployeeCreate(name="Сотрудник_1", position="Инженер", hire_date=date(2026, 9, 1))
    )
    assert employee.status == "active"


def test_employee_set_status() -> None:
    """статус сотрудника меняется"""
    employee = make_employee()
    service = EmployeeService(FakeEmployees(employee), FakeCards())
    assert service.set_status(employee.id, "blocked").status == "blocked"


def test_employee_set_status_not_found() -> None:
    """если сотрудника нет, выбрасывается employeenotfound"""
    service = EmployeeService(FakeEmployees(), FakeCards())
    with pytest.raises(EmployeeNotFound):
        service.set_status(uuid.uuid4(), "blocked")


# ----- карты -----
def test_card_bind_duplicate() -> None:
    """одну и ту же карту нельзя привязать дважды"""
    employee = make_employee()
    service = CardService(FakeCards(), FakeEmployees(employee))
    service.bind(employee.id, "aaaa")
    with pytest.raises(CardAlreadyBound):
        service.bind(employee.id, " AAAA ")


def test_employee_create_with_card() -> None:
    """если передан card_uid, карта привязывается к новому сотруднику"""
    cards = FakeCards()
    service = EmployeeService(FakeEmployees(), cards)
    employee = service.create(
        EmployeeCreate(name="Сотрудник_1", position="Инженер", hire_date=date(2026, 9, 1), card_uid=" aaaa ")
    )
    assert cards.get_by_uid("AAAA").employee_id == employee.id


def test_employee_create_with_taken_card() -> None:
    """если карта уже занята, сотрудник не создается"""
    other = make_employee()
    employees = FakeEmployees()
    service = EmployeeService(employees, FakeCards(RfidCard(employee_id=other.id, card_uid="AAAA")))
    with pytest.raises(CardAlreadyBound):
        service.create(
            EmployeeCreate(name="Сотрудник_2", position="Инженер", hire_date=date(2026, 9, 1), card_uid="aaaa")
        )
    assert employees.items == {}


def test_employee_create_with_empty_card() -> None:
    """пустой card_uid не принимается"""
    service = EmployeeService(FakeEmployees(), FakeCards())
    with pytest.raises(EmptyCardUid):
        service.create(
            EmployeeCreate(name="Сотрудник_1", position="Инженер", hire_date=date(2026, 9, 1), card_uid="   ")
        )

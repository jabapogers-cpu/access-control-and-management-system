"""логика работы с сотрудниками"""
import uuid

from app.exceptions import CardAlreadyBound, EmployeeNotFound, EmptyCardUid
from app.models import Employee, RfidCard, now
from app.repositories.cards import CardRepository
from app.repositories.employees import EmployeeRepository
from app.schemas import EmployeeCreate, EmployeePage
from app.utils import fix_uid


def get_employee_or_raise(employees: EmployeeRepository, employee_id: uuid.UUID) -> Employee:
    """находит сотрудника, а если его нет, выбрасывает ошибку employeenotfound"""
    employee = employees.get(employee_id)
    if employee is None:
        raise EmployeeNotFound()
    return employee


class EmployeeService:
    """создание, поиск и блокировка сотрудников"""

    def __init__(self, employees: EmployeeRepository, cards: CardRepository) -> None:
        """запоминает репозитории сотрудников и карт"""
        self.employees = employees
        self.cards = cards

    def create(self, data: EmployeeCreate) -> Employee:
        """создает сотрудника, а если передан card_uid, сразу привязывает карту"""
        card_uid = None
        if data.card_uid is not None:
            card_uid = fix_uid(data.card_uid)
            if card_uid == "":
                raise EmptyCardUid()
            # проверяем карту до создания сотрудника, чтобы не осталось сотрудника без карты
            if self.cards.get_by_uid(card_uid) is not None:
                raise CardAlreadyBound()

        employee = self.employees.save(
            Employee(name=data.name, position=data.position, hire_date=data.hire_date)
        )
        if card_uid is not None:
            self.cards.save(RfidCard(employee_id=employee.id, card_uid=card_uid))
        return employee

    def get(self, employee_id: uuid.UUID) -> Employee:
        """возвращает сотрудника по id"""
        return get_employee_or_raise(self.employees, employee_id)

    def search(
        self,
        name: str | None,
        position: str | None,
        status: str | None,
        limit: int,
        offset: int,
    ) -> EmployeePage:
        """возвращает страницу сотрудников с учетом фильтров"""
        items, total = self.employees.search(name, position, status, limit, offset)
        return EmployeePage(items=items, total=total, limit=limit, offset=offset)

    def set_status(self, employee_id: uuid.UUID, status: str) -> Employee:
        """блокирует или разблокирует сотрудника"""
        employee = get_employee_or_raise(self.employees, employee_id)
        employee.status = status
        employee.updated_at = now()
        return self.employees.save(employee)

"""эндпоинты для работы с сотрудниками, тут только http"""
import uuid

from fastapi import APIRouter, Depends, Query
from sqlmodel import Session

from app.db import get_session
from app.deps import admin_only, admin_or_security
from app.models import Employee
from app.repositories.cards import CardRepository
from app.repositories.employees import EmployeeRepository
from app.schemas import (
    AccessStatus,
    EmployeeAccessUpdate,
    EmployeeCreate,
    EmployeePage,
    EmployeeRead,
)
from app.services.employees import EmployeeService

router = APIRouter(prefix="/api/v1/employees", tags=["employees"])


def get_employee_service(session: Session = Depends(get_session)) -> EmployeeService:
    """собирает сервис сотрудников из репозиториев"""
    return EmployeeService(EmployeeRepository(session), CardRepository(session))


@router.post("", response_model=EmployeeRead, status_code=201, dependencies=[admin_only])
def create_employee(
    data: EmployeeCreate,
    service: EmployeeService = Depends(get_employee_service),
) -> Employee:
    """создает нового сотрудника"""
    return service.create(data)


@router.get("", response_model=EmployeePage, dependencies=[admin_or_security])
def list_employees(
    name: str | None = None,
    position: str | None = None,
    status: AccessStatus | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    service: EmployeeService = Depends(get_employee_service),
) -> EmployeePage:
    """возвращает список сотрудников с фильтрами и постраничным выводом"""
    return service.search(name, position, status, limit, offset)


@router.get("/{employee_id}", response_model=EmployeeRead, dependencies=[admin_or_security])
def get_employee(
    employee_id: uuid.UUID,
    service: EmployeeService = Depends(get_employee_service),
) -> Employee:
    """возвращает одного сотрудника по id"""
    return service.get(employee_id)


@router.patch("/{employee_id}/access", response_model=EmployeeRead, dependencies=[admin_only])
def update_access(
    employee_id: uuid.UUID,
    data: EmployeeAccessUpdate,
    service: EmployeeService = Depends(get_employee_service),
) -> Employee:
    """блокирует или разблокирует сотрудника"""
    return service.set_status(employee_id, data.status)

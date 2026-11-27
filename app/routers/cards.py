"""эндпоинты для rfid-карт, тут только http"""
import uuid

from fastapi import APIRouter, Depends
from sqlmodel import Session

from app.db import get_session
from app.deps import admin_only, admin_or_security
from app.models import RfidCard
from app.repositories.cards import CardRepository
from app.repositories.employees import EmployeeRepository
from app.schemas import CardCreate, CardRead, CardStatusUpdate
from app.services.cards import CardService

router = APIRouter(prefix="/api/v1", tags=["cards"])


def get_card_service(session: Session = Depends(get_session)) -> CardService:
    """собирает сервис карт из репозиториев"""
    return CardService(CardRepository(session), EmployeeRepository(session))


@router.post(
    "/employees/{employee_id}/cards",
    response_model=CardRead,
    status_code=201,
    dependencies=[admin_only],
)
def bind_card(
    employee_id: uuid.UUID,
    data: CardCreate,
    service: CardService = Depends(get_card_service),
) -> RfidCard:
    """привязывает rfid-карту к сотруднику"""
    return service.bind(employee_id, data.card_uid)


@router.get(
    "/employees/{employee_id}/cards",
    response_model=list[CardRead],
    dependencies=[admin_or_security],
)
def list_employee_cards(
    employee_id: uuid.UUID,
    service: CardService = Depends(get_card_service),
) -> list[RfidCard]:
    """возвращает все карты сотрудника"""
    return service.list_for_employee(employee_id)


@router.patch("/cards/{card_uid}", response_model=CardRead, dependencies=[admin_only])
def update_card_status(
    card_uid: str,
    data: CardStatusUpdate,
    service: CardService = Depends(get_card_service),
) -> RfidCard:
    """блокирует или разблокирует карту (например, если ее потеряли)"""
    return service.set_status(card_uid, data.status)

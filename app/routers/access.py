"""проверка доступа по карте (сюда обращается турникет)"""
from fastapi import APIRouter, Depends, Header
from sqlmodel import Session

from app.db import get_session
from app.messaging import EventPublisher, get_publisher
from app.repositories.access_logs import AccessLogRepository
from app.repositories.cards import CardRepository
from app.repositories.devices import DeviceRepository
from app.repositories.employees import EmployeeRepository
from app.schemas import VerifyRequest, VerifyResponse
from app.services.access import AccessService
from app.services.recorder import EventRecorder

router = APIRouter(prefix="/api/v1/access", tags=["access"])


def get_access_service(
    session: Session = Depends(get_session),
    publisher: EventPublisher = Depends(get_publisher),
) -> AccessService:
    """собирает сервис проверки доступа из репозиториев и очереди"""
    return AccessService(
        DeviceRepository(session),
        CardRepository(session),
        EmployeeRepository(session),
        EventRecorder(publisher, AccessLogRepository(session)),
    )


@router.post("/verify", response_model=VerifyResponse)
def verify_card(
    data: VerifyRequest,
    x_device_key: str | None = Header(default=None),
    service: AccessService = Depends(get_access_service),
) -> VerifyResponse:
    """проверка карты на турникете, нужен ключ устройства в заголовке x-device-key"""
    return service.verify_card(data.device_id, x_device_key, data.card_uid)

"""журнал проходов"""
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query

from app.clickhouse import ClickHouseEventRepository, get_event_store
from app.deps import admin_or_security
from app.schemas import AccessMethod, AccessResult, EventPage
from app.services.events import EventService

router = APIRouter(prefix="/api/v1/events", tags=["events"])


def get_event_service(store: ClickHouseEventRepository = Depends(get_event_store)) -> EventService:
    """собирает сервис журнала из хранилища clickhouse"""
    return EventService(store)


@router.get("", response_model=EventPage, dependencies=[admin_or_security])
def list_events(
    employee_id: uuid.UUID | None = None,
    access_point_id: uuid.UUID | None = None,
    result: AccessResult | None = None,
    method: AccessMethod | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    service: EventService = Depends(get_event_service),
) -> EventPage:
    """возвращает журнал проходов с фильтрами (новые события сверху)"""
    return service.search(
        employee_id, access_point_id, result, method, date_from, date_to, limit, offset
    )

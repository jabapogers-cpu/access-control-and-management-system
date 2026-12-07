"""логика журнала проходов"""
import uuid
from datetime import datetime

from app.clickhouse import ClickHouseEventRepository
from app.schemas import EventPage, EventRead


class EventService:
    """просмотр журнала проходов"""

    def __init__(self, store: ClickHouseEventRepository) -> None:
        """запоминает хранилище журнала"""
        self.store = store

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
    ) -> EventPage:
        """возвращает страницу журнала с учетом фильтров"""
        events, total = self.store.search(
            employee_id, access_point_id, result, method, date_from, date_to, limit, offset
        )
        items = [
            EventRead(
                id=event.event_id,
                employee_id=event.employee_id,
                access_point_id=event.access_point_id,
                method=event.method,
                result=event.result,
                score=event.score,
                occurred_at=event.occurred_at,
            )
            for event in events
        ]
        return EventPage(items=items, total=total, limit=limit, offset=offset)

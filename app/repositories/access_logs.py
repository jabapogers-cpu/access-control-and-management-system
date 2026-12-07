"""буфер событий в postgres

обычно события идут через очередь в clickhouse, а сюда попадают только тогда,
когда очередь недоступна
"""
import uuid
from datetime import timezone

from sqlmodel import Session, col, select

from app.events import AccessEvent
from app.models import AccessLog


class AccessLogRepository:
    """сохраняет события в буфер, достает их оттуда и удаляет"""

    def __init__(self, session: Session) -> None:
        """запоминает сессию базы данных"""
        self.session = session

    def add(self, event: AccessEvent) -> None:
        """кладет событие в буфер (id записи равен id события, чтобы не было дублей)"""
        self.session.add(
            AccessLog(
                id=event.event_id,
                employee_id=event.employee_id,
                access_point_id=event.access_point_id,
                method=event.method,
                result=event.result,
                score=event.score,
                occurred_at=event.occurred_at,
            )
        )
        self.session.commit()

    def list_buffer(self, limit: int) -> list[AccessEvent]:
        """возвращает самые старые события из буфера"""
        rows = self.session.exec(
            select(AccessLog).order_by(col(AccessLog.occurred_at)).limit(limit)
        ).all()
        events = []
        for row in rows:
            occurred_at = row.occurred_at
            if occurred_at.tzinfo is None:
                occurred_at = occurred_at.replace(tzinfo=timezone.utc)
            events.append(
                AccessEvent(
                    employee_id=row.employee_id,
                    access_point_id=row.access_point_id,
                    method=row.method,
                    result=row.result,
                    score=row.score,
                    event_id=row.id,
                    occurred_at=occurred_at,
                )
            )
        return events

    def delete(self, event_ids: list[uuid.UUID]) -> None:
        """удаляет из буфера события, которые уже отправлены"""
        rows = self.session.exec(select(AccessLog).where(col(AccessLog.id).in_(event_ids))).all()
        for row in rows:
            self.session.delete(row)
        self.session.commit()

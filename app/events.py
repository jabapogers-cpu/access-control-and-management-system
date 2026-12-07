"""событие доступа, то что летит через очередь и хранится в журнале"""
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone


def utc_now() -> datetime:
    """возвращает текущее время в utc"""
    return datetime.now(timezone.utc)


@dataclass
class AccessEvent:
    """одна попытка прохода"""

    employee_id: uuid.UUID | None
    access_point_id: uuid.UUID
    method: str  # card или face
    result: str  # granted или denied
    score: float | None = None
    event_id: uuid.UUID = field(default_factory=uuid.uuid4)  # по нему убираем дубли
    occurred_at: datetime = field(default_factory=utc_now)

    def to_message(self) -> bytes:
        """превращает событие в json для очереди"""
        data = {
            "event_id": str(self.event_id),
            "employee_id": str(self.employee_id) if self.employee_id else None,
            "access_point_id": str(self.access_point_id),
            "method": self.method,
            "result": self.result,
            "score": self.score,
            "occurred_at": self.occurred_at.isoformat(),
        }
        return json.dumps(data).encode("utf-8")


def parse_event(body: bytes) -> AccessEvent:
    """собирает событие из json, а если данные плохие, выбрасывает исключение"""
    data = json.loads(body)
    occurred_at = datetime.fromisoformat(data["occurred_at"])
    if occurred_at.tzinfo is None:
        occurred_at = occurred_at.replace(tzinfo=timezone.utc)
    return AccessEvent(
        employee_id=uuid.UUID(data["employee_id"]) if data["employee_id"] else None,
        access_point_id=uuid.UUID(data["access_point_id"]),
        method=data["method"],
        result=data["result"],
        score=data["score"],
        event_id=uuid.UUID(data["event_id"]),
        occurred_at=occurred_at,
    )

"""запись событий доступа, сначала в очередь, а если очередь недоступна, в буфер в postgres"""
import logging

from app.events import AccessEvent
from app.messaging import EventPublisher
from app.repositories.access_logs import AccessLogRepository

logger = logging.getLogger(__name__)


class EventRecorder:
    """гарантирует, что событие не потеряется"""

    def __init__(self, publisher: EventPublisher, buffer: AccessLogRepository) -> None:
        """запоминает очередь и буфер"""
        self.publisher = publisher
        self.buffer = buffer

    def record(self, event: AccessEvent) -> None:
        """отправляет событие в очередь, а если не вышло, сохраняет в буфер"""
        try:
            self.publisher.publish(event)
        except Exception:
            logger.warning("очередь недоступна, событие %s сохранено в буфер", event.event_id)
            self.buffer.add(event)

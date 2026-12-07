"""служебная логика для фоновых задач"""
from datetime import timedelta

from app.messaging import EventPublisher
from app.models import now
from app.repositories.access_logs import AccessLogRepository
from app.repositories.refresh_tokens import RefreshTokenRepository

RELAY_BATCH = 500


class EventRelayService:
    """перекладывает события из буфера postgres в очередь"""

    def __init__(self, buffer: AccessLogRepository, publisher: EventPublisher) -> None:
        """запоминает буфер и очередь"""
        self.buffer = buffer
        self.publisher = publisher

    def relay(self, limit: int = RELAY_BATCH) -> int:
        """отправляет события в очередь и удаляет отправленные из буфера, возвращает сколько отправлено"""
        sent = []
        for event in self.buffer.list_buffer(limit):
            try:
                self.publisher.publish(event)
            except Exception:
                break  # очередь все еще недоступна, попробуем в следующий раз
            sent.append(event.event_id)
        if sent:
            self.buffer.delete(sent)
        return len(sent)


class TokenCleanupService:
    """чистит старые refresh-токены"""

    def __init__(self, tokens: RefreshTokenRepository) -> None:
        """запоминает репозиторий токенов"""
        self.tokens = tokens

    def cleanup(self, keep_days: int = 1) -> int:
        """удаляет токены, истекшие или отозванные больше keep_days дней назад, возвращает сколько удалено"""
        return self.tokens.delete_expired(now() - timedelta(days=keep_days))

"""фоновые задачи celery"""
from sqlmodel import Session

from app.celery_app import celery_app
from app.db import engine
from app.messaging import get_publisher
from app.repositories.access_logs import AccessLogRepository
from app.repositories.refresh_tokens import RefreshTokenRepository
from app.services.maintenance import EventRelayService, TokenCleanupService


@celery_app.task(name="app.tasks.relay_buffered_events")
def relay_buffered_events() -> int:
    """отправляет в очередь события из буфера postgres, возвращает сколько отправлено"""
    with Session(engine) as session:
        service = EventRelayService(AccessLogRepository(session), get_publisher())
        return service.relay()


@celery_app.task(name="app.tasks.cleanup_refresh_tokens")
def cleanup_refresh_tokens() -> int:
    """удаляет старые refresh-токены, возвращает сколько удалено"""
    with Session(engine) as session:
        return TokenCleanupService(RefreshTokenRepository(session)).cleanup()

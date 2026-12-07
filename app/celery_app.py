"""настройка celery для фоновых задач (брокер redis)"""
from celery import Celery
from celery.schedules import crontab

from app.config import settings

celery_app = Celery("skud", broker=settings.redis_url, include=["app.tasks"])

celery_app.conf.update(
    timezone="UTC",
    beat_schedule={
        # каждую минуту пробуем отправить в очередь события, которые копились в буфере
        "relay-buffered-events": {
            "task": "app.tasks.relay_buffered_events",
            "schedule": 60.0,
        },
        # раз в сутки ночью чистим старые refresh-токены
        "cleanup-refresh-tokens": {
            "task": "app.tasks.cleanup_refresh_tokens",
            "schedule": crontab(hour=3, minute=0),
        },
    },
)

"""очередь событий на rabbitmq"""
import threading
from typing import Any

import pika

from app.config import settings
from app.events import AccessEvent

QUEUE = "access_events"
DEAD_QUEUE = "access_events.dead"  # сюда падают сообщения, которые нельзя разобрать


def declare_queues(channel: Any) -> None:
    """создает очереди (если их еще нет), одинаково для того кто пишет и для того кто читает"""
    channel.queue_declare(queue=DEAD_QUEUE, durable=True)
    channel.queue_declare(
        queue=QUEUE,
        durable=True,
        arguments={"x-dead-letter-exchange": "", "x-dead-letter-routing-key": DEAD_QUEUE},
    )


class EventPublisher:
    """отправляет события в очередь, соединение открыто постоянно и при обрыве открывается заново"""

    def __init__(self) -> None:
        """готовит замок и пустое соединение"""
        self.lock = threading.Lock()  # запросы идут из разных потоков, а соединение одно
        self.connection: Any = None
        self.channel: Any = None

    def connect(self) -> None:
        """открывает соединение и канал с подтверждением доставки"""
        params = pika.URLParameters(settings.rabbitmq_url)
        params.connection_attempts = 1
        params.socket_timeout = 2
        self.connection = pika.BlockingConnection(params)
        self.channel = self.connection.channel()
        declare_queues(self.channel)
        self.channel.confirm_delivery()  # брокер подтверждает, что сообщение принято

    def close(self) -> None:
        """закрывает соединение, если оно открыто"""
        try:
            if self.connection is not None and not self.connection.is_closed:
                self.connection.close()
        except Exception:
            pass  # соединение и так сломано
        self.connection = None
        self.channel = None

    def publish(self, event: AccessEvent) -> None:
        """кладет событие в очередь, две попытки (вторая с новым соединением), потом ошибка"""
        with self.lock:
            for attempt in (1, 2):
                try:
                    if self.channel is None or self.channel.is_closed:
                        self.connect()
                    self.channel.basic_publish(
                        exchange="",
                        routing_key=QUEUE,
                        body=event.to_message(),
                        properties=pika.BasicProperties(
                            delivery_mode=2,  # сообщение сохраняется на диск
                            content_type="application/json",
                            message_id=str(event.event_id),
                        ),
                        mandatory=True,
                    )
                    return
                except Exception:
                    self.close()
                    if attempt == 2:
                        raise


_publisher: EventPublisher | None = None


def get_publisher() -> EventPublisher:
    """дает один общий объект для отправки событий (в тестах подменяется)"""
    global _publisher
    if _publisher is None:
        _publisher = EventPublisher()
    return _publisher

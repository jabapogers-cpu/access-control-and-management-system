"""сервис event-logger, читает очередь событий и пишет их в clickhouse

это отдельный процесс (отдельный контейнер), его можно запускать в нескольких копиях,
тогда сообщения из очереди разбираются между ними
"""
import logging
import time
from typing import Any

from app.clickhouse import ClickHouseEventRepository, get_event_store
from app.events import AccessEvent, parse_event
from app.messaging import QUEUE, declare_queues

logger = logging.getLogger("event_logger")

BATCH_SIZE = 100  # сколько событий записываем в clickhouse за один раз
FLUSH_SECONDS = 1.0  # если сообщений мало, пишем то что накопилось раз в секунду
RETRY_SECONDS = 5.0  # пауза, если clickhouse не отвечает


def flush_batch(
    channel: Any,
    store: ClickHouseEventRepository,
    batch: list[tuple[int, AccessEvent]],
    retry_pause: float = RETRY_SECONDS,
) -> None:
    """записывает накопленные события в clickhouse и подтверждает их в очереди"""
    if not batch:
        return
    try:
        store.insert([event for _, event in batch])
    except Exception:
        # не записали, возвращаем сообщения в очередь, они не пропадут
        logger.exception("не удалось записать %s событий, вернули в очередь", len(batch))
        for tag, _ in batch:
            channel.basic_nack(tag, requeue=True)
        time.sleep(retry_pause)
        return
    for tag, _ in batch:
        channel.basic_ack(tag)  # подтверждаем только после успешной записи


def consume_events(
    channel: Any,
    store: ClickHouseEventRepository,
    batch_size: int = BATCH_SIZE,
    retry_pause: float = RETRY_SECONDS,
) -> None:
    """читает сообщения из очереди пачками и записывает в clickhouse"""
    batch: list[tuple[int, AccessEvent]] = []
    for method, _properties, body in channel.consume(QUEUE, inactivity_timeout=FLUSH_SECONDS):
        if method is None:
            # за секунду ничего не пришло, записываем то что накопилось
            flush_batch(channel, store, batch, retry_pause)
            batch = []
            continue
        try:
            event = parse_event(body)
        except Exception:
            # сообщение нельзя разобрать, отправляем в очередь access_events.dead
            logger.warning("плохое сообщение отправлено в dead-letter очередь")
            channel.basic_nack(method.delivery_tag, requeue=False)
            continue
        batch.append((method.delivery_tag, event))
        if len(batch) >= batch_size:
            flush_batch(channel, store, batch, retry_pause)
            batch = []
    flush_batch(channel, store, batch, retry_pause)


def run() -> None:  # pragma: no cover  (нужен настоящий rabbitmq)
    """подключается к очереди и работает бесконечно, при обрыве соединения подключается заново"""
    import pika

    from app.config import settings

    while True:
        try:
            store = get_event_store()
            connection = pika.BlockingConnection(pika.URLParameters(settings.rabbitmq_url))
            channel = connection.channel()
            declare_queues(channel)
            channel.basic_qos(prefetch_count=BATCH_SIZE * 2)
            logger.info("event-logger запущен, жду события")
            consume_events(channel, store)
        except KeyboardInterrupt:
            break
        except Exception:
            logger.exception("потеряна связь с rabbitmq или clickhouse, повтор через %s секунд", RETRY_SECONDS)
            time.sleep(RETRY_SECONDS)


def main() -> None:  # pragma: no cover  (точка входа)
    """точка входа: python -m app.workers.event_logger"""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    run()


if __name__ == "__main__":  # pragma: no cover
    main()

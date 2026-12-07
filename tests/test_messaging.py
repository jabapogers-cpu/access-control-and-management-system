"""тесты отправки событий в rabbitmq (настоящий rabbitmq подменяется подделкой)"""
import uuid

import pytest

import app.messaging as messaging
from app.events import AccessEvent
from app.messaging import DEAD_QUEUE, QUEUE, EventPublisher, declare_queues, get_publisher


class FakeChannel:
    """подделка канала rabbitmq"""

    def __init__(self, fail_publish: bool = False) -> None:
        """запоминает, должна ли отправка падать"""
        self.is_closed = False
        self.fail_publish = fail_publish
        self.declared: list[tuple] = []
        self.published: list[tuple] = []
        self.confirm_enabled = False

    def queue_declare(self, queue: str, durable: bool, arguments: dict | None = None) -> None:
        """запоминает создание очереди"""
        self.declared.append((queue, durable, arguments))

    def confirm_delivery(self) -> None:
        """включает подтверждения"""
        self.confirm_enabled = True

    def basic_publish(self, exchange: str, routing_key: str, body: bytes, properties, mandatory: bool) -> None:
        """запоминает отправленное сообщение или падает"""
        if self.fail_publish:
            raise RuntimeError("соединение оборвалось")
        self.published.append((routing_key, body, properties, mandatory))


class FakeConnection:
    """подделка соединения"""

    def __init__(self, channel: FakeChannel) -> None:
        """запоминает канал"""
        self._channel = channel
        self.is_closed = False

    def channel(self) -> FakeChannel:
        """отдает канал"""
        return self._channel

    def close(self) -> None:
        """закрывает соединение"""
        self.is_closed = True


def patch_connections(monkeypatch, channels: list[FakeChannel]) -> list[FakeConnection]:
    """подставляет подделку вместо pika.blockingconnection, каждое соединение получает следующий канал"""
    made: list[FakeConnection] = []

    def factory(params) -> FakeConnection:
        """создает подделку соединения"""
        connection = FakeConnection(channels[len(made)])
        made.append(connection)
        return connection

    monkeypatch.setattr(messaging.pika, "BlockingConnection", factory)
    return made


def make_event() -> AccessEvent:
    """делает событие"""
    return AccessEvent(employee_id=None, access_point_id=uuid.uuid4(), method="card", result="denied")


def test_declare_queues_creates_dead_letter_setup() -> None:
    """основная очередь привязана к очереди для плохих сообщений"""
    channel = FakeChannel()
    declare_queues(channel)
    assert (DEAD_QUEUE, True, None) in channel.declared
    main = next(item for item in channel.declared if item[0] == QUEUE)
    assert main[1] is True
    assert main[2]["x-dead-letter-routing-key"] == DEAD_QUEUE


def test_publish_sends_persistent_message(monkeypatch) -> None:
    """сообщение отправляется сохраняемым, с подтверждением доставки"""
    channel = FakeChannel()
    patch_connections(monkeypatch, [channel])
    event = make_event()

    EventPublisher().publish(event)

    assert channel.confirm_enabled is True
    routing_key, body, properties, mandatory = channel.published[0]
    assert routing_key == QUEUE
    assert body == event.to_message()
    assert properties.delivery_mode == 2
    assert properties.message_id == str(event.event_id)
    assert mandatory is True


def test_publish_reuses_connection(monkeypatch) -> None:
    """соединение открывается один раз и используется для следующих сообщений"""
    channel = FakeChannel()
    made = patch_connections(monkeypatch, [channel])
    publisher = EventPublisher()

    publisher.publish(make_event())
    publisher.publish(make_event())

    assert len(made) == 1
    assert len(channel.published) == 2


def test_publish_reconnects_after_failure(monkeypatch) -> None:
    """если соединение оборвалось, вторая попытка идет через новое соединение"""
    broken, healthy = FakeChannel(fail_publish=True), FakeChannel()
    made = patch_connections(monkeypatch, [broken, healthy])

    EventPublisher().publish(make_event())

    assert len(made) == 2
    assert made[0].is_closed is True
    assert len(healthy.published) == 1


def test_publish_raises_when_both_attempts_fail(monkeypatch) -> None:
    """если обе попытки неудачны, ошибка уходит вызывающему (он сохранит событие в буфер)"""
    patch_connections(monkeypatch, [FakeChannel(fail_publish=True), FakeChannel(fail_publish=True)])
    with pytest.raises(RuntimeError):
        EventPublisher().publish(make_event())


def test_publish_raises_when_connect_fails(monkeypatch) -> None:
    """если rabbitmq вообще не отвечает, тоже будет ошибка"""

    def broken_factory(params) -> None:
        """имитирует отказ подключения"""
        raise ConnectionError("rabbitmq недоступен")

    monkeypatch.setattr(messaging.pika, "BlockingConnection", broken_factory)
    with pytest.raises(ConnectionError):
        EventPublisher().publish(make_event())


def test_close_without_connection_is_safe() -> None:
    """закрытие без соединения не падает"""
    EventPublisher().close()


def test_get_publisher_is_singleton(monkeypatch) -> None:
    """get_publisher всегда отдает один и тот же объект"""
    monkeypatch.setattr(messaging, "_publisher", None)
    assert get_publisher() is get_publisher()

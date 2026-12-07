"""тесты сервиса event-logger: чтение очереди и запись в журнал"""
import uuid
from collections.abc import Iterator
from typing import Any

import pytest

from app.events import AccessEvent, parse_event
from app.workers.event_logger import consume_events, flush_batch


class FakeMethod:
    """подделка метаданных сообщения"""

    def __init__(self, tag: int) -> None:
        """запоминает номер сообщения"""
        self.delivery_tag = tag


class FakeChannel:
    """подделка канала rabbitmq: отдает готовые сообщения и запоминает подтверждения"""

    def __init__(self, messages: list[tuple[Any, Any, Any]]) -> None:
        """запоминает сообщения"""
        self.messages = messages
        self.acked: list[int] = []
        self.nacked: list[tuple[int, bool]] = []

    def consume(self, queue: str, inactivity_timeout: float) -> Iterator[tuple[Any, Any, Any]]:
        """по очереди отдает сообщения (none означает, что за время ожидания ничего не пришло)"""
        yield from self.messages

    def basic_ack(self, tag: int) -> None:
        """запоминает подтверждение"""
        self.acked.append(tag)

    def basic_nack(self, tag: int, requeue: bool) -> None:
        """запоминает отказ"""
        self.nacked.append((tag, requeue))


class FakeStore:
    """подделка clickhouse: запоминает записанные пачки"""

    def __init__(self, fail: bool = False) -> None:
        """запоминает, должна ли запись падать"""
        self.fail = fail
        self.batches: list[list[AccessEvent]] = []

    def insert(self, events: list[AccessEvent]) -> None:
        """записывает пачку или выбрасывает ошибку"""
        if self.fail:
            raise RuntimeError("clickhouse недоступен")
        self.batches.append(list(events))


def make_event(result: str = "granted") -> AccessEvent:
    """делает событие"""
    return AccessEvent(
        employee_id=uuid.uuid4(), access_point_id=uuid.uuid4(), method="card", result=result
    )


def message(tag: int, event: AccessEvent) -> tuple[FakeMethod, None, bytes]:
    """делает сообщение, как его отдает rabbitmq"""
    return FakeMethod(tag), None, event.to_message()


def timeout() -> tuple[None, None, None]:
    """делает «пустой» ответ: за время ожидания ничего не пришло"""
    return None, None, None


def test_message_roundtrip() -> None:
    """событие после превращения в json и обратно не меняется"""
    event = make_event()
    event.score = 0.75
    assert parse_event(event.to_message()) == event


def test_message_roundtrip_without_employee() -> None:
    """событие без сотрудника тоже восстанавливается"""
    event = AccessEvent(employee_id=None, access_point_id=uuid.uuid4(), method="card", result="denied")
    assert parse_event(event.to_message()) == event


def test_parse_event_rejects_garbage() -> None:
    """мусор вместо json даст ошибку"""
    with pytest.raises(Exception):
        parse_event(b"not json")
    with pytest.raises(Exception):
        parse_event(b'{"event_id": "x"}')


def test_good_messages_are_inserted_and_acked() -> None:
    """хорошие сообщения записываются в журнал и подтверждаются"""
    events = [make_event(), make_event(), make_event()]
    channel = FakeChannel([message(i + 1, e) for i, e in enumerate(events)])
    store = FakeStore()

    consume_events(channel, store, retry_pause=0)

    assert store.batches == [events]
    assert channel.acked == [1, 2, 3]
    assert channel.nacked == []


def test_bad_message_goes_to_dead_letter_queue() -> None:
    """сообщение, которое нельзя разобрать, не возвращается в очередь, а остальные работают"""
    good = make_event()
    channel = FakeChannel([(FakeMethod(1), None, b"garbage"), message(2, good)])
    store = FakeStore()

    consume_events(channel, store, retry_pause=0)

    assert channel.nacked == [(1, False)]
    assert channel.acked == [2]
    assert store.batches == [[good]]


def test_insert_failure_returns_messages_to_queue() -> None:
    """если журнал не отвечает, сообщения возвращаются в очередь и не подтверждаются"""
    channel = FakeChannel([message(1, make_event()), message(2, make_event())])

    consume_events(channel, FakeStore(fail=True), retry_pause=0)

    assert channel.acked == []
    assert channel.nacked == [(1, True), (2, True)]


def test_pause_in_messages_flushes_batch() -> None:
    """если сообщения перестали приходить, накопленное записывается сразу"""
    first, second = make_event(), make_event()
    channel = FakeChannel([message(1, first), timeout(), message(2, second)])
    store = FakeStore()

    consume_events(channel, store, retry_pause=0)

    assert store.batches == [[first], [second]]


def test_batches_are_split_by_size() -> None:
    """пачки записываются не больше заданного размера"""
    events = [make_event(), make_event(), make_event()]
    channel = FakeChannel([message(i + 1, e) for i, e in enumerate(events)])
    store = FakeStore()

    consume_events(channel, store, batch_size=2, retry_pause=0)

    assert [len(batch) for batch in store.batches] == [2, 1]


def test_flush_empty_batch_does_nothing() -> None:
    """пустая пачка ничего не записывает"""
    store = FakeStore()
    flush_batch(FakeChannel([]), store, [], retry_pause=0)
    assert store.batches == []

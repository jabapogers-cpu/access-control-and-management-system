"""тесты журнала в clickhouse (клиент подменяется подделкой, настоящий clickhouse не нужен)"""
import sys
import types
import uuid
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest

import app.clickhouse as ch
from app.clickhouse import COLUMNS, ClickHouseEventRepository, build_where, get_event_store, to_utc_text
from app.events import AccessEvent
from app.exceptions import EventStoreUnavailable


class FakeResult:
    """подделка ответа clickhouse"""

    def __init__(self, rows: list[dict] | None = None, first: tuple | None = None) -> None:
        """запоминает строки"""
        self.rows = rows or []
        self.first_row = first

    def named_results(self) -> Iterator[dict]:
        """отдает строки словарями"""
        return iter(self.rows)


class FakeClient:
    """подделка клиента clickhouse: запоминает запросы и отдает заготовленные ответы"""

    def __init__(self, results: list[FakeResult] | None = None, fail: bool = False) -> None:
        """запоминает ответы и режим отказа"""
        self.results = list(results or [])
        self.fail = fail
        self.queries: list[tuple[str, dict]] = []
        self.commands: list[str] = []
        self.inserts: list[tuple] = []

    def query(self, sql: str, parameters: dict | None = None) -> FakeResult:
        """запоминает запрос и отдает следующий ответ"""
        if self.fail:
            raise RuntimeError("clickhouse недоступен")
        self.queries.append((sql, parameters or {}))
        return self.results.pop(0)

    def command(self, sql: str) -> None:
        """запоминает команду"""
        if self.fail:
            raise RuntimeError("clickhouse недоступен")
        self.commands.append(sql)

    def insert(self, table: str, rows: list, column_names: list[str]) -> None:
        """запоминает вставку"""
        self.inserts.append((table, rows, column_names))


def make_row(**changes: Any) -> dict[str, Any]:
    """делает строку, как ее отдает clickhouse"""
    row = {
        "event_id": uuid.uuid4(),
        "occurred_at": datetime(2026, 11, 2, 8, 0, 0),  # без часового пояса
        "employee_id": uuid.uuid4(),
        "access_point_id": uuid.uuid4(),
        "method": "card",
        "result": "granted",
        "score": None,
    }
    row.update(changes)
    return row


# ----- условия запроса -----
def test_build_where_without_filters() -> None:
    """без фильтров условия нет"""
    assert build_where(None, None, None, None, None, None) == ("", {})


def test_build_where_with_all_filters() -> None:
    """со всеми фильтрами собираются все условия и параметры"""
    employee, point = uuid.uuid4(), uuid.uuid4()
    where, params = build_where(
        employee, point, "granted", "card", datetime(2026, 1, 1), datetime(2026, 2, 1)
    )
    assert where.startswith("WHERE ")
    assert where.count(" AND ") == 5
    assert params == {
        "employee_id": str(employee),
        "access_point_id": str(point),
        "result": "granted",
        "method": "card",
        "date_from": "2026-01-01 00:00:00.000",
        "date_to": "2026-02-01 00:00:00.000",
    }


def test_to_utc_text_converts_timezone() -> None:
    """время переводится в utc"""
    moment = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone(timedelta(hours=3)))
    assert to_utc_text(moment) == "2026-01-01 09:00:00.000"
    assert to_utc_text(datetime(2026, 1, 1, 9, 0, 0)) == "2026-01-01 09:00:00.000"


# ----- чтение -----
def test_search_maps_rows_to_events() -> None:
    """строки из clickhouse превращаются в события, общее количество берется из count"""
    rows = [make_row(score=0.7110000252723694), make_row(employee_id=None, result="denied")]
    client = FakeClient([FakeResult(first=(7,)), FakeResult(rows=rows)])

    events, total = ClickHouseEventRepository(client).search(None, None, "granted", None, None, None, 2, 4)

    assert total == 7
    assert [e.result for e in events] == ["granted", "denied"]
    assert events[0].score == 0.711
    assert events[1].employee_id is None
    assert events[0].occurred_at.tzinfo is not None  # время получило utc
    count_sql, _ = client.queries[0]
    select_sql, select_params = client.queries[1]
    assert "FINAL" in count_sql and "FINAL" in select_sql
    assert "ORDER BY occurred_at DESC" in select_sql
    assert select_params["limit"] == 2 and select_params["offset"] == 4
    assert select_params["result"] == "granted"


def test_search_failure_becomes_unavailable() -> None:
    """если clickhouse не отвечает, будет понятная ошибка"""
    with pytest.raises(EventStoreUnavailable):
        ClickHouseEventRepository(FakeClient(fail=True)).search(None, None, None, None, None, None, 10, 0)


def test_attendance_query_and_mapping() -> None:
    """отчет: границы периода включают последний день, строки приводятся к нужным типам"""
    employee = uuid.uuid4()
    rows = [
        {
            "day": date(2026, 11, 2),
            "employee_id": employee,
            "first_pass": datetime(2026, 11, 2, 8, 0),
            "last_pass": datetime(2026, 11, 2, 17, 30),
            "passes": 4,
        }
    ]
    client = FakeClient([FakeResult(rows=rows)])

    result = ClickHouseEventRepository(client).attendance(date(2026, 11, 2), date(2026, 11, 3), employee)

    sql, params = client.queries[0]
    assert params["start"] == "2026-11-02 00:00:00.000"
    assert params["end"] == "2026-11-04 00:00:00.000"  # конец периода включает 3 ноября
    assert params["employee_id"] == str(employee)
    assert "result = 'granted'" in sql
    assert result[0]["passes"] == 4
    assert result[0]["first_pass"].tzinfo is not None


def test_attendance_without_employee_filter() -> None:
    """без сотрудника условие по нему не добавляется"""
    client = FakeClient([FakeResult(rows=[])])
    ClickHouseEventRepository(client).attendance(date(2026, 11, 2), date(2026, 11, 2), None)
    sql, params = client.queries[0]
    assert "employee_id = toUUID" not in sql
    assert "employee_id" not in params


def test_attendance_failure_becomes_unavailable() -> None:
    """ошибка clickhouse в отчете превращается в понятную ошибку"""
    with pytest.raises(EventStoreUnavailable):
        ClickHouseEventRepository(FakeClient(fail=True)).attendance(date(2026, 1, 1), date(2026, 1, 2), None)


# ----- запись и таблица -----
def test_insert_writes_rows_in_column_order() -> None:
    """события записываются в таблицу в порядке колонок"""
    event = AccessEvent(employee_id=None, access_point_id=uuid.uuid4(), method="card", result="denied")
    client = FakeClient()

    ClickHouseEventRepository(client).insert([event])

    table, rows, columns = client.inserts[0]
    assert table == "access_events"
    assert columns == COLUMNS
    assert rows == [[event.event_id, event.occurred_at, None, event.access_point_id, "card", "denied", None]]


def test_ensure_table() -> None:
    """таблица создается командой create table"""
    client = FakeClient()
    ClickHouseEventRepository(client).ensure_table()
    assert "CREATE TABLE IF NOT EXISTS access_events" in client.commands[0]
    assert "ReplacingMergeTree" in client.commands[0]


def test_ensure_table_failure() -> None:
    """если создать таблицу не вышло, будет понятная ошибка"""
    with pytest.raises(EventStoreUnavailable):
        ClickHouseEventRepository(FakeClient(fail=True)).ensure_table()


# ----- общий объект и клиент -----
def test_get_event_store_creates_table_once(monkeypatch) -> None:
    """таблица создается при первом обращении, второй раз берется тот же объект"""
    client = FakeClient()
    monkeypatch.setattr(ch, "_store", None)
    monkeypatch.setattr(ch, "make_client", lambda: client)

    first = get_event_store()
    second = get_event_store()

    assert first is second
    assert len(client.commands) == 1


def test_get_event_store_when_server_is_down(monkeypatch) -> None:
    """если подключиться не удалось, будет понятная ошибка"""

    def broken_client() -> Any:
        """имитирует отказ подключения"""
        raise ConnectionError("clickhouse недоступен")

    monkeypatch.setattr(ch, "_store", None)
    monkeypatch.setattr(ch, "make_client", broken_client)
    with pytest.raises(EventStoreUnavailable):
        get_event_store()


def test_make_client_passes_settings(monkeypatch) -> None:
    """клиент создается с настройками из конфига и без общей сессии"""
    captured: dict[str, Any] = {}
    fake_module = types.SimpleNamespace(get_client=lambda **kwargs: captured.update(kwargs) or "client")
    monkeypatch.setitem(sys.modules, "clickhouse_connect", fake_module)

    assert ch.make_client() == "client"
    assert captured["host"] == ch.settings.clickhouse_host
    assert captured["port"] == ch.settings.clickhouse_port
    assert captured["autogenerate_session_id"] is False

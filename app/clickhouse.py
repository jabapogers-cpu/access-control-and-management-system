"""журнал событий в clickhouse"""
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.config import settings
from app.events import AccessEvent
from app.exceptions import EventStoreUnavailable

TABLE = "access_events"
COLUMNS = ["event_id", "occurred_at", "employee_id", "access_point_id", "method", "result", "score"]

# replacingmergetree убирает дубли с одинаковым ключом (событие могло прийти дважды)
CREATE_TABLE_SQL = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
    event_id UUID,
    occurred_at DateTime64(3, 'UTC'),
    employee_id Nullable(UUID),
    access_point_id UUID,
    method LowCardinality(String),
    result LowCardinality(String),
    score Nullable(Float32)
)
ENGINE = ReplacingMergeTree
PARTITION BY toYYYYMM(occurred_at)
ORDER BY (toDate(occurred_at), occurred_at, event_id)
"""


def make_client() -> Any:
    """создает клиента clickhouse (по http)"""
    import clickhouse_connect

    return clickhouse_connect.get_client(
        host=settings.clickhouse_host,
        port=settings.clickhouse_port,
        username=settings.clickhouse_user,
        password=settings.clickhouse_password,
        database=settings.clickhouse_db,
        autogenerate_session_id=False,  # иначе запросы из разных потоков мешают друг другу
    )


def to_utc_text(moment: datetime) -> str:
    """переводит время в utc и делает строку для запроса (с миллисекундами)"""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def to_uuid(value: Any) -> uuid.UUID | None:
    """приводит значение к uuid (none остается none)"""
    if value is None:
        return None
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def to_aware(moment: datetime) -> datetime:
    """добавляет utc, если у времени нет часового пояса"""
    return moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment


def build_where(
    employee_id: uuid.UUID | None,
    access_point_id: uuid.UUID | None,
    result: str | None,
    method: str | None,
    date_from: datetime | None,
    date_to: datetime | None,
) -> tuple[str, dict[str, Any]]:
    """собирает условие where и параметры для запроса (значения подставляет сама библиотека)"""
    conditions = []
    params: dict[str, Any] = {}
    if employee_id:
        conditions.append("employee_id = toUUID(%(employee_id)s)")
        params["employee_id"] = str(employee_id)
    if access_point_id:
        conditions.append("access_point_id = toUUID(%(access_point_id)s)")
        params["access_point_id"] = str(access_point_id)
    if result:
        conditions.append("result = %(result)s")
        params["result"] = result
    if method:
        conditions.append("method = %(method)s")
        params["method"] = method
    if date_from:
        conditions.append("occurred_at >= toDateTime64(%(date_from)s, 3, 'UTC')")
        params["date_from"] = to_utc_text(date_from)
    if date_to:
        conditions.append("occurred_at <= toDateTime64(%(date_to)s, 3, 'UTC')")
        params["date_to"] = to_utc_text(date_to)
    where = "WHERE " + " AND ".join(conditions) if conditions else ""
    return where, params


class ClickHouseEventRepository:
    """читает и пишет журнал событий в clickhouse, только запросы к базе"""

    def __init__(self, client: Any) -> None:
        """запоминает клиента clickhouse"""
        self.client = client

    def ensure_table(self) -> None:
        """создает таблицу журнала, если ее еще нет"""
        try:
            self.client.command(CREATE_TABLE_SQL)
        except Exception:
            raise EventStoreUnavailable()

    def insert(self, events: list[AccessEvent]) -> None:
        """записывает пачку событий (при ошибке исключение идет дальше, его обработает вызывающий)"""
        rows = [
            [e.event_id, e.occurred_at, e.employee_id, e.access_point_id, e.method, e.result, e.score]
            for e in events
        ]
        self.client.insert(TABLE, rows, column_names=COLUMNS)

    def row_to_event(self, row: dict[str, Any]) -> AccessEvent:
        """превращает строку из clickhouse в событие"""
        score = row["score"]
        return AccessEvent(
            employee_id=to_uuid(row["employee_id"]),
            access_point_id=to_uuid(row["access_point_id"]),
            method=row["method"],
            result=row["result"],
            score=None if score is None else round(float(score), 3),
            event_id=to_uuid(row["event_id"]),
            occurred_at=to_aware(row["occurred_at"]),
        )

    def search(
        self,
        employee_id: uuid.UUID | None,
        access_point_id: uuid.UUID | None,
        result: str | None,
        method: str | None,
        date_from: datetime | None,
        date_to: datetime | None,
        limit: int,
        offset: int,
    ) -> tuple[list[AccessEvent], int]:
        """ищет события по фильтрам (новые сверху), возвращает страницу и общее количество"""
        where, params = build_where(employee_id, access_point_id, result, method, date_from, date_to)
        params["limit"] = limit
        params["offset"] = offset
        count_sql = f"SELECT count() FROM {TABLE} FINAL {where}"
        select_sql = (
            f"SELECT {', '.join(COLUMNS)} FROM {TABLE} FINAL {where} "
            "ORDER BY occurred_at DESC, event_id LIMIT %(limit)s OFFSET %(offset)s"
        )
        try:
            total = self.client.query(count_sql, parameters=params).first_row[0]
            rows = list(self.client.query(select_sql, parameters=params).named_results())
        except Exception:
            raise EventStoreUnavailable()
        return [self.row_to_event(row) for row in rows], int(total)

    def attendance(
        self,
        date_from: date,
        date_to: date,
        employee_id: uuid.UUID | None,
    ) -> list[dict[str, Any]]:
        """по каждому сотруднику и дню считает первый и последний проход и их количество (только разрешенные)"""
        params: dict[str, Any] = {
            "start": f"{date_from.isoformat()} 00:00:00.000",
            "end": f"{(date_to + timedelta(days=1)).isoformat()} 00:00:00.000",
        }
        employee_filter = ""
        if employee_id:
            employee_filter = "AND employee_id = toUUID(%(employee_id)s)"
            params["employee_id"] = str(employee_id)
        sql = f"""
            SELECT toDate(occurred_at) AS day, employee_id,
                   min(occurred_at) AS first_pass, max(occurred_at) AS last_pass, count() AS passes
            FROM {TABLE} FINAL
            WHERE result = 'granted' AND employee_id IS NOT NULL
              AND occurred_at >= toDateTime64(%(start)s, 3, 'UTC')
              AND occurred_at < toDateTime64(%(end)s, 3, 'UTC')
              {employee_filter}
            GROUP BY day, employee_id
            ORDER BY day, employee_id
        """
        try:
            rows = list(self.client.query(sql, parameters=params).named_results())
        except Exception:
            raise EventStoreUnavailable()
        return [
            {
                "day": row["day"],
                "employee_id": to_uuid(row["employee_id"]),
                "first_pass": to_aware(row["first_pass"]),
                "last_pass": to_aware(row["last_pass"]),
                "passes": int(row["passes"]),
            }
            for row in rows
        ]


_store: ClickHouseEventRepository | None = None


def get_event_store() -> ClickHouseEventRepository:
    """дает один общий объект для работы с журналом (таблица создается при первом обращении)"""
    global _store
    if _store is None:
        try:
            store = ClickHouseEventRepository(make_client())
        except Exception:
            raise EventStoreUnavailable()
        store.ensure_table()
        _store = store
    return _store

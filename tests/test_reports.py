"""тесты отчета по посещаемости"""
import uuid
from datetime import date, datetime, timedelta, timezone

from app.events import AccessEvent


def utc(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    """делает время в utc"""
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def add_event(publisher, employee_id: str | None, when: datetime, result: str = "granted") -> None:
    """кладет событие прямо в очередь (так можно задать любое время)"""
    publisher.events.append(
        AccessEvent(
            employee_id=uuid.UUID(employee_id) if employee_id else None,
            access_point_id=uuid.uuid4(),
            method="card",
            result=result,
            occurred_at=when,
        )
    )


def report(client, date_from: str, date_to: str, **extra) -> object:
    """запрашивает отчет в json"""
    return client.get(
        "/api/v1/reports/attendance",
        params={"date_from": date_from, "date_to": date_to, **extra},
    )


def test_attendance_after_real_passes(client, device, make_employee, bind_card) -> None:
    """проходы через турникет попадают в отчет: считаются только разрешенные"""
    employee = make_employee()
    bind_card(employee["id"], "AAAA")
    for card in ("AAAA", "AAAA", "FFFF"):  # два разрешенных и один отказ
        client.post(
            "/api/v1/access/verify",
            json={"card_uid": card, "device_id": device["id"]},
            headers={"X-Device-Key": device["api_key"]},
        )
    today = datetime.now(timezone.utc).date()

    response = report(client, (today - timedelta(days=1)).isoformat(), (today + timedelta(days=1)).isoformat())

    rows = response.json()
    assert response.status_code == 200
    assert len(rows) == 1
    assert rows[0]["employee_id"] == employee["id"]
    assert rows[0]["employee_name"] == "Сотрудник_1"
    assert rows[0]["passes"] == 2
    assert rows[0]["first_pass"] <= rows[0]["last_pass"]


def test_attendance_by_days(client, make_employee, publisher) -> None:
    """по каждому дню считаются первый и последний проход, отказы и чужие даты игнорируются"""
    employee = make_employee()
    add_event(publisher, employee["id"], utc(2026, 11, 2, 8, 0))
    add_event(publisher, employee["id"], utc(2026, 11, 2, 17, 30))
    add_event(publisher, employee["id"], utc(2026, 11, 2, 12, 0), result="denied")
    add_event(publisher, employee["id"], utc(2026, 11, 3, 9, 15))
    add_event(publisher, employee["id"], utc(2026, 11, 10, 9, 0))  # вне периода
    add_event(publisher, None, utc(2026, 11, 2, 9, 0))  # без сотрудника

    rows = report(client, "2026-11-02", "2026-11-03").json()

    assert [(row["day"], row["passes"]) for row in rows] == [("2026-11-02", 2), ("2026-11-03", 1)]
    first_day = rows[0]
    assert datetime.fromisoformat(first_day["first_pass"]) == utc(2026, 11, 2, 8, 0)
    assert datetime.fromisoformat(first_day["last_pass"]) == utc(2026, 11, 2, 17, 30)


def test_attendance_filter_by_employee(client, make_employee, publisher) -> None:
    """можно запросить отчет по одному сотруднику"""
    first = make_employee(name="Сотрудник_1")
    second = make_employee(name="Сотрудник_2")
    add_event(publisher, first["id"], utc(2026, 11, 2, 8, 0))
    add_event(publisher, second["id"], utc(2026, 11, 2, 8, 5))

    rows = report(client, "2026-11-02", "2026-11-02", employee_id=second["id"]).json()

    assert [row["employee_name"] for row in rows] == ["Сотрудник_2"]


def test_attendance_empty(client) -> None:
    """если проходов не было, отчет пустой"""
    assert report(client, "2026-11-02", "2026-11-03").json() == []


def test_attendance_csv(client, make_employee, publisher) -> None:
    """csv начинается с bom, содержит заголовок и строки, и отдается как файл"""
    employee = make_employee()
    add_event(publisher, employee["id"], utc(2026, 11, 2, 8, 0))

    response = client.get(
        "/api/v1/reports/attendance.csv",
        params={"date_from": "2026-11-02", "date_to": "2026-11-02"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    text = response.content.decode("utf-8")
    assert text.startswith("\ufeff")
    lines = text.lstrip("\ufeff").splitlines()
    assert lines[0] == "date,employee_id,employee_name,first_pass,last_pass,passes"
    assert lines[1].startswith(f"2026-11-02,{employee['id']},Сотрудник_1,")
    assert lines[1].endswith(",1")


def test_attendance_wrong_period(client) -> None:
    """начало позже конца и слишком длинный период не принимаются"""
    assert report(client, "2026-11-05", "2026-11-02").status_code == 422
    assert report(client, "2025-01-01", "2026-12-31").status_code == 422


def test_attendance_requires_dates(client) -> None:
    """без дат отчет не строится"""
    assert client.get("/api/v1/reports/attendance").status_code == 422


def test_attendance_roles(make_client, anon_client) -> None:
    """отчет доступен админу и сотруднику безопасности, обычному пользователю нет"""
    params = {"date_from": "2026-11-02", "date_to": "2026-11-02"}
    assert make_client("security").get("/api/v1/reports/attendance", params=params).status_code == 200
    assert make_client("employee").get("/api/v1/reports/attendance", params=params).status_code == 403
    assert anon_client.get("/api/v1/reports/attendance", params=params).status_code == 401

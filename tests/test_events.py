"""тесты для журнала проходов"""


def verify(client, device: dict, card_uid: str) -> None:
    """делает попытку прохода (результат нам тут не нужен, он пишется в журнал)"""
    client.post(
        "/api/v1/access/verify",
        json={"card_uid": card_uid, "device_id": device["id"]},
        headers={"X-Device-Key": device["api_key"]},
    )


def test_every_attempt_is_logged(client, device, make_employee, bind_card) -> None:
    """в журнал попадают и успешные, и неуспешные попытки"""
    employee = make_employee()
    bind_card(employee["id"], "AAAA")

    verify(client, device, "AAAA")  # разрешено
    verify(client, device, "FFFF")  # неизвестная карта

    page = client.get("/api/v1/events").json()
    assert page["total"] == 2
    results = {event["result"] for event in page["items"]}
    assert results == {"granted", "denied"}


def test_filter_by_result(client, device, make_employee, bind_card) -> None:
    """фильтр по результату показывает только отказы"""
    employee = make_employee()
    bind_card(employee["id"], "AAAA")
    verify(client, device, "AAAA")
    verify(client, device, "FFFF")

    denied = client.get("/api/v1/events", params={"result": "denied"}).json()
    assert denied["total"] == 1
    assert denied["items"][0]["employee_id"] is None


def test_filter_by_employee(client, device, make_employee, bind_card) -> None:
    """фильтр по сотруднику показывает только его проходы"""
    first = make_employee(name="Сотрудник_1")
    second = make_employee(name="Сотрудник_2")
    bind_card(first["id"], "AAAA")
    bind_card(second["id"], "BBBB")
    verify(client, device, "AAAA")
    verify(client, device, "BBBB")
    verify(client, device, "BBBB")

    page = client.get("/api/v1/events", params={"employee_id": second["id"]}).json()
    assert page["total"] == 2


def test_filter_by_access_point(client, device) -> None:
    """фильтр по точке доступа работает"""
    verify(client, device, "FFFF")
    page = client.get(
        "/api/v1/events",
        params={"access_point_id": device["access_point_id"]},
    ).json()
    assert page["total"] == 1


def test_filter_by_dates(client, device) -> None:
    """фильтры по датам работают"""
    verify(client, device, "FFFF")

    future = client.get("/api/v1/events", params={"date_from": "2999-01-01T00:00:00"}).json()
    past = client.get("/api/v1/events", params={"date_to": "2000-01-01T00:00:00"}).json()
    everything = client.get(
        "/api/v1/events",
        params={"date_from": "2000-01-01T00:00:00", "date_to": "2999-01-01T00:00:00"},
    ).json()

    assert future["total"] == 0
    assert past["total"] == 0
    assert everything["total"] == 1


def test_events_pagination(client, device) -> None:
    """постраничный вывод журнала работает"""
    for _ in range(5):
        verify(client, device, "FFFF")

    page = client.get("/api/v1/events", params={"limit": 2, "offset": 4}).json()
    assert page["total"] == 5
    assert len(page["items"]) == 1


def test_events_invalid_filter(client) -> None:
    """неизвестный результат в фильтре дает 422"""
    response = client.get("/api/v1/events", params={"result": "maybe"})
    assert response.status_code == 422


def test_filter_by_method(client, device) -> None:
    """фильтр по способу прохода работает (сейчас все проходы по карте)"""
    verify(client, device, "FFFF")
    assert client.get("/api/v1/events", params={"method": "card"}).json()["total"] == 1
    assert client.get("/api/v1/events", params={"method": "face"}).json()["total"] == 0

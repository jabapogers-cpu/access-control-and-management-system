"""тесты для сотрудников"""
import uuid


def test_health(client) -> None:
    """сервер отвечает на /health"""
    assert client.get("/health").json() == {"status": "ok"}


def test_create_employee(client) -> None:
    """сотрудник создается, статус по умолчанию active"""
    response = client.post(
        "/api/v1/employees",
        json={"name": "Сотрудник_1", "position": "Инженер", "hire_date": "2026-09-01"},
    )
    assert response.status_code == 201
    data = response.json()
    uuid.UUID(data["id"])  # id должен быть uuid
    assert data["name"] == "Сотрудник_1"
    assert data["status"] == "active"


def test_create_employee_validation_error(client) -> None:
    """пустое имя и неправильная дата дают ошибку 422"""
    response = client.post(
        "/api/v1/employees",
        json={"name": "", "position": "Инженер", "hire_date": "вчера"},
    )
    assert response.status_code == 422


def test_get_employee(client, make_employee) -> None:
    """сотрудника можно получить по id"""
    created = make_employee()
    response = client.get(f"/api/v1/employees/{created['id']}")
    assert response.status_code == 200
    assert response.json()["name"] == "Сотрудник_1"


def test_get_employee_not_found(client) -> None:
    """несуществующий сотрудник дает 404"""
    response = client.get(f"/api/v1/employees/{uuid.uuid4()}")
    assert response.status_code == 404


def test_list_pagination(client, make_employee) -> None:
    """три страницы по 2 сотрудника дают всех 5 без повторов"""
    for i in range(1, 6):
        make_employee(name=f"Сотрудник_{i}")

    page1 = client.get("/api/v1/employees", params={"limit": 2, "offset": 0}).json()
    page2 = client.get("/api/v1/employees", params={"limit": 2, "offset": 2}).json()
    page3 = client.get("/api/v1/employees", params={"limit": 2, "offset": 4}).json()

    assert page1["total"] == 5
    assert len(page1["items"]) == 2
    assert len(page2["items"]) == 2
    assert len(page3["items"]) == 1

    ids = []
    for page in (page1, page2, page3):
        for employee in page["items"]:
            ids.append(employee["id"])
    assert len(set(ids)) == 5


def test_list_invalid_limit(client) -> None:
    """limit меньше 1 или больше 100 не принимается"""
    assert client.get("/api/v1/employees", params={"limit": 0}).status_code == 422
    assert client.get("/api/v1/employees", params={"limit": 1000}).status_code == 422


def test_list_filter_by_name_and_position(client, make_employee) -> None:
    """фильтры по имени и должности работают"""
    make_employee(name="Сотрудник_1", position="Инженер")
    make_employee(name="Сотрудник_2", position="Охранник")

    by_position = client.get("/api/v1/employees", params={"position": "Охран"}).json()
    assert by_position["total"] == 1
    assert by_position["items"][0]["name"] == "Сотрудник_2"

    by_name = client.get("/api/v1/employees", params={"name": "Сотрудник_1"}).json()
    assert by_name["total"] == 1


def test_block_and_unblock_employee(client, make_employee) -> None:
    """сотрудника можно заблокировать и разблокировать"""
    employee = make_employee()
    url = f"/api/v1/employees/{employee['id']}/access"

    blocked = client.patch(url, json={"status": "blocked"})
    assert blocked.status_code == 200
    assert blocked.json()["status"] == "blocked"

    active = client.patch(url, json={"status": "active"})
    assert active.json()["status"] == "active"


def test_list_filter_by_status(client, make_employee) -> None:
    """фильтр по статусу показывает только заблокированных"""
    first = make_employee(name="Сотрудник_1")
    make_employee(name="Сотрудник_2")
    client.patch(f"/api/v1/employees/{first['id']}/access", json={"status": "blocked"})

    blocked = client.get("/api/v1/employees", params={"status": "blocked"}).json()
    assert blocked["total"] == 1
    assert blocked["items"][0]["name"] == "Сотрудник_1"


def test_patch_access_invalid_status(client, make_employee) -> None:
    """неизвестный статус дает 422"""
    employee = make_employee()
    response = client.patch(
        f"/api/v1/employees/{employee['id']}/access",
        json={"status": "fired"},
    )
    assert response.status_code == 422


def test_patch_access_not_found(client) -> None:
    """блокировка несуществующего сотрудника дает 404"""
    response = client.patch(
        f"/api/v1/employees/{uuid.uuid4()}/access",
        json={"status": "blocked"},
    )
    assert response.status_code == 404


def test_create_employee_with_card(client) -> None:
    """карту можно привязать сразу при создании сотрудника"""
    response = client.post(
        "/api/v1/employees",
        json={"name": "Сотрудник_1", "position": "Инженер", "hire_date": "2026-09-01", "card_uid": " 04a1b2c3 "},
    )
    assert response.status_code == 201

    cards = client.get(f"/api/v1/employees/{response.json()['id']}/cards").json()
    assert [card["card_uid"] for card in cards] == ["04A1B2C3"]


def test_create_employee_with_taken_card(client, make_employee, bind_card) -> None:
    """если карта уже у другого сотрудника, будет 409 и нового сотрудника не появится"""
    first = make_employee(name="Сотрудник_1")
    bind_card(first["id"], "AAAA")

    response = client.post(
        "/api/v1/employees",
        json={"name": "Сотрудник_2", "position": "Инженер", "hire_date": "2026-09-01", "card_uid": "aaaa"},
    )
    assert response.status_code == 409
    assert client.get("/api/v1/employees").json()["total"] == 1


def test_create_employee_with_empty_card(client) -> None:
    """card_uid из пробелов не принимается"""
    response = client.post(
        "/api/v1/employees",
        json={"name": "Сотрудник_1", "position": "Инженер", "hire_date": "2026-09-01", "card_uid": "   "},
    )
    assert response.status_code == 422
    assert client.get("/api/v1/employees").json()["total"] == 0

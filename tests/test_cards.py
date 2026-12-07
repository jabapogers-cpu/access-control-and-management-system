"""тесты для rfid-карт"""
import uuid


def test_bind_card(client, make_employee) -> None:
    """карта привязывается, uid приводится к верхнему регистру"""
    employee = make_employee()
    response = client.post(
        f"/api/v1/employees/{employee['id']}/cards",
        json={"card_uid": " 04a1b2c3 "},
    )
    assert response.status_code == 201
    data = response.json()
    assert data["card_uid"] == "04A1B2C3"
    assert data["status"] == "active"
    assert data["employee_id"] == employee["id"]


def test_bind_duplicate_card(client, make_employee, bind_card) -> None:
    """одну карту нельзя привязать двум сотрудникам"""
    first = make_employee(name="Сотрудник_1")
    second = make_employee(name="Сотрудник_2")
    bind_card(first["id"], "AAAA")

    response = client.post(
        f"/api/v1/employees/{second['id']}/cards",
        json={"card_uid": "aaaa"},
    )
    assert response.status_code == 409


def test_bind_card_employee_not_found(client) -> None:
    """если сотрудника нет, будет 404"""
    response = client.post(
        f"/api/v1/employees/{uuid.uuid4()}/cards",
        json={"card_uid": "AAAA"},
    )
    assert response.status_code == 404


def test_bind_card_empty_uid(client, make_employee) -> None:
    """uid из одних пробелов не принимается"""
    employee = make_employee()
    response = client.post(
        f"/api/v1/employees/{employee['id']}/cards",
        json={"card_uid": "   "},
    )
    assert response.status_code == 422


def test_list_employee_cards(client, make_employee, bind_card) -> None:
    """список показывает все карты сотрудника"""
    employee = make_employee()
    bind_card(employee["id"], "AAAA")
    bind_card(employee["id"], "BBBB")

    response = client.get(f"/api/v1/employees/{employee['id']}/cards")
    assert response.status_code == 200
    uids = {card["card_uid"] for card in response.json()}
    assert uids == {"AAAA", "BBBB"}


def test_list_cards_employee_not_found(client) -> None:
    """список карт несуществующего сотрудника дает 404"""
    response = client.get(f"/api/v1/employees/{uuid.uuid4()}/cards")
    assert response.status_code == 404


def test_block_card(client, make_employee, bind_card) -> None:
    """карту можно заблокировать"""
    employee = make_employee()
    bind_card(employee["id"], "AAAA")

    response = client.patch("/api/v1/cards/aaaa", json={"status": "blocked"})
    assert response.status_code == 200
    assert response.json()["status"] == "blocked"


def test_block_unknown_card(client) -> None:
    """неизвестная карта дает 404"""
    response = client.patch("/api/v1/cards/NOPE", json={"status": "blocked"})
    assert response.status_code == 404

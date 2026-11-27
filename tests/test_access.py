"""тесты для проверки доступа по карте"""
import uuid

from httpx import Response


def verify(client, device: dict, card_uid: str) -> Response:
    """отправляет запрос проверки карты на турникете"""
    return client.post(
        "/api/v1/access/verify",
        json={"card_uid": card_uid, "device_id": device["id"]},
        headers={"X-Device-Key": device["api_key"]},
    )


def test_verify_granted(client, device, make_employee, bind_card) -> None:
    """сотрудник с картой проходит"""
    employee = make_employee()
    bind_card(employee["id"], "04A1B2C3")

    response = verify(client, device, "04A1B2C3")

    assert response.status_code == 200
    assert response.json() == {"allowed": True, "reason": "ok", "employee_id": employee["id"]}


def test_verify_normalizes_uid(client, device, make_employee, bind_card) -> None:
    """пробелы и регистр в uid не мешают проходу"""
    employee = make_employee()
    bind_card(employee["id"], "04A1B2C3")
    assert verify(client, device, " 04a1b2c3 ").json()["allowed"] is True


def test_verify_unknown_card(client, device) -> None:
    """неизвестная карта не проходит"""
    data = verify(client, device, "FFFF").json()
    assert data["allowed"] is False
    assert data["reason"] == "unknown_card"
    assert data["employee_id"] is None


def test_verify_blocked_employee(client, device, make_employee, bind_card) -> None:
    """заблокированный сотрудник не проходит"""
    employee = make_employee()
    bind_card(employee["id"], "AAAA")
    client.patch(f"/api/v1/employees/{employee['id']}/access", json={"status": "blocked"})

    data = verify(client, device, "AAAA").json()
    assert data["allowed"] is False
    assert data["reason"] == "employee_blocked"


def test_verify_blocked_card(client, device, make_employee, bind_card) -> None:
    """заблокированная карта не проходит"""
    employee = make_employee()
    bind_card(employee["id"], "AAAA")
    client.patch("/api/v1/cards/AAAA", json={"status": "blocked"})

    data = verify(client, device, "AAAA").json()
    assert data["allowed"] is False
    assert data["reason"] == "card_blocked"


def test_verify_unblocked_employee_passes_again(client, device, make_employee, bind_card) -> None:
    """после разблокировки сотрудник снова проходит"""
    employee = make_employee()
    bind_card(employee["id"], "AAAA")
    url = f"/api/v1/employees/{employee['id']}/access"
    client.patch(url, json={"status": "blocked"})
    client.patch(url, json={"status": "active"})
    assert verify(client, device, "AAAA").json()["allowed"] is True


def test_verify_unknown_device(client) -> None:
    """неизвестное устройство дает 404"""
    response = client.post(
        "/api/v1/access/verify",
        json={"card_uid": "AAAA", "device_id": str(uuid.uuid4())},
        headers={"X-Device-Key": "any"},
    )
    assert response.status_code == 404


def test_verify_wrong_device_key(client, device) -> None:
    """с неправильным ключом устройства проверка не работает"""
    response = client.post(
        "/api/v1/access/verify",
        json={"card_uid": "AAAA", "device_id": device["id"]},
        headers={"X-Device-Key": "wrong-key"},
    )
    assert response.status_code == 401


def test_verify_without_device_key(client, device) -> None:
    """без ключа устройства проверка не работает"""
    response = client.post(
        "/api/v1/access/verify",
        json={"card_uid": "AAAA", "device_id": device["id"]},
    )
    assert response.status_code == 401


def test_verify_invalid_body(client) -> None:
    """без device_id запрос не принимается"""
    response = client.post(
        "/api/v1/access/verify",
        json={"card_uid": "AAAA"},
        headers={"X-Device-Key": "any"},
    )
    assert response.status_code == 422

"""тесты для точек доступа и устройств"""
import uuid


def test_create_and_list_access_points(client) -> None:
    """точка доступа создается и появляется в списке"""
    response = client.post(
        "/api/v1/access-points",
        json={"name": "Турникет_1", "location": "Вход"},
    )
    assert response.status_code == 201

    points = client.get("/api/v1/access-points").json()
    assert [point["name"] for point in points] == ["Турникет_1"]


def test_create_device_returns_api_key(client) -> None:
    """при создании устройства возвращается ключ"""
    access_point = client.post("/api/v1/access-points", json={"name": "Т1"}).json()
    response = client.post(
        "/api/v1/devices",
        json={"access_point_id": access_point["id"], "device_type": "rfid_reader"},
    )
    assert response.status_code == 201
    data = response.json()
    assert len(data["api_key"]) >= 32
    assert data["status"] == "active"


def test_create_device_unknown_access_point(client) -> None:
    """устройство нельзя создать на несуществующей точке доступа"""
    response = client.post(
        "/api/v1/devices",
        json={"access_point_id": str(uuid.uuid4()), "device_type": "rfid_reader"},
    )
    assert response.status_code == 404

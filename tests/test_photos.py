"""тесты для фотографий сотрудников"""
import uuid

from httpx import Response

JPG = b"\xff\xd8\xff\xe0" + b"0" * 100
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 100


def upload(client, employee_id: str, data: bytes, filename: str = "me.jpg") -> Response:
    """отправляет фото сотрудника на сервер"""
    return client.post(
        f"/api/v1/employees/{employee_id}/photo",
        files={"photo": (filename, data, "image/jpeg")},
    )


def test_upload_jpg(client, make_employee, storage) -> None:
    """jpg-фото загружается, ссылка сохраняется в базе"""
    employee = make_employee()
    response = upload(client, employee["id"], JPG)

    assert response.status_code == 200
    key = response.json()["photo_s3_key"]
    assert key.startswith(f"employees/{employee['id']}/")
    assert key.endswith(".jpg")
    assert storage.files[key] == JPG


def test_upload_png(client, make_employee) -> None:
    """png-фото тоже подходит"""
    employee = make_employee()
    response = upload(client, employee["id"], PNG, "me.png")
    assert response.status_code == 200
    assert response.json()["photo_s3_key"].endswith(".png")


def test_upload_wrong_format(client, make_employee) -> None:
    """файл, который не картинка, не принимается (даже с именем .jpg)"""
    employee = make_employee()
    response = upload(client, employee["id"], b"just some text", "fake.jpg")
    assert response.status_code == 422


def test_upload_too_big(client, make_employee) -> None:
    """файл больше 5 мб не принимается"""
    employee = make_employee()
    big = b"\xff\xd8\xff" + b"0" * (5 * 1024 * 1024)
    response = upload(client, employee["id"], big)
    assert response.status_code == 413


def test_upload_employee_not_found(client) -> None:
    """фото несуществующему сотруднику загрузить нельзя"""
    response = upload(client, str(uuid.uuid4()), JPG)
    assert response.status_code == 404


def test_replace_photo_removes_old_file(client, make_employee, storage) -> None:
    """при замене фото старый файл удаляется из хранилища"""
    employee = make_employee()
    first_key = upload(client, employee["id"], JPG).json()["photo_s3_key"]
    second_key = upload(client, employee["id"], PNG, "me.png").json()["photo_s3_key"]

    assert first_key != second_key
    assert first_key not in storage.files
    assert second_key in storage.files


def test_get_photo(client, make_employee) -> None:
    """фото можно скачать, оно совпадает с загруженным"""
    employee = make_employee()
    upload(client, employee["id"], JPG)

    response = client.get(f"/api/v1/employees/{employee['id']}/photo")
    assert response.status_code == 200
    assert response.content == JPG
    assert response.headers["content-type"] == "image/jpeg"


def test_get_photo_not_uploaded(client, make_employee) -> None:
    """если фото нет, будет 404"""
    employee = make_employee()
    response = client.get(f"/api/v1/employees/{employee['id']}/photo")
    assert response.status_code == 404


def test_delete_photo(client, make_employee, storage) -> None:
    """фото удаляется из хранилища, ссылка в базе очищается"""
    employee = make_employee()
    key = upload(client, employee["id"], JPG).json()["photo_s3_key"]

    response = client.delete(f"/api/v1/employees/{employee['id']}/photo")
    assert response.status_code == 200
    assert response.json()["photo_s3_key"] is None
    assert key not in storage.files


def test_delete_photo_not_uploaded(client, make_employee) -> None:
    """удалять нечего: 404"""
    employee = make_employee()
    response = client.delete(f"/api/v1/employees/{employee['id']}/photo")
    assert response.status_code == 404


def test_storage_unavailable(client, make_employee, storage) -> None:
    """если хранилище не работает, api отвечает 503 и не сохраняет ссылку"""
    employee = make_employee()
    storage.broken = True

    response = upload(client, employee["id"], JPG)
    assert response.status_code == 503

    storage.broken = False
    check = client.get(f"/api/v1/employees/{employee['id']}").json()
    assert check["photo_s3_key"] is None


def test_security_can_view_but_not_upload(make_client, make_employee, storage) -> None:
    """сотрудник безопасности видит фото, но не может загружать и удалять"""
    admin = make_client("admin")
    security = make_client("security")

    created = admin.post(
        "/api/v1/employees",
        json={"name": "Сотрудник_1", "position": "Инженер", "hire_date": "2026-09-01"},
    ).json()
    upload(admin, created["id"], JPG)

    assert security.get(f"/api/v1/employees/{created['id']}/photo").status_code == 200
    assert upload(security, created["id"], JPG).status_code == 403
    assert security.delete(f"/api/v1/employees/{created['id']}/photo").status_code == 403


def test_photo_requires_login(anon_client) -> None:
    """без входа в систему фото недоступно"""
    response = anon_client.get(f"/api/v1/employees/{uuid.uuid4()}/photo")
    assert response.status_code == 401

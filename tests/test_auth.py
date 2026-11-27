"""тесты для входа, токенов и ролей"""
import uuid
from datetime import timedelta

from sqlmodel import Session, select

from app.models import RefreshToken, now
from app.security import create_access_token

USERNAME = "ivan"
PASSWORD = "secret123"


def login(client) -> dict:
    """входит в систему под тестовым пользователем и возвращает ответ с токенами"""
    response = client.post(
        "/api/v1/auth/login",
        json={"username": USERNAME, "password": PASSWORD},
    )
    assert response.status_code == 200
    return response.json()


def test_login_success(anon_client, add_user) -> None:
    """правильный логин и пароль дают оба токена"""
    add_user(USERNAME, PASSWORD, "admin")
    tokens = login(anon_client)
    assert tokens["token_type"] == "bearer"
    assert tokens["access_token"]
    assert tokens["refresh_token"]


def test_login_wrong_password(anon_client, add_user) -> None:
    """неправильный пароль дает 401"""
    add_user(USERNAME, PASSWORD, "admin")
    response = anon_client.post(
        "/api/v1/auth/login",
        json={"username": USERNAME, "password": "wrong"},
    )
    assert response.status_code == 401


def test_login_unknown_user(anon_client) -> None:
    """несуществующий пользователь дает 401"""
    response = anon_client.post(
        "/api/v1/auth/login",
        json={"username": "nobody", "password": "x"},
    )
    assert response.status_code == 401


def test_me(anon_client, add_user) -> None:
    """/me возвращает логин и роль"""
    add_user(USERNAME, PASSWORD, "security")
    tokens = login(anon_client)
    response = anon_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert response.status_code == 200
    assert response.json()["username"] == USERNAME
    assert response.json()["role"] == "security"


def test_no_token(anon_client) -> None:
    """без токена закрытые эндпоинты дают 401"""
    assert anon_client.get("/api/v1/employees").status_code == 401


def test_bad_token(anon_client) -> None:
    """выдуманный токен дает 401"""
    response = anon_client.get(
        "/api/v1/employees",
        headers={"Authorization": "Bearer abc.def.ghi"},
    )
    assert response.status_code == 401


def test_expired_token(anon_client, add_user) -> None:
    """просроченный токен дает 401"""
    add_user(USERNAME, PASSWORD, "admin")
    tokens = login(anon_client)
    me = anon_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    ).json()

    old_token = create_access_token(uuid.UUID(me["id"]), minutes=-1)
    response = anon_client.get(
        "/api/v1/employees",
        headers={"Authorization": f"Bearer {old_token}"},
    )
    assert response.status_code == 401


def test_refresh_gives_working_access_token(anon_client, add_user) -> None:
    """по refresh-токену можно получить новый рабочий access-токен"""
    add_user(USERNAME, PASSWORD, "admin")
    tokens = login(anon_client)

    response = anon_client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert response.status_code == 200

    new_access = response.json()["access_token"]
    check = anon_client.get(
        "/api/v1/employees",
        headers={"Authorization": f"Bearer {new_access}"},
    )
    assert check.status_code == 200


def test_refresh_with_wrong_token(anon_client) -> None:
    """неправильный refresh-токен дает 401"""
    response = anon_client.post("/api/v1/auth/refresh", json={"refresh_token": "wrong"})
    assert response.status_code == 401


def test_access_token_cannot_be_used_as_refresh(anon_client, add_user) -> None:
    """access-токен нельзя подставить вместо refresh-токена"""
    add_user(USERNAME, PASSWORD, "admin")
    tokens = login(anon_client)
    response = anon_client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["access_token"]},
    )
    assert response.status_code == 401


def test_logout_revokes_refresh_token(anon_client, add_user) -> None:
    """после выхода refresh-токен больше не работает"""
    add_user(USERNAME, PASSWORD, "admin")
    tokens = login(anon_client)

    logout = anon_client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert logout.status_code == 200

    response = anon_client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert response.status_code == 401


def test_expired_refresh_token(anon_client, add_user, engine) -> None:
    """просроченный refresh-токен дает 401"""
    add_user(USERNAME, PASSWORD, "admin")
    tokens = login(anon_client)

    with Session(engine) as session:
        token = session.exec(select(RefreshToken)).first()
        token.expires_at = now() - timedelta(days=1)
        session.add(token)
        session.commit()

    response = anon_client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert response.status_code == 401


def test_security_can_read_but_not_change(make_client) -> None:
    """сотрудник безопасности может смотреть данные, но не менять их"""
    admin = make_client("admin")
    security = make_client("security")

    created = admin.post(
        "/api/v1/employees",
        json={"name": "Сотрудник_1", "position": "Инженер", "hire_date": "2026-09-01"},
    ).json()

    assert security.get("/api/v1/employees").status_code == 200
    assert security.get(f"/api/v1/employees/{created['id']}").status_code == 200
    assert security.get("/api/v1/events").status_code == 200

    create = security.post(
        "/api/v1/employees",
        json={"name": "Сотрудник_2", "position": "Инженер", "hire_date": "2026-09-01"},
    )
    assert create.status_code == 403

    block = security.patch(
        f"/api/v1/employees/{created['id']}/access",
        json={"status": "blocked"},
    )
    assert block.status_code == 403


def test_employee_role_has_no_access(make_client) -> None:
    """обычный пользователь не видит ни сотрудников, ни журнал"""
    user = make_client("employee")
    assert user.get("/api/v1/employees").status_code == 403
    assert user.get("/api/v1/events").status_code == 403
    assert user.get("/api/v1/access-points").status_code == 403


def test_security_cannot_manage_cards_and_devices(make_client) -> None:
    """сотрудник безопасности не может создавать устройства и карты"""
    security = make_client("security")
    assert security.post("/api/v1/access-points", json={"name": "Т1"}).status_code == 403
    assert security.patch("/api/v1/cards/AAAA", json={"status": "blocked"}).status_code == 403

"""зависимости: кто сейчас делает запрос и есть ли у него права"""
from collections.abc import Callable

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlmodel import Session

from app.db import get_session
from app.exceptions import NotAuthenticated
from app.models import User
from app.repositories.refresh_tokens import RefreshTokenRepository
from app.repositories.users import RoleRepository, UserRepository
from app.security import ADMIN, SECURITY
from app.services.auth import AuthService

bearer = HTTPBearer(auto_error=False)


def get_auth_service(session: Session = Depends(get_session)) -> AuthService:
    """собирает сервис авторизации из репозиториев"""
    return AuthService(
        UserRepository(session),
        RoleRepository(session),
        RefreshTokenRepository(session),
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    service: AuthService = Depends(get_auth_service),
) -> User:
    """берет токен из заголовка authorization и возвращает пользователя"""
    if credentials is None:
        raise NotAuthenticated()
    return service.get_user_from_access_token(credentials.credentials)


def require_roles(*allowed_roles: str) -> Callable[..., User]:
    """создает проверку: пускает только пользователей с одной из указанных ролей"""

    def check(
        user: User = Depends(get_current_user),
        service: AuthService = Depends(get_auth_service),
    ) -> User:
        """проверяет роль текущего пользователя"""
        service.check_role(user, allowed_roles)
        return user

    return check


# готовые проверки для эндпоинтов
admin_only = Depends(require_roles(ADMIN))
admin_or_security = Depends(require_roles(ADMIN, SECURITY))

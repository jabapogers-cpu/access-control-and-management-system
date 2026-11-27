"""эндпоинты входа, обновления токена и выхода, тут только http"""
from fastapi import APIRouter, Depends

from app.deps import get_auth_service, get_current_user
from app.models import User
from app.schemas import (
    AccessTokenResponse,
    LoginRequest,
    MeResponse,
    RefreshRequest,
    TokenResponse,
)
from app.services.auth import AuthService

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(data: LoginRequest, service: AuthService = Depends(get_auth_service)) -> TokenResponse:
    """вход по логину и паролю"""
    return service.login(data.username, data.password)


@router.post("/refresh", response_model=AccessTokenResponse)
def refresh(data: RefreshRequest, service: AuthService = Depends(get_auth_service)) -> AccessTokenResponse:
    """по refresh-токену выдает новый access-токен"""
    return service.refresh(data.refresh_token)


@router.post("/logout")
def logout(data: RefreshRequest, service: AuthService = Depends(get_auth_service)) -> dict[str, str]:
    """выход: отзывает refresh-токен"""
    service.logout(data.refresh_token)
    return {"status": "ok"}


@router.get("/me", response_model=MeResponse)
def me(
    user: User = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
) -> MeResponse:
    """возвращает данные текущего пользователя"""
    return MeResponse(id=user.id, username=user.username, role=service.get_role_name(user))

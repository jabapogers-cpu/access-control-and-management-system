"""эндпоинты для точек доступа и устройств, тут только http"""
from fastapi import APIRouter, Depends
from sqlmodel import Session

from app.db import get_session
from app.deps import admin_only, admin_or_security
from app.models import AccessPoint
from app.repositories.access_points import AccessPointRepository
from app.repositories.devices import DeviceRepository
from app.schemas import AccessPointCreate, AccessPointRead, DeviceCreate, DeviceCreated
from app.services.devices import DeviceService

router = APIRouter(prefix="/api/v1", tags=["devices"])


def get_device_service(session: Session = Depends(get_session)) -> DeviceService:
    """собирает сервис устройств из репозиториев"""
    return DeviceService(AccessPointRepository(session), DeviceRepository(session))


@router.post(
    "/access-points",
    response_model=AccessPointRead,
    status_code=201,
    dependencies=[admin_only],
)
def create_access_point(
    data: AccessPointCreate,
    service: DeviceService = Depends(get_device_service),
) -> AccessPoint:
    """создает точку доступа (турникет)"""
    return service.create_access_point(data)


@router.get(
    "/access-points",
    response_model=list[AccessPointRead],
    dependencies=[admin_or_security],
)
def list_access_points(service: DeviceService = Depends(get_device_service)) -> list[AccessPoint]:
    """возвращает список всех точек доступа"""
    return service.list_access_points()


@router.post("/devices", response_model=DeviceCreated, status_code=201, dependencies=[admin_only])
def create_device(
    data: DeviceCreate,
    service: DeviceService = Depends(get_device_service),
) -> DeviceCreated:
    """создает устройство и выдает ему ключ (ключ виден только сейчас)"""
    return service.create_device(data)

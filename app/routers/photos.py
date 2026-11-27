"""фотографии сотрудников, тут только http, файлы лежат в s3"""
import uuid

from fastapi import APIRouter, Depends, File, Response, UploadFile
from sqlmodel import Session

from app.db import get_session
from app.deps import admin_only, admin_or_security
from app.models import Employee
from app.repositories.employees import EmployeeRepository
from app.schemas import EmployeeRead
from app.services.photos import PhotoService
from app.storage import PhotoStorage, get_storage
from app.http_utils import read_upload

router = APIRouter(prefix="/api/v1/employees", tags=["photos"])


def get_photo_service(
    session: Session = Depends(get_session),
    storage: PhotoStorage = Depends(get_storage),
) -> PhotoService:
    """собирает сервис фото из репозитория и хранилища"""
    return PhotoService(EmployeeRepository(session), storage)


@router.post("/{employee_id}/photo", response_model=EmployeeRead, dependencies=[admin_only])
def upload_photo(
    employee_id: uuid.UUID,
    photo: UploadFile = File(...),
    service: PhotoService = Depends(get_photo_service),
) -> Employee:
    """загружает фото сотрудника в хранилище (jpg или png, до 5 мб)"""
    return service.upload(employee_id, read_upload(photo))


@router.get("/{employee_id}/photo", dependencies=[admin_or_security])
def get_photo(
    employee_id: uuid.UUID,
    service: PhotoService = Depends(get_photo_service),
) -> Response:
    """отдает фото сотрудника (только для админа и сотрудника безопасности)"""
    data, content_type = service.get(employee_id)
    return Response(content=data, media_type=content_type)


@router.delete("/{employee_id}/photo", response_model=EmployeeRead, dependencies=[admin_only])
def delete_photo(
    employee_id: uuid.UUID,
    service: PhotoService = Depends(get_photo_service),
) -> Employee:
    """удаляет фото сотрудника из хранилища и очищает ссылку в базе"""
    return service.delete(employee_id)

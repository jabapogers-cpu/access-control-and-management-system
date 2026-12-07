"""логика работы с фотографиями сотрудников"""
import uuid

from app.exceptions import PhotoNotFound, StorageUnavailable, UnsupportedImage
from app.models import Employee, now
from app.repositories.employees import EmployeeRepository
from app.services.employees import get_employee_or_raise
from app.storage import PhotoStorage
from app.utils import IMAGE_TYPES, detect_image_type


class PhotoService:
    """загрузка, получение и удаление фото сотрудника"""

    def __init__(self, employees: EmployeeRepository, storage: PhotoStorage) -> None:
        """запоминает репозиторий сотрудников и хранилище файлов"""
        self.employees = employees
        self.storage = storage

    def upload(self, employee_id: uuid.UUID, data: bytes) -> Employee:
        """сохраняет фото в хранилище и записывает ссылку на него сотруднику"""
        employee = get_employee_or_raise(self.employees, employee_id)

        # тип определяем по самому файлу, а не по имени
        image_type = detect_image_type(data)
        if image_type is None:
            raise UnsupportedImage()

        key = f"employees/{employee_id}/{uuid.uuid4().hex}.{image_type}"
        try:
            self.storage.upload(key, data, IMAGE_TYPES[image_type])
        except Exception:
            raise StorageUnavailable()

        old_key = employee.photo_s3_key
        employee.photo_s3_key = key
        employee.updated_at = now()
        employee = self.employees.save(employee)

        # старое фото удаляем уже после сохранения нового
        if old_key:
            try:
                self.storage.delete(old_key)
            except Exception:
                pass  # если не получилось удалить, ничего страшного

        return employee

    def get(self, employee_id: uuid.UUID) -> tuple[bytes, str]:
        """возвращает содержимое фото и его content-type"""
        employee = get_employee_or_raise(self.employees, employee_id)
        if employee.photo_s3_key is None:
            raise PhotoNotFound()

        try:
            data = self.storage.download(employee.photo_s3_key)
        except Exception:
            raise StorageUnavailable()

        image_type = employee.photo_s3_key.rsplit(".", 1)[-1]
        return data, IMAGE_TYPES.get(image_type, "image/jpeg")

    def delete(self, employee_id: uuid.UUID) -> Employee:
        """удаляет фото из хранилища и очищает ссылку у сотрудника"""
        employee = get_employee_or_raise(self.employees, employee_id)
        if employee.photo_s3_key is None:
            raise PhotoNotFound()

        try:
            self.storage.delete(employee.photo_s3_key)
        except Exception:
            raise StorageUnavailable()

        employee.photo_s3_key = None
        employee.updated_at = now()
        return self.employees.save(employee)

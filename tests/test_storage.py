"""тесты работы с хранилищем фотографий (minio подменяется подделкой)"""
import app.storage as storage_module
from app.storage import PhotoStorage, get_storage


class FakeMinio:
    """подделка клиента minio: запоминает вызовы и хранит файлы в словаре"""

    def __init__(self, *args, **kwargs) -> None:
        """запоминает параметры подключения"""
        self.args = args
        self.kwargs = kwargs
        self.bucket_exists_result = False
        self.created_buckets: list[str] = []
        self.files: dict[str, bytes] = {}

    def bucket_exists(self, bucket: str) -> bool:
        """говорит, есть ли бакет"""
        return self.bucket_exists_result

    def make_bucket(self, bucket: str) -> None:
        """запоминает создание бакета"""
        self.created_buckets.append(bucket)

    def put_object(self, bucket: str, key: str, data, length: int, content_type: str) -> None:
        """сохраняет файл"""
        self.files[key] = data.read()
        assert length == len(self.files[key])

    def get_object(self, bucket: str, key: str) -> object:
        """возвращает объект с методами read, close и release_conn"""
        content = self.files[key]

        class Response:
            """ответ хранилища"""

            closed = False

            def read(self) -> bytes:
                """отдает содержимое"""
                return content

            def close(self) -> None:
                """закрывает ответ"""
                Response.closed = True

            def release_conn(self) -> None:
                """освобождает соединение"""

        return Response()

    def remove_object(self, bucket: str, key: str) -> None:
        """удаляет файл"""
        self.files.pop(key, None)


def make_storage(monkeypatch) -> PhotoStorage:
    """создает photostorage с поддельным minio"""
    monkeypatch.setattr(storage_module, "Minio", FakeMinio)
    return PhotoStorage()


def test_upload_creates_bucket_when_missing(monkeypatch) -> None:
    """если бакета нет, он создается перед загрузкой"""
    storage = make_storage(monkeypatch)
    storage.upload("a/1.jpg", b"data", "image/jpeg")
    assert storage.client.created_buckets == [storage.bucket]
    assert storage.client.files["a/1.jpg"] == b"data"


def test_upload_skips_bucket_creation_when_exists(monkeypatch) -> None:
    """если бакет уже есть, второй раз он не создается"""
    storage = make_storage(monkeypatch)
    storage.client.bucket_exists_result = True
    storage.upload("a/1.jpg", b"data", "image/jpeg")
    assert storage.client.created_buckets == []


def test_download_returns_content(monkeypatch) -> None:
    """скачивание возвращает то, что загрузили"""
    storage = make_storage(monkeypatch)
    storage.upload("a/1.jpg", b"data", "image/jpeg")
    assert storage.download("a/1.jpg") == b"data"


def test_delete_removes_file(monkeypatch) -> None:
    """удаление убирает файл"""
    storage = make_storage(monkeypatch)
    storage.upload("a/1.jpg", b"data", "image/jpeg")
    storage.delete("a/1.jpg")
    assert "a/1.jpg" not in storage.client.files


def test_get_storage_returns_photo_storage(monkeypatch) -> None:
    """get_storage отдает объект photostorage"""
    monkeypatch.setattr(storage_module, "Minio", FakeMinio)
    assert isinstance(get_storage(), PhotoStorage)

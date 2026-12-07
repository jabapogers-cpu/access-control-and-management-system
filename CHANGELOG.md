# Прогресс

## [6.0] Финальная версия без заданий со звездочкой
- финальные доработки
- тесты

## [5.0] Надёжный журнал событий и отчёты
- события доступа идут через очередь RabbitMQ
- отдельный сервис app/workers/event_logger.py читает очередь, пишет в ClickHouse, подтверждает сообщения только после записи, плохие сообщения отправляет в очередь access_events.dead
- если очередь недоступна, проверка карты продолжает работать, событие сохраняется в буфер (access_logs в postgresql), Celery каждую минуту отправляет такие события в очередь
- отчёт по посещаемости: GET /reports/attendance и /reports/attendance.csv
- Celery с брокером Redis: перекладывание событий из буфера и чистка refresh-токенов
- тесты

## [4.0] Приведение репозитория в порядок
- роутеры переведены на слои: роутер -> сервис -> репозиторий, запросов к базе в роутерах и в deps.py больше нет
- добавлен сервис фото (app/services/photos.py), все ошибки превращаются в коды ответа одним обработчиком в main.py
- POST /employees принимает необязательный card_uid и сразу привязывает карту (если карта занята, сотрудник не создается, ответ 409)
- тесты: tests/ (92 тестов), в том числе логика сервисов без базы и http, работа с хранилищем на подделке minio
- Dockerfile и docker-compose.yml (api, postgresql, minio), .env.example, .dockerignore
- миграции alembic: начальная схема из 8 таблиц (alembic/versions/0001_initial_schema.py)
- диаграммы: class_diagram_layers, sequence_refresh_layers, обновлена sequence_create_employee
- README переписан (запуск, миграции, тесты, роли, эндпоинты)
- описания и аннотации у всех функций, комментарии приведены к одному стилю

## [3.0] JWT, роли, ключ устройства, Загрузка фото сотрудников в MinIO
- добавлен JWT для безопасности
- Эндпоинты POST /auth/login, POST /auth/refresh, POST /auth/logout, GET /auth/me
- Роли: администратор, сотрудник безопасности, обычный пользователь
- Проверка ключа устройства в /access/verify


## [2.0] Фильтры, блокировка доступа, RFID-карты, точки доступа, устройства, `/access/verify`, журнал `/events`
- Список сотрудников с фильтрами
- PATCH /employees/{id}/access: блокировка и разблокировка сотрудника.
- диаграммы UML
- поле full_name переименовано
- Привязка и блокировка карт: POST /employees/{id}/cards, GET /employees/{id}/cards, PATCH /cards/{card_uid}
- Точки доступа и устройства: POST и GET /access-points, POST /devices
- Проверка прохода по карте POST /access/verify, каждая попытка пишется в access_logs
- Журнал GET /events с фильтрами

## [1.0] FastAPI, /health, создание и чтение сотрудников, Postgres:
- эндпоинты:
  служебные /health и /health/db
  post и get /api/v1/employees и /api/v1/employees/{id}\
  gitignore
- подключение к postgres

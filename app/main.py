"""главный файл приложения"""
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlmodel import Session

from app.db import get_session
from app.exceptions import AppError
from app.routers import access, auth, cards, devices, employees, events, photos

app = FastAPI(title="СКУД", version="0.8.0")

app.include_router(auth.router)
app.include_router(employees.router)
app.include_router(photos.router)
app.include_router(cards.router)
app.include_router(devices.router)
app.include_router(access.router)
app.include_router(events.router)


@app.exception_handler(AppError)
def handle_app_error(request: Request, error: AppError) -> JSONResponse:
    """превращает нашу ошибку из сервиса в ответ с нужным кодом"""
    return JSONResponse(status_code=error.status_code, content={"detail": error.detail})


@app.get("/health", tags=["service"])
def health() -> dict[str, str]:
    """проверка, что сервер работает"""
    return {"status": "ok"}


@app.get("/health/db", tags=["service"])
def health_db(session: Session = Depends(get_session)) -> dict[str, str]:
    """проверка, что есть связь с базой данных"""
    session.exec(text("SELECT 1"))
    return {"db": "ok"}

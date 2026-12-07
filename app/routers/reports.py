"""отчеты по посещаемости"""
import uuid
from datetime import date

from fastapi import APIRouter, Depends, Response
from sqlmodel import Session

from app.clickhouse import ClickHouseEventRepository, get_event_store
from app.db import get_session
from app.deps import admin_or_security
from app.repositories.employees import EmployeeRepository
from app.schemas import AttendanceRow
from app.services.reports import ReportService

router = APIRouter(prefix="/api/v1/reports", tags=["reports"])


def get_report_service(
    session: Session = Depends(get_session),
    store: ClickHouseEventRepository = Depends(get_event_store),
) -> ReportService:
    """собирает сервис отчетов из журнала и репозитория сотрудников"""
    return ReportService(store, EmployeeRepository(session))


@router.get("/attendance", response_model=list[AttendanceRow], dependencies=[admin_or_security])
def attendance(
    date_from: date,
    date_to: date,
    employee_id: uuid.UUID | None = None,
    service: ReportService = Depends(get_report_service),
) -> list[AttendanceRow]:
    """посещаемость по дням: первый и последний проход и количество проходов"""
    return service.attendance(date_from, date_to, employee_id)


@router.get("/attendance.csv", dependencies=[admin_or_security])
def attendance_csv(
    date_from: date,
    date_to: date,
    employee_id: uuid.UUID | None = None,
    service: ReportService = Depends(get_report_service),
) -> Response:
    """тот же отчет в формате csv для excel"""
    content = service.attendance_csv(date_from, date_to, employee_id)
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="attendance.csv"'},
    )

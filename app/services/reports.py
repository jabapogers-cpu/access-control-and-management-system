"""логика отчетов по посещаемости"""
import csv
import io
import uuid
from datetime import date

from app.clickhouse import ClickHouseEventRepository
from app.exceptions import InvalidDateRange
from app.repositories.employees import EmployeeRepository
from app.schemas import AttendanceRow

MAX_DAYS = 366  # дольше год не считаем, чтобы запрос не был слишком тяжелым


class ReportService:
    """отчет по посещаемости: кто в какой день приходил, когда первый и последний раз и сколько проходов"""

    def __init__(self, store: ClickHouseEventRepository, employees: EmployeeRepository) -> None:
        """запоминает журнал событий и репозиторий сотрудников (из него берем имена)"""
        self.store = store
        self.employees = employees

    def attendance(self, date_from: date, date_to: date, employee_id: uuid.UUID | None) -> list[AttendanceRow]:
        """считает посещаемость за период (даты включительно, дни считаются по utc)"""
        if date_from > date_to or (date_to - date_from).days >= MAX_DAYS:
            raise InvalidDateRange()

        rows = self.store.attendance(date_from, date_to, employee_id)
        names = self.employees.get_many(list({row["employee_id"] for row in rows}))
        result = []
        for row in rows:
            employee = names.get(row["employee_id"])
            result.append(
                AttendanceRow(
                    day=row["day"],
                    employee_id=row["employee_id"],
                    employee_name=employee.name if employee else None,
                    first_pass=row["first_pass"],
                    last_pass=row["last_pass"],
                    passes=row["passes"],
                )
            )
        return result

    def attendance_csv(self, date_from: date, date_to: date, employee_id: uuid.UUID | None) -> str:
        """тот же отчет в виде csv (в начале стоит bom, чтобы excel правильно показал кириллицу)"""
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["date", "employee_id", "employee_name", "first_pass", "last_pass", "passes"])
        for row in self.attendance(date_from, date_to, employee_id):
            writer.writerow(
                [
                    row.day.isoformat(),
                    row.employee_id,
                    row.employee_name or "",
                    row.first_pass.isoformat(),
                    row.last_pass.isoformat(),
                    row.passes,
                ]
            )
        return "\ufeff" + buffer.getvalue()

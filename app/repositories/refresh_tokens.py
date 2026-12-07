"""refresh токены"""
from datetime import datetime

from sqlmodel import Session, col, select

from app.models import RefreshToken


class RefreshTokenRepository:
    """достает и сохраняет refresh-токены"""

    def __init__(self, session: Session) -> None:
        """запоминает сессию базы данных"""
        self.session = session

    def get_by_hash(self, token_hash: str) -> RefreshToken | None:
        """находит токен по хэшу (или возвращает none)"""
        return self.session.exec(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        ).first()

    def save(self, token: RefreshToken) -> RefreshToken:
        """сохраняет новый или измененный токен"""
        self.session.add(token)
        self.session.commit()
        self.session.refresh(token)
        return token

    def delete_expired(self, border: datetime) -> int:
        """удаляет токены, которые истекли или были отозваны раньше указанного времени, возвращает сколько удалено"""
        rows = self.session.exec(
            select(RefreshToken).where(
                (col(RefreshToken.expires_at) < border)
                | (col(RefreshToken.revoked_at) < border)
            )
        ).all()
        for row in rows:
            self.session.delete(row)
        self.session.commit()
        return len(rows)

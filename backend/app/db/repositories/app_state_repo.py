from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.db.models import AppState

SINGLETON_KEY = "singleton"


class AppStateRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_or_create(self) -> AppState:
        existing = await self.session.get(AppState, SINGLETON_KEY)
        if existing is not None:
            return existing
        row = AppState(key=SINGLETON_KEY)
        self.session.add(row)
        await self.session.flush()
        return row

    async def set_history_id(self, history_id: str) -> None:
        row = await self.get_or_create()
        row.gmail_last_history_id = history_id

    async def get_history_id(self) -> str | None:
        row = await self.get_or_create()
        return row.gmail_last_history_id

    async def set_oauth_token(self, token: dict[str, Any], inbox_email: str | None) -> None:
        row = await self.get_or_create()
        row.gmail_oauth_token = token
        flag_modified(row, "gmail_oauth_token")
        if inbox_email:
            row.gmail_inbox_email = inbox_email

    async def get_oauth_token(self) -> dict[str, Any] | None:
        row = await self.get_or_create()
        return row.gmail_oauth_token

    async def get_inbox_email(self) -> str | None:
        row = await self.get_or_create()
        return row.gmail_inbox_email

    async def clear_oauth_token(self) -> None:
        row = await self.get_or_create()
        row.gmail_oauth_token = None
        row.gmail_inbox_email = None
        row.gmail_last_history_id = None

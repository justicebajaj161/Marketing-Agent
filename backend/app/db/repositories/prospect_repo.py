from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Prospect


class ProspectRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, *, email: str, name: str | None = None, company: str | None = None,
                     notes: str | None = None) -> Prospect:
        prospect = Prospect(email=email, name=name, company=company, notes=notes)
        self.session.add(prospect)
        await self.session.flush()
        return prospect

    async def get(self, prospect_id: UUID) -> Prospect | None:
        return await self.session.get(Prospect, prospect_id)

    async def get_by_email(self, email: str) -> Prospect | None:
        result = await self.session.execute(select(Prospect).where(Prospect.email == email))
        return result.scalar_one_or_none()

    async def get_or_create(self, *, email: str, name: str | None = None,
                            company: str | None = None) -> Prospect:
        existing = await self.get_by_email(email)
        if existing:
            return existing
        return await self.create(email=email, name=name, company=company)

    async def list_all(self) -> list[Prospect]:
        result = await self.session.execute(select(Prospect).order_by(Prospect.created_at.desc()))
        return list(result.scalars().all())

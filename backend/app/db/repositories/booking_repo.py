from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Booking
from app.domain.enums import BookingStatus


class BookingRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_active(
        self,
        *,
        thread_id: UUID,
        slot_id: str,
        slot_start_iso: str,
        calcom_booking_id: str | None = None,
        calcom_booking_uid: str | None = None,
    ) -> Booking:
        # Mark any existing active booking as superseded — we should never have two active for one thread.
        await self._supersede_active(thread_id)
        booking = Booking(
            thread_id=thread_id,
            slot_id=slot_id,
            slot_start_iso=slot_start_iso,
            status=BookingStatus.ACTIVE.value,
            calcom_booking_id=calcom_booking_id,
            calcom_booking_uid=calcom_booking_uid,
        )
        self.session.add(booking)
        await self.session.flush()
        return booking

    async def _supersede_active(self, thread_id: UUID) -> None:
        active = await self.get_active(thread_id)
        if active is not None:
            active.status = BookingStatus.SUPERSEDED.value

    async def get_active(self, thread_id: UUID) -> Booking | None:
        stmt = (
            select(Booking)
            .where(Booking.thread_id == thread_id)
            .where(Booking.status == BookingStatus.ACTIVE.value)
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def cancel(self, booking: Booking, *, reason: str | None) -> None:
        booking.status = BookingStatus.CANCELLED.value
        booking.cancelled_at = datetime.now(timezone.utc)
        booking.cancel_reason = reason

    async def list_for_thread(self, thread_id: UUID) -> list[Booking]:
        stmt = (
            select(Booking)
            .where(Booking.thread_id == thread_id)
            .order_by(Booking.created_at)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

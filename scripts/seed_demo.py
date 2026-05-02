"""Seed a few demo prospects so the dashboard isn't empty.

Run inside the api container:
    make seed
or directly:
    python -m scripts.seed_demo
"""

from __future__ import annotations

import asyncio

from app.db.base import session_scope
from app.db.repositories import ProspectRepository
from app.logging import configure_logging, get_logger
from app.settings import get_settings

log = get_logger(__name__)


DEMO = [
    {"email": "priya.kapoor@example.com", "name": "Priya Kapoor", "company": "Lumen Labs"},
    {"email": "marcus.lee@example.com",   "name": "Marcus Lee",   "company": "Northwind"},
    {"email": "ana.sokolov@example.com",  "name": "Ana Sokolov",  "company": "Foundry42"},
]


async def main() -> None:
    s = get_settings()
    configure_logging(env=s.env, log_level=s.log_level)
    async with session_scope() as session:
        repo = ProspectRepository(session)
        for d in DEMO:
            existing = await repo.get_by_email(d["email"])
            if existing:
                log.info("seed.skip_existing", email=d["email"])
                continue
            await repo.create(email=d["email"], name=d["name"], company=d["company"])
            log.info("seed.created", email=d["email"])


if __name__ == "__main__":
    asyncio.run(main())

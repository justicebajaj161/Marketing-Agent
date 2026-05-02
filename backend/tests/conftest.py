"""Shared test fixtures.

Two test layers:
    * Unit tests (default): pure-Python, no Docker. Use FakeLLM / FakeEmailSender / StubCalendarProvider.
    * Integration tests (`@pytest.mark.integration`): spin up Postgres + Redis via testcontainers.

The integration layer is deliberately optional so the headline reschedule test runs in <1s.
"""

from __future__ import annotations

import os

import pytest
import pytest_asyncio


# ---- 1) Override env BEFORE app modules import ----

os.environ.setdefault("ENV", "local")
os.environ.setdefault("LOG_LEVEL", "WARNING")
# Use SQLite in-memory for unit tests so we don't need Postgres for everything.
# Integration tests override this via the testcontainers fixture.
os.environ.setdefault(
    "DATABASE_URL", "sqlite+aiosqlite:///:memory:"
)
os.environ.setdefault("DATABASE_URL_SYNC", "sqlite:///:memory:")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/15")
os.environ.setdefault("CONFIG_YAML_PATH", os.path.join(os.path.dirname(__file__), "..", "..", "config.yaml"))


@pytest.fixture
def app_config_path() -> str:
    return os.environ["CONFIG_YAML_PATH"]


# ---- 2) Async DB fixtures (SQLite for unit tests) ----

@pytest_asyncio.fixture
async def async_engine():
    """Fresh in-memory SQLAlchemy engine per test, with all tables created from metadata."""

    from sqlalchemy.ext.asyncio import create_async_engine

    from app.db.base import Base
    # Trigger model imports so metadata is populated
    from app.db import models  # noqa: F401

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def async_session(async_engine):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    Session = async_sessionmaker(bind=async_engine, expire_on_commit=False)
    async with Session() as session:
        yield session

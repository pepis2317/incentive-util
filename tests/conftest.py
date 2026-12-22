import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import StaticPool

from app.main import app
from app.models.models import Base
from app.services.database import get_session


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # match the settings used by get_session
    async with AsyncSession(engine, expire_on_commit=False) as db:
        yield db

    await engine.dispose()  # the in-memory database goes with it


@pytest_asyncio.fixture
async def client(session: AsyncSession):
    async def override_get_session():
        try:
            yield session
        finally:
            await session.rollback()

    app.dependency_overrides[get_session] = override_get_session
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c
    app.dependency_overrides.clear()

"""
Async SQLAlchemy engine and session factory.
Uses SQLite via aiosqlite for MVP. To switch to PostgreSQL:
  1. pip install asyncpg
  2. Change the connection string in get_engine() to postgresql+asyncpg://...
  3. Remove the connect_args (SQLite-specific)
"""
import os
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from persistence.models import Base

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine(db_path: str = "data/simulation.db") -> AsyncEngine:
    global _engine
    if _engine is None:
        # Ensure the data directory exists
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        _engine = create_async_engine(
            f"sqlite+aiosqlite:///{db_path}",
            echo=False,
            connect_args={"check_same_thread": False},
        )
    return _engine


def get_session_factory(db_path: str = "data/simulation.db") -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        engine = get_engine(db_path)
        _session_factory = async_sessionmaker(engine, expire_on_commit=False)
    return _session_factory


async def init_db(db_path: str = "data/simulation.db") -> None:
    """Create all tables if they don't exist. Call once at startup."""
    engine = get_engine(db_path)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def close_db() -> None:
    """Dispose the engine. Call on shutdown."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None

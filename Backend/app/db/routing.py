"""Lifespan-owned async engine and request-owned, read-only spatial sessions."""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import unquote, urlsplit

from fastapi import HTTPException, Request
from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings


class RoutingDatabase:
    def __init__(self) -> None:
        self.engine: AsyncEngine | None = None
        self.factory: async_sessionmaker[AsyncSession] | None = None

    def configure(self) -> None:
        if not settings.ROUTING_ENABLED:
            return
        parsed = urlsplit(settings.DATABASE_URL)
        if parsed.scheme not in {"postgres", "postgresql"} or not parsed.hostname or not parsed.password:
            raise ValueError("Routing requires a PostgreSQL DATABASE_URL")
        host = parsed.hostname
        user = unquote(parsed.username or "postgres")
        port = parsed.port or 5432
        if settings.ROUTING_DB_POOLER_HOST:
            host = settings.ROUTING_DB_POOLER_HOST
            if not host.endswith(".pooler.supabase.com") or "/" in host:
                raise ValueError("Use the configured Supabase session pooler hostname")
            project = (urlsplit(settings.SUPABASE_URL).hostname or "").split(".")[0]
            user = f"postgres.{project}"
            port = 5432
        url = URL.create("postgresql+psycopg", username=user, password=unquote(parsed.password), host=host,
                         port=port, database=unquote(parsed.path.lstrip("/") or "postgres"))
        self.engine = create_async_engine(url, pool_size=4, max_overflow=0, pool_timeout=0.1,
            pool_pre_ping=True, hide_parameters=True,
            connect_args={"sslmode": settings.ROUTING_SSL_MODE, "connect_timeout": 5, "prepare_threshold": None,
                          **({"sslrootcert": settings.ROUTING_SSL_ROOT_CERT}
                             if settings.ROUTING_SSL_MODE == "verify-full" else {})})
        self.factory = async_sessionmaker(self.engine, expire_on_commit=False, autoflush=False)

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        if self.factory is None:
            raise HTTPException(503, "Hazard-aware routing is not available yet.")
        async with self.factory() as session:
            async with session.begin():
                await session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
                await session.execute(text("SET LOCAL ROLE resq_router"))
                # Spatial graph queries are latency-bound: cold JIT compilation
                # can exceed the entire route deadline before execution begins.
                await session.execute(text("SELECT set_config('statement_timeout', :timeout, true), "
                                           "set_config('jit', 'off', true)"),
                                      {"timeout": str(settings.ROUTING_STATEMENT_TIMEOUT_MS)})
                yield session

    async def close(self) -> None:
        if self.engine is not None:
            await self.engine.dispose()


async def get_routing_session(request: Request) -> AsyncIterator[AsyncSession]:
    database: RoutingDatabase = request.app.state.routing_database
    try:
        async with database.session() as session:
            yield session
    except HTTPException:
        raise
    except Exception:
        # Never include driver exceptions: they can contain credentials or GPS parameters.
        raise HTTPException(503, "The routing database is temporarily unavailable. Please try again.") from None

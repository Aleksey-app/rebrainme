"""Global asyncpg pool para Postgres, creado perezosamente una sola vez."""

from __future__ import annotations

import asyncpg

from .config import settings

_pool: asyncpg.Pool | None = None


async def get_pool() -> asyncpg.Pool:
    """Devuelve el pool global, creandolo en el primer acceso."""
    global _pool
    if _pool is None:
        _pool = await asyncpg.create_pool(
            dsn=settings.STAND_DATABASE_URL,
            min_size=1,
            max_size=10,
        )
    return _pool


async def close_pool() -> None:
    """Cierra el pool global (invocar al apagar el servidor)."""
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None

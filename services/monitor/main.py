import asyncio
import logging
from contextlib import asynccontextmanager

import redis.asyncio as redis
from fastapi import FastAPI
from faststream.redis import RedisBroker

from shared.settings import Settings

from .poller import poll_all_feeds

logger = logging.getLogger(__name__)

_broker: RedisBroker | None = None
_redis_client: redis.Redis | None = None
_background_task: asyncio.Task | None = None
_poll_lock = asyncio.Lock()


async def _scheduler_loop(broker: RedisBroker, redis_client: redis.Redis) -> None:
    while True:
        await asyncio.sleep(Settings().poll_interval_seconds)
        async with _poll_lock:
            try:
                n = await poll_all_feeds(broker, redis_client)
                logger.info("Scheduled poll published %d new items", n)
            except Exception:  # noqa: BLE001 — scheduler must keep running
                logger.exception("Scheduled poll failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _broker, _redis_client, _background_task
    settings = Settings()
    _broker = RedisBroker(settings.redis_url)
    await _broker.connect()
    _redis_client = redis.Redis.from_url(settings.redis_url, decode_responses=True)
    _background_task = asyncio.create_task(_scheduler_loop(_broker, _redis_client))
    try:
        yield
    finally:
        if _background_task is not None:
            _background_task.cancel()
            try:
                await _background_task
            except asyncio.CancelledError:
                pass
        if _redis_client is not None:
            await _redis_client.aclose()
        if _broker is not None:
            await _broker.close()
            _broker = None


app = FastAPI(lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/refresh")
async def refresh() -> dict[str, int]:
    if _broker is None or _redis_client is None:
        return {"new_items": 0}
    async with _poll_lock:
        n = await poll_all_feeds(_broker, _redis_client)
    return {"new_items": n}

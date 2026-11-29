import asyncio
import logging
from contextlib import asynccontextmanager

import asyncpg
from faststream import FastStream
from faststream.redis import RedisBroker

from shared.schemas import NewsMessage
from shared.settings import Settings

from .ner import extract_entities, load_model

logger = logging.getLogger(__name__)

settings = Settings()
broker = RedisBroker(settings.redis_url)

_db_pool: asyncpg.Pool | None = None


@asynccontextmanager
async def lifespan():
    global _db_pool
    load_model()
    _db_pool = await asyncpg.create_pool(settings.postgres_dsn)
    try:
        yield
    finally:
        if _db_pool is not None:
            await _db_pool.close()


app = FastStream(broker, lifespan=lifespan)


@broker.subscriber("news")
async def handle_news(body: str) -> None:
    news = NewsMessage.model_validate_json(body)
    if _db_pool is None:
        logger.error("DB pool not initialized; cannot process message %s", news.link)
        return

    try:
        row = await _db_pool.fetchrow(
            "INSERT INTO news (source, title, link, published_at, text) "
            "VALUES ($1, $2, $3, $4, $5) "
            "ON CONFLICT (link) DO NOTHING RETURNING id",
            news.source,
            news.title,
            news.link,
            news.published_at,
            news.text,
        )

        if row is None:
            logger.info("Duplicate news skipped: %s", news.link)
            return

        news_id = row["id"]

        entities = await asyncio.to_thread(extract_entities, news.title + ". " + news.text)

        for entity_text, entity_label, count in entities:
            await _db_pool.execute(
                "INSERT INTO entities (news_id, text, label, count) VALUES ($1, $2, $3, $4)",
                news_id,
                entity_text,
                entity_label,
                count,
            )

    except Exception:  # noqa: BLE001 — one message must not crash the worker
        logger.exception("Failed to process message: %s", news.link)

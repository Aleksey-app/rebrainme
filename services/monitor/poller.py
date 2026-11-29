import asyncio
import html
import logging
import re
from datetime import datetime
from typing import Any

import feedparser
import httpx
import redis.asyncio as redis
from faststream.redis import RedisBroker

from shared.schemas import NewsMessage
from shared.settings import Settings

logger = logging.getLogger(__name__)

_HTML_TAG_RE = re.compile(r"<[^>]+>")

_SHORT_FEED_IDS: dict[str, str] = {
    "ria.ru": "ria",
    "kommersant.ru": "kommersant",
    "tass.ru": "tass",
}


def _feed_source_id(url: str) -> str:
    host = url.split("//", 1)[-1].split("/", 1)[0].removeprefix("www.")
    return _SHORT_FEED_IDS.get(host, host.split(".", 1)[0])


def _strip_html(raw: str) -> str:
    return html.unescape(_HTML_TAG_RE.sub("", raw or "")).strip()


def _parse_published(parsed: Any) -> datetime | None:
    if not parsed:
        return None
    try:
        return datetime(*parsed[:6])
    except (TypeError, ValueError, IndexError):
        return None


async def poll_all_feeds(broker: RedisBroker, redis_client: redis.Redis) -> int:
    settings = Settings()
    published = 0
    async with httpx.AsyncClient(
        timeout=15.0,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
        },
    ) as client:
        for url in settings.rss_feed_list():
            try:
                response = await client.get(url)
                response.raise_for_status()
                parsed = await asyncio.to_thread(feedparser.parse, response.content)
            except Exception as exc:  # noqa: BLE001 — one feed must not abort the rest
                logger.warning("Failed to poll %s: %s", url, exc)
                continue

            source = _feed_source_id(url)
            for entry in parsed.entries:
                message = NewsMessage(
                    source=source,
                    title=entry.get("title", ""),
                    link=entry.get("link", ""),
                    published_at=_parse_published(
                        entry.get("published_parsed") or entry.get("updated_parsed")
                    ),
                    text=_strip_html(entry.get("summary", "")),
                )

                added = await redis_client.sadd("seen_links", message.link)
                if added == 1:
                    await broker.publish(message.model_dump_json(), channel="news")
                    published += 1

        await redis_client.expire("seen_links", 259200)

    return published

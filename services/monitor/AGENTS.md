# AGENTS.md — monitor

FastAPI RSS poller. Polls feeds via httpx + feedparser on schedule or POST /refresh.
Dedup: link checked via SADD in Redis set "seen_links" before publishing.
Publishes only new links as `model_dump_json()` to channel "news".
Endpoints: GET /health, POST /refresh.
Redis: RedisBroker for publish, separate redis.asyncio client for dedup.
TTL: "seen_links" set expires after 3 days.

Message format: docs/architecture/message-contract.md

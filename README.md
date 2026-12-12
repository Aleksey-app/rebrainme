# Event-driven RSS Monitor

Event-driven system: monitor (RSS poller + FastAPI) → Redis (broker) → worker (FastStream + SpaCy NER) → PostgreSQL.

## Architecture
```text
RSS (РИА, ТАСС, Ъ)
      │  poll каждые 5 мин / POST /refresh
      ▼
┌─────────────┐  publish   ┌─────────┐  consume   ┌──────────────────┐
│  monitor    │───────────▶ │  redis  │───────────▶ │  worker          │
│  FastAPI +  │             │(broker) │             │  FastStream +    │
│  feedparser │             └─────────┘             │  SpaCy ru_core   │
└─────────────┘                                   └──────┬───────────┘
                                                         │
                                                   ┌──────▼──────┐
                                                   │ postgres:16 │
                                                   └─────────────┘
```

**Data flow:**
1. `monitor` polls RSS feeds on schedule (or via `POST /refresh`)
2. Each new item is published as a JSON message to the Redis channel `news`
3. `worker` consumes messages from `news`, runs SpaCy NER, and writes to PostgreSQL
4. `news` table is deduplicated by `link` (`ON CONFLICT DO NOTHING`)

## Stack

- Python 3.12
- Package manager: `uv`
- Linter/formatter: `ruff`
- Monitor: FastAPI, httpx, feedparser, RedisBroker (FastStream)
- Worker: FastStream (RedisBroker), SpaCy `ru_core_news_sm`, asyncpg
- Broker: Redis
- Database: PostgreSQL 16

## Broker choice

Redis выбран как самый простой в эксплуатации брокер. FastStream предоставляет готовый
RedisBroker с декларативными подписчиками и автоматической pydantic-валидацией, что
достаточно для ожидаемой нагрузки (десятки сообщений в час) с большим запасом.

Честное ограничение: монитор публикует в Redis pub/sub канал (fire-and-forget) — сообщения,
опубликованные пока воркер остановлен, теряются. Для production-надёжности естественное улучшение —
Redis streams.

## Run

```bash
cp .env.example .env
docker compose up --build
```

Endpoints (monitor, port 8000):

- `GET  /health` → `{"status": "ok"}`
- `POST /refresh` → `{"new_items": N}` — out-of-schedule poll of all feeds

Verify:

```bash
curl http://127.0.0.1:8000/health
curl -X POST http://127.0.0.1:8000/refresh
```

Check the database:

```sql
SELECT n.source, n.title, n.link, e.text, e.label, e.count
FROM news n
JOIN entities e ON e.news_id = n.id
ORDER BY n.created_at DESC
LIMIT 20;
```

## Observations: Plan/Act workflow

Проект собирался вехами (M1 skeleton → M2 compose → M3 shared code → M4 monitor → M5 worker → M6 docs).
Планирование отделялось от генерации кода: сильная модель/архитектор составляла план, дешёвая модель
выполняла рутинную реалификацию.

Найдено и исправлено пять интеграционных багов, все на границах компонентов:

1. Галлюцинированный API: код вызывал несуществующий атрибут `RedisBroker.redis` для низкоуровнего
   `SADD` — пойман smoke-тестом. Исправлено разделением FastStream (только `publish`) и отдельного
   клиента `redis.asyncio` (dedup).
2. Сетевые контейнеры: `REDIS_URL=localhost` внутри контейнера вместо `redis://redis:6379/0` — модель
   не знала runtime-окружения.
3. Контракт `.env`: переменные `POSTGRES_*`, потребляемые docker compose, вызывали `extra_forbidden`
   в pydantic-settings — два потребителя одного конфиг-файла.
4. Сигнатура lifespan FastStream: эта версия не инжектит объект приложения — исправлено параметр-less
   `lifespan()` с module-level state.
5. Несоответствие сериализации: монитор опубликовал JSON-строку, подписчик ждал dict — исправлено
   через `model_validate_json` на сыром теле.

Выводы: все пять багов были на интерфейсах, ни один не в бизнес-логике. Дешёвая модель экономит
бюджет на рутинной генерации, но требует явных контрактов в промптах (CRITICAL блоки помогали)
и smoke-теста после каждого шага. Чекпоинты/коммиты использовались для чистого отката неудач.

## Notes

- The SpaCy model `ru_core_news_sm` is baked into the worker image at build time (`RUN uv run python -m spacy download ru_core_news_sm`) — model weights are never committed to the repo.
- `REDIS_URL=redis://localhost:6379/0` in `.env.example` is for local (host) runs; inside `docker-compose` it is overridden to `redis://redis:6379/0` because containers resolve services by name.
- RSS feeds are configured in `.env.example` (`RSS_FEEDS`): РИА, Коммерсантъ, ТАСС — см. `RSS_FEEDS` в `.env.example`.
- Containers run with `uv run --no-sync` so startup does not require network access; dependencies are installed at image build time.

## Result

Пример вывода воркера: новости из трёх агентств и извлечённые SpaCy-сущности (PER / ORG / LOC) в PostgreSQL:

![Entities extracted by the worker](docs/img/db-output.png)

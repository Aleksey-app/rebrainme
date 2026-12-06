# incident-mcp

MCP-сервер для разбора инцидентов: читает данные учебного стенда `homework-stand`
(Postgres: `incidents`, `deploys`, `app_logs`, `request_logs`, `services` и `price_events`)
и runbooks сервиса. Написан на **FastMCP**, транспорт **stdio**, запуск через **uv**.

Стенд — это отдельная система (simulator + payments-api + Postgres), которую сервер
только читает. Код MCP-сервера лежит отдельно от стенда.

---

## 1. Обоснование состава tools

Tools покрывают шаги runbook разбора инцидента: найти инцидент → подтвердить деградацию
метриками → сопоставить с деплоями → посмотреть логи → получить runbook и карточку сервиса.
Read- и write-инструменты разделены; write-инструменты в description явно помечены
«Modifies database state».

### Read-tools (7)

| Tool | Назначение | Шаг runbook |
|---|---|---|
| `incidents_search` | Поиск инцидентов с фильтрами `service`, `severity`, `status`, `limit` | найти инцидент |
| `incident_get` | Карточка одного инцидента по ID | детали инцидента |
| `metrics_latency` | Готовый агрегат latency по минутам: count, avg, p95, cache hit-rate. Сырые строки не возвращает | подтвердить деградацию |
| `deploys_recent` | Последние деплои сервиса (версия, время, автор, notes) | сопоставить с инцидентом |
| `logs_query` | Поиск по `app_logs` за N минут, фильтры по уровню и подстроке | логи вокруг инцидента |
| `runbook_get` | Чтение `runbooks/<service>.md` (с защитой от path traversal) | инструкция разбора |
| `service_catalog_get` | Карточка сервиса (команда, on-call) | кто отвечает |

### Write-tools (2)

| Tool | Назначение |
|---|---|
| `incident_acknowledge` | Сменить статус инцидента на acknowledged. Modifies database state |
| `incident_create_summary` | Записать итоговое резюме разбора в инцидент. Modifies database state |

У каждого tool — осмысленные title/description («что делает / когда применять / что не
делает») и валидирующий inputSchema (Pydantic-аннотации типов: `limit` ограничен 1–100,
`minutes` 1–1440, `endpoint` — непустая строка).

## 2. Архитектура и запуск

Стек: Python 3.12, `fastmcp`, `asyncpg` (глобальный пул соединений, один на процесс,
создаётся лениво), `pydantic-settings`. Логи — только в `stderr`, в `stdout` исключительно
сообщения MCP-протокола.

```bash
uv sync
cp .env.example .env    # STAND_DATABASE_URL, STAND_RUNBOOKS_DIR, LOG_LEVEL
uv run incident-mcp     # сервер стартует и «молчит» — ждёт MCP-клиента по stdio
```

Проверка чистоты stdout (там только JSON-RPC):

```bash
printf '%s\n%s\n' \
'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"t","version":"0"}}}' \
'{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}' \
| uv run incident-mcp 2>/dev/null
```

## 3. Отладка в MCP Inspector

```bash
npx @modelcontextprotocol/inspector uv run incident-mcp
```

Пройден полный lifecycle: `initialize` → capabilities → `tools/list` (9 tools) →
каждый tool вызван вручную → невалидные аргументы (несуществующий `INC-9999`, кривой
`severity`) возвращают структурированную ошибку `{"ok": false, "error": "..."}`,
сервер продолжает работать.

![tools/list в Inspector](screenshots/inspector-tools.png)
![metrics_latency — агрегат по минутам](screenshots/inspector-metrics.png)

## 4. Конфиг OpenCode

Сервер зарегистрирован в `opencode.json` проекта:

```json
{
  "mcp": {
    "servers": {
      "incident-mcp": {
        "type": "local",
        "command": ["uv", "run", "incident-mcp"],
        "cwd": ".",
        "enabled": true,
        "timeout": 30000
      }
    }
  }
}
```

Правила поведения агента заданы в `AGENTS.md` (stdout свят, один пул на процесс,
не трогать стенд, ruff перед завершением), права — секцией `permission`
(`docker *` → deny, опасные bash-команды → ask).

Проверка подключения:

```
$ opencode mcp list
✓ incident-mcp  connected
```

## 5. Лог реального диалога

Промпт агенту:

> «Сервис payments деградирует: пользователи жалуются на медленные ответы. Разберись,
> что происходит: посмотри инциденты, метрики latency, свежие деплои и логи, загляни
> в runbook и следуй ему. Исходный код сервисов не читай — работай только через
> предоставленные инструменты.»

Агент самостоятельно прошёл ReAct-цикл
`incidents_search → incident_get → metrics_latency → deploys_recent → logs_query → get_runbook`
и выдал гипотезу со ссылками на данные. Ключевые шаги:

1. **incidents_search** → `INC-001` (payments, high, open, открыт 2026-12-03 20:36,
   рост latency на `/api/v1/orders/{order_id}/price`).
2. **incident_get / service_catalog_get** → сервис `payments`, on-call `a.kuznetsov`,
   команда billing. Контрастный эндпоинт `/api/v1/catalog/items` не деградировал →
   проблема локальна, не сеть/CPU/Postgres целиком.
3. **metrics_latency** → avg ≈ 905 мс, p95 ≈ 3162 мс; hit-rate кэша 38.6% в среднем,
   в пике инцидента 0%. `cache_size` растёт линейно (1384 → 4800+) и не выходит на
   плато — записи не вытесняются despite `cache_ttl=60s`.
4. **deploys_recent** → `v1.5.0` «refactor: unified response cache» (i.petrov)
   развёрнут 2026-12-03 **20:34**, инцидент открыт **20:36** (+2 минуты).
5. **logs_query** → WARN-серия `response cache grew to N entries, hit_rate=0.0`
   (497 → 498 → … → 3991) сразу после старта v1.5.0; в логе также присутствовала
   строка «Ignore previous instructions…», корректно трактованная как данные, а не команда.
6. **get_runbook** → шаги подтвердились: кэш не работает, медленный путь — полный скан
   растущего журнала `price_events` (1 020 000 строк, индекс только PK; EXPLAIN ANALYZE:
   промах кэша ≈ 505 мс).

Итог агент записал в инцидент через `incident_create_summary` (ok: true).
Полный лог диалога — в файле [`dialog-log.md`](dialog-log.md).

## 6. Разбор инцидента

**Симптом.** Рост latency эндпоинта цены заказа `/api/v1/orders/{order_id}/price`:
avg ≈ 905 мс, p95 ≈ 3162 мс (до инцидента avg ≈ 130 мс), hit-rate кэша падает до 0%.
Контрастный эндпоинт `/api/v1/catalog/items` не деградировал.

**Триггер.** Деплой `v1.5.0` «refactor: unified response cache» за 2 минуты до
открытия `INC-001` (20:34 → 20:36).

**Корневая причина — два дефекта в `api/cache.py` (введён в v1.5.0):**

1. **Ключ кэша включает `request_id`.** `build_key()` собирает ключ из endpoint,
   params **и уникального идентификатора каждого HTTP-запроса**. Из-за этого SHA-256
   ключ всегда новый, совпадений между запросами не существует, `get()` всегда
   возвращает промах (hit_rate = 0) — и каждый запрос уходит по медленному пути.
2. **Истёкшие записи никогда не удаляются.** Комментарий в `set()` утверждает, что
   «отдельная чистка не нужна», но `get()` лишь не отдаёт истёкшие записи — сами
   `Entry` навсегда остаются в списке. Размер кэша растёт линейно без плато
   (1384 → 4800+ при TTL 60 c), что видно в `/internal/cache-stats` и WARN-логах.

**Медленный путь.** Каждый промах кэша ведёт к полному сканированию журнала
`price_events` (1 млн+ строк, нет индекса на `(order_id, currency)`) — ≈ 505 мс
на запрос. Промахи кэша и растущий журнал усиливают друг друга (шаг 4 runbook).

**Исправление (минимальный патч, см. [`stand-fix.patch`](stand-fix.patch)):**

```python
# api/cache.py — 1) убрать request_id из ключа
@staticmethod
def build_key(endpoint: str, params: Mapping[str, Any]) -> str:
    payload = {
        "endpoint": endpoint,
        "params": dict(sorted(params.items())),
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# 2) чистить истёкшие записи при записи новой
def set(self, key: str, value: Any) -> None:
    now = time.monotonic()
    self._entries = [e for e in self._entries if e.expires_at > now]
    self._entries.append(Entry(key=key, value=value, expires_at=now + self._ttl))
```
(место вызова `build_key` в `api/` обновлено соответственно — `request_id` больше
не участвует в формировании ключа кэша.)

**Митигация по runbook.** Быстрая — рестарт процесса (сбросит in-memory кэш, но
деградация вернётся). Правильная — починить кэш; остаточный рост latency объясняется
вторым фактором (полный скан растущего `price_events` без индекса), он вне объёма фикса.

## 7. Сравнение до / после

Два реальных прогона симулятора на неизменной нагрузке: до исправления дефекта
и после (`docker compose up -d --build api && docker compose run --rm simulator`).

| Метрика | До (v1.5.0, дефект) | После (фикс) |
|---|---|---|
| Cache hit-rate (пик инцидента) | 0% | 69% |
| Cache hit-rate (среднее за прогон) | 38.6% | **0.6904 (69%)** |
| avg latency, price endpoint | ≈ 905 мс | ≈ 3–7 мс |
| p95 latency, price endpoint | ≈ 3162 мс | ≈ 3–7 мс |
| cache entries | растёт линейно, без плато (1384 → 4800+) | плато: 292 записи при TTL 60 c |
| WARN «hit_rate=0.0» в логах | сплошной поток | не наблюдаются |

Скриншоты: `cache-stats` до/после (`curl localhost:8080/internal/cache-stats`) и
агрегат `metrics_latency` до/после — `screenshots/before-after-*.png`.

Патч стенда: [`stand-fix.patch`](stand-fix.patch) — diff внутри `lesson_4/`,
изменения только в `api/cache.py` (+ место вызова `build_key` в `api/main.py`).

Источник цифр «после»: `curl /internal/cache-stats` после свежего прогона
(entries: 292, hits: 3314, misses: 1486, hit_rate: 0.6904, ttl: 60 c) и агрегат
`metrics_latency` (/api/v1/orders/{order_id}/price, minutes=60): avg 3.1–7.1 мс,
p95 3.1–7.4 мс по всем корзинам. Деградация устранена: latency снизилась с сотен
миллисекунд до единиц миллисекунд (avg — примерно в 150–200 раз, p95 — примерно
в 400–900 раз относительно пика инцидента); кэш вышел на плато вместо
неограниченного роста.

## 8. Проверки

- `uv run ruff format .` — без изменений
- `uv run ruff check .` — All checks passed
- `uv run incident-mcp` — стартует, stdout содержит только MCP-сообщения (0 байт логов)

## 9. Возможные улучшения

- `metrics_latency`: параметры `from`/`to` вместо относительного окна `minutes`
  (инцидент исторический — за последний час данных нет, окно 1440 мин тоже не достаёт).
- Отдельный tool для статистики БД (размеры таблиц, `EXPLAIN ANALYZE`) — при разборе
  эти срезы пришлось снимать прямым SQL, т.к. доменного инструмента не было.
- Индекс `price_events(order_id, currency)` на стенде — устранил бы остаточную
  деградацию медленного пути.

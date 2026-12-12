# OpenCode Headless Stand (Docker)

Учебный стенд: OpenCode развёрнут как **headless-сервис в Docker** с доступом через веб-интерфейс и HTTP API. Агент работает с git-репозиторием, смонтированным в `/workspace`, используя бесплатную модель **Nemotron 3.5 Lightning Free** (провайдер `opencode`, ключ OpenCode Zen/API).

## Архитектура

```
Браузер / curl
   │  (basic-auth: admin/admin)
   ▼
OpenCode Server (Docker, порт 4096)
   ├── команда: opencode serve --hostname 0.0.0.0 --port 4096
   ├── рабочая директория: /workspace  ←  монтируется ./repository (git-репозиторий)
   ├── модель по умолчанию: opencode/nemotron-3.5-lightning-free
   ├── small_model (title-агент): та же — чтобы не дёргать платный gpt-5.4-nano
   └── ключ провайдера: OPENCODE_API_KEY из .env
```

## Структура проекта

```
opencode_stand/
├── .env                  # OPENCODE_API_KEY=oc_sk_...  (НЕ коммитится)
├── .env.example          # шаблон без секрета
├── .gitignore            # исключает .env и repository/
├── Dockerfile            # базовый образ + git + safe.directory
├── docker-compose.yml    # сервис, тома, порты
├── opencode-config.json  # дефолтная модель сервера
└── repository/           # git-репозиторий, с которым работает агент (НЕ коммитится)
    ├── .git/
    ├── main.py           # демо-проект: функция calculate_price
    └── opencode.json     # проектный конфиг (дефолт модели)
```

## Файлы

### Dockerfile

```dockerfile
FROM ghcr.io/anomalyco/opencode

RUN apk add --no-cache git ca-certificates \
 && git config --system --add safe.directory '*'
```

`safe.directory '*'` нужен, чтобы git внутри контейнера доверял файлам, смонтированным с UID хоста.

### docker-compose.yml

```yaml
services:
  opencode:
    build: .
    working_dir: /workspace
    restart: unless-stopped

    ports:
      - "4096:4096"

    env_file:
      - .env

    environment:
      OPENCODE_SERVER_USERNAME: admin
      OPENCODE_SERVER_PASSWORD: admin

    volumes:
      - ./repository:/workspace
      - ./opencode-config.json:/root/.config/opencode/opencode.json:ro
      - opencode-data:/root/.local/share/opencode

    # ВНИМАНИЕ: в образе ENTRYPOINT=opencode, поэтому командную
    # оболочку задаём через entrypoint, а не через command:
    entrypoint: ["/bin/sh", "-c"]
    command:
      - cd /workspace && exec opencode serve --hostname 0.0.0.0 --port 4096

volumes:
  opencode-data:
```

`opencode-data` — именованный volume с базой сессий (`opencode.db`). Сессии переживают перезагрузки; удаляются только `docker compose down -v`.

### opencode-config.json (глобальный конфиг сервера)

```json
{
  "model": "opencode/nemotron-3.5-lightning-free",
  "small_model": "opencode/nemotron-3.5-lightning-free"
}
```

`small_model` обязателен: без него служебный title-агент жёстко уходит на платный `gpt-5.4-nano` и зависает с ошибкой 402 (issue anomalyco/opencode#54692).

## Быстрый старт

```bash
# 1. Клонировать стенд и войти в директорию
cd opencode_stand

# 2. Создать .env и вписать свой ключ (получить на opencode.ai/console)
cp .env.example .env
nano .env    # OPENCODE_API_KEY=oc_sk_...

# 3. Собрать и запустить
docker compose up -d --build

# 4. Проверить, что сервер поднялся и видит проект
curl -s -u admin:admin http://localhost:4096/project | jq '[.[] | {id, worktree}]'
# ожидается worktree: "/workspace"
```

- Веб-интерфейс: `http://localhost:4096/app` (логин `admin`, пароль `admin`)
- OpenAPI-спека API: `http://localhost:4096/doc`
- После перезагрузки машины контейнер поднимется сам (`restart: unless-stopped`); при необходимости — `docker compose up -d`

## Работа через API

Все запросы к сессиям проекта `/workspace` требуют параметр `directory` (сессии раздельны по проектам). ID сессий **регистрозависимы**.

```bash
# Создать сессию
SESSION_ID=$(curl -s -u admin:admin -X POST http://localhost:4096/session \
  -H "Content-Type: application/json" \
  -d '{"title":"Новая сессия"}' | jq -r '.id')

echo "Session ID: $SESSION_ID"

# Отправить сообщение (модель указываем явно; generation асинхронная — 10–60 сек)
curl -s -u admin:admin -X POST \
  "http://localhost:4096/session/${SESSION_ID}/message?directory=/workspace" \
  -H "Content-Type: application/json" \
  -d '{
    "model": { "providerID": "opencode", "modelID": "nemotron-3.5-lightning-free" },
    "parts": [{ "type": "text",
      "text": "Какие файлы в твоей рабочей директории? Что делает функция calculate_price в main.py и при каком условии она бросает исключение?" }]
  }' | jq '{err: .info.error.data.message, id: .info.id}'

# Прочитать сообщения сессии (после паузы в ~30–60 сек)
curl -s -u admin:admin \
  "http://localhost:4096/session/${SESSION_ID}/message?directory=/workspace" \
  | jq '(if type=="array" then . else [.[]] end)
        | map({role: (.info.role // .role),
               model: (.info.modelID // .modelID),
               text: ([((.parts // [])[]? | select(.type=="text") | .text)] | join(" "))})'
```

## Проверка, что агент работает с проектом

Контрольный вопрос: *«Что делает функция calculate_price в main.py и при каком условии она бросает исключение?»*

Корректный ответ цитирует код: функция вычисляет цену со скидкой по формуле `base * (1 - discount_percent / 100)` и бросает `ValueError("Скидка слишком большая")` при `discount_percent > 90`. Эти детали нельзя угадать — только прочитать из смонтированного репозитория.

## Грабли, на которые  наступил

| Симптом | Причина | Решение |
|---|---|---|
| «Набор букв» на `localhost:4096` | Это API (`/doc`), не UI | Веб-интерфейс на `/app` |
| 403 «workspace doesn't have OpenCode Go» | Модели каталога `opencode-go` требуют платную подписку; ключ относится к провайдеру `opencode` | Явно указывать `"providerID": "opencode"` и модель с суффиксом `-free` |
| 402 GPT-5.4 Nano при каждом новом вопросе в вебе | Title-агент жёстко зашит на платный `gpt-5.4-nano`, сессия зависает без ответа | `small_model` в `opencode-config.json` |
| Веб-сессии «не видят» проект, `/project` показывает только `global` | Сервер стартовал не из `/workspace` | `entrypoint: ["/bin/sh","-c"]` + `cd /workspace && exec opencode serve ...` |
| Контейнер падает сразу после старта (exit 1, в COMMAND виден `opencode sh -c ...`) | В образе ENTRYPOINT=`opencode`, наш command прицепился его аргументами | Задать `entrypoint` явно (см. compose выше) |
| git не признаёт репозиторий в /workspace | Файлы смонтированы с чужим UID | `git config --system --add safe.directory '*'` в Dockerfile |
| `Session not found` при верном на вид ID | ID регистрозависим; сессии разделены по проектам | Точная копипаста ID + `?directory=/workspace` |

## Безопасность

- `.env` с реальным ключом в git **не попадает** (`.gitignore`). Перед первым коммитом проверить: `git status` не должен показывать `.env`.
- Свои реальные `admin/admin` при желании поменять в `docker-compose.yml` (`OPENCODE_SERVER_USERNAME` / `OPENCODE_SERVER_PASSWORD`).

## Полезные команды

```bash
docker compose up -d --build     # собрать и запустить
docker compose logs -f opencode  # логи сервера
docker compose restart opencode  # перезапуск (volume сохраняется)
docker compose down              # остановить (volume сохраняется)
docker compose down -v           # остановить И удалить все сессии (!)
```
## Примеры работы стенда

### Веб-интерфейс: диалог агента с проектом

![Диалог в веб-интерфейсе OpenCode: вопрос о функции calculate_price и ответ, цитирующий main.py](screenshots/web-ui.png)

*Сессия в проекте `/workspace`: агент прочитал смонтированный репозиторий и ответил деталями кода (формула расчёта цены, условие `discount_percent > 90`). Модель — Nemotron 3.5 Lightning Free, провайдер OpenCode.*

### Работа через HTTP API: полный цикл в терминале

![Терминал: создание сессии через POST /session, отправка сообщения и JSON-ответ агента](screenshots/api-terminal.png)

*Сессия создана через API, сообщение отправлено методом POST с явным указанием модели, в ответе — осмысленный анализ файлов проекта.*

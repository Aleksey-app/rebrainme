# Data model: таблицы news и entities

Источник схемы: `migrations/init.sql`, применяется при старте контейнера PostgreSQL
через `/docker-entrypoint-initdb.d/`.

## Таблица news

| Поле | Тип | Ограничения |
|------|-----|-------------|
| id | SERIAL | PRIMARY KEY |
| source | TEXT | NOT NULL |
| title | TEXT | NOT NULL |
| link | TEXT | NOT NULL, UNIQUE |
| published_at | TIMESTAMPTZ | nullable |
| text | TEXT | nullable |
| created_at | TIMESTAMPTZ | DEFAULT now() |

- `link` — источник уникальности новости. Повторная вставка с тем же `link` не
  создаёт дубликата.
- `created_at` заполняется сервером автоматически; `published_at` берётся из RSS и
  может отсутствовать.

## Таблица entities

| Поле | Тип | Ограничения |
|------|-----|-------------|
| id | SERIAL | PRIMARY KEY |
| news_id | INTEGER | NOT NULL, REFERENCES news(id) ON DELETE CASCADE |
| text | TEXT | NOT NULL |
| label | TEXT | NOT NULL |
| count | INTEGER | DEFAULT 1 |

- На одну новость может приходиться несколько сущностей.
- Каскадное удаление: при удалении строки `news` удаляются все связанные `entities`.
- Сущности агрегируются по паре (текст, метка) внутри одного сообщения; одинаковая
  сущность в разных новостях создаёт отдельные ряды. NER извлекается для меток
  PER, ORG, LOC.

## Дедупликация на уровне БД

- Единственное ограничение уникальности: `news.link` (UNIQUE).
- В worker вставка выполняется через
  `INSERT ... ON CONFLICT (link) DO NOTHING RETURNING id`. При конфликте возвращается
  NULL, и обработка сообщения завершается без записи сущностей.
- Ограничений уникальности на таблице `entities` нет: нет ограничения на уникальность
  пары `(news_id, text, label)` и на повтор сущности между разными новостями.

## Не определено в коде

- миграционный инструмент (alembic и т.п.) — только `init.sql`;
- дополнительные индексы помимо PRIMARY KEY и UNIQUE на `link`.

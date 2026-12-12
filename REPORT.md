# REPORT.md — Harness Engineering

## Дерево harness'а

Корневой AGENTS.md — 27 строк (лимит ~100 выдержан). Два вложенных AGENTS.md по 11 и 10 строк:

```
AGENTS.md                          — карта проекта, указатели с условиями срабатывания
services/monitor/AGENTS.md         — правила monitor: RSS, дедуп через seen_links, публикация
services/worker/AGENTS.md          — правила worker: FastStream, spaCy-модель, ON CONFLICT
docs/
├── architecture/                  — карта системы (не пересказ кода)
│   ├── overview.md                — поток данных, компоненты, дедупликация, гарантии
│   ├── data-model.md              — таблицы news/entities, UNIQUE-предохранитель
│   └── message-contract.md        — контракт NewsMessage, сериализация, совместимость
├── design-docs/                   — валидированные решения
│   ├── core-beliefs.md            — 6 базовых принципов проекта
│   └── broker-choice.md           — почему Redis: кандидаты, цена, условия пересмотра
├── execution-plans/
│   └── 001-rss-retry.md           — план retry для RSS-лент (proposed)
├── technical-debt/
│   └── known-issues.md            — 5 реальных проблем с обоснованием отсрочки
└── principles/
    └── agent-workflow.md          — нормы работы агента в этом репозитории
memory/
├── active-context.md              — текущая задача и следующий шаг
├── progress.md                    — журнал сделанного
└── decisions.md                   — ADR-журнал (шаблон)
```

Указатели в корневом AGENTS.md сформулированы, например:
- «Before changing the API or message contract — docs/architecture/message-contract.md»
- «Before declaring an issue a bug or fixing it on the fly — docs/technical-debt/known-issues.md (the delay may be deliberate)»

AGENTS.md написаны на английском намеренно: они читаются агентом при каждой задаче, английский короче и дешевле по токенам. Docs/ на русском — они читаются человеком и загружаются агентом только по срабатыванию условия.

Старые CONVENTIONS.md / .clinerules из репозитория ДЗ №3 в новый репозиторий не переносились (`find . -name "CONVENTIONS.md" -o -name ".clinerules"` пуст) — правила разведены по docs/ без дублей.

## Разделение docs/ и memory/

docs/ — стабильное знание о системе: архитектура, контракты, принятые решения, известные проблемы. Оно меняется редко и только вместе с кодом. memory/ — изменчивое состояние работы: над чем работаем сейчас, что сделано, какие решения приняты по ходу. Разница в горизонте жизни: документ в docs/ должен быть верен после любого рефакторинга (тест «карта vs территория»), запись в memory/ живёт дни и регулярно перезаписывается. Поэтому docs/ пишутся при проектировании и ревьюятся человеком, а memory/ ведёт сам агент по указателям из AGENTS.md без ревью.

## Что пришлось выкинуть из черновиков агента

Черновики страдали тремя системными болезнями. (1) Пересказ кода вместо карты: упоминание декоратора `@broker.subscriber("news")`, деталь «NER из объединения title + ". " + text» — всё это молча устареет при первом рефакторинге; заменено формулировками уровня гарантий («worker подписан на канал news», «NER для меток PER/ORG/LOC»). (2) Дублирование между файлами: механизм `ON CONFLICT (link) DO NOTHING` был описан и в overview.md, и в data-model.md; TTL seen_links жил в трёх местах; разделы «Сериализация» и «Валидация» message-contract повторяли друг друга — деталь оставлена в одном файле-«владельце», остальные ссылаются. (3) Артефакты слабой модели: слова на чужих языках посреди русского текста («giù», «次の», «silently», «ripet»), опечатки («вершионирование», «лень» вместо «лента»), вырожденные правила («работа без плана не ведётся» вместо градации «значимая правка — с планом, тривиальная — без»). Ни один черновик не был принят с первого раза; при этом один раз модель корректно отработала условный пункт промпта (упоминание `ConfigDict` удалять, только если его нет в коде) — проверка по `shared/schemas.py` показала, что упоминание законно: класс реально используется.

## git diff memory/

Доказательство, что memory/ ведёт агент (коммит агента, каталог до этого не существовал):

```
$ git log --stat --oneline -- memory/
4fa7454 (HEAD -> harness) fix: заменить giù на остановлен в README.md
 memory/active-context.md | 2 ++
 memory/decisions.md      | 5 +++++
 memory/progress.md       | 2 ++
 3 files changed, 9 insertions(+)
```

Агент создал все три файла и внёс записи сам, по указателям из корневого AGENTS.md («Before starting any task — read memory/active-context.md; After completing a task — update memory/progress.md and memory/active-context.md»). Содержимое записей соответствует фактическому состоянию работы: выполненная задача (правка README) в progress.md, следующий шаг — реализация docs/execution-plans/001-rss-retry.md — в active-context.md, decisions.md — пустой шаблон ADR.

## Какое знание раньше приходилось пересказывать в промпте

До harness каждое обращение агента к проекту требовало пересказа контрактов: формат сообщения (JSON-строка, валидация pydantic на обеих сторонах), почему монитор не смешивает RedisBroker и redis.asyncio (результат интеграционного бага №1), что `news.link UNIQUE` — единственный предохранитель от дублей, что сообщения pub/sub теряются при выключенном воркере и это осознанный компромисс. Теперь это разложено по файлам: контракт — в docs/architecture/message-contract.md, принципы — в docs/design-docs/core-beliefs.md, осознанные компромиссы — в docs/design-docs/broker-choice.md и docs/technical-debt/known-issues.md. Пять межсервисных багов из README были найдены именно на границах компонентов, о которых агент не знал из кода, — теперь границы описаны в docs/, и промпт сводится к «выполни задачу по AGENTS.md».

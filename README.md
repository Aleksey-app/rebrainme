# Оптимизация Docker-образа с агентом

**Вариант B — docker-lab (Launch Control)**. Приложение: FastAPI-сервис `launch-control`
(эндпоинт `/health`, каталог запусков). Все правки вносил **AI-агент `opencode`**
(локальная слабая модель); моя роль — постановка задачи с проверяемыми критериями,
ревью предложений, решение «принять/отклонить» и независимые замеры.
Ни одно изменение не вошло в результат без подтверждения сборкой, тестами и smoke-проверкой.

## 0. Окружение и версии инструментов

Целевая платформа — локальный Docker-демон (вариант B не требует Kubernetes;
Helm/kubeconform не использовались). На других версиях цифры могут отличаться.

| Инструмент | Версия |
| --- | --- |
| Docker | 29.9.3 |
| CPython (в образе) | 3.12.16 |
| uv | 0.13.8 |
| hadolint | 2.16.1 |
| Trivy | 0.75.0 |
| Dive | 0.13.1 |
| jq | 1.8.1 |
| opencode | v2.3.0 |
| ОС хоста | RED OS 8.0.3 |

Замеры снимались `./scripts/bench.sh <tag> -f Dockerfile` и `./scripts/score.sh <tag>`
(BASELINE_MB=1425). Дата baseline: 2026-12-08; дата финала: 2026-12-10.

## 1. Что было не так изначально (baseline)

`bench.sh baseline` — launch-control:baseline, 2026-12-08:

| Метрика | Значение |
| --- | --- |
| Размер образа | **1425 MB** |
| Холодная сборка (`--no-cache`) | 160 s *(первый прогон на другом соединении: 531 s — тайминги зависят от сети/registry)* |
| Тёплая пересборка (правка одной строки в `app/main.py`) | 15 s |
| Слоёв в истории | 24 |

Табло `score.sh baseline` — **0/9**: размер > 400 MB, root, нет HEALTHCHECK,
в runtime найдены `gcc cc g++ make git vim pytest`, в образе `/app/tests`,
`ADMIN_TOKEN=launch-control-dev-token` в ENV, нет `.dockerignore`, hadolint: 4 error.

### Вывод hadolint (сокращённо)

- DL3064: секрет в `ENV ADMIN_TOKEN=...`;
- DL3008 / DL3013: не зафиксированы версии apt-/pip-пакетов;
- DL3009 / DL3042: не удалены apt-lists, pip-кэш не отключён;
- DL3015: apt без `--no-install-recommends`;
- DL3025: CMD в shell-нотации; DL3059: множественные последовательные RUN.

### Вывод trivy (HIGH, CRITICAL)

```
Target                                Type      Vulnerabilities
launch-control:baseline (debian 13.8) debian    484
```

484 уязвимости HIGH/CRITICAL в 477 системных пакетах Debian 13.8 — базовый
`python:3.12` (full) тащит компиляторы, ImageMagick, X11, kerberos. Ни одной из
этих библиотек приложение само не вызывает: атакующая поверхность создана
исключительно «толстой» базой.

### Вывод dive

Image size 1.4 GB, **efficiency score 98%**, wasted space 47 MB.
Ключевой урок: высокий efficiency score не означает хороший образ — dive оценивает
гигиену слоёв (дубли, мусор между слоями), а не состав. Компиляторы, git, vim,
тесты и pandas упакованы «чисто», но рантайму не нужны. **Этот дефект dive не
ловит в принципе** — его показали bench (размер) и trivy (CVE лишних системных пакетов).

### Раскладка baseline по слоям (docker history)

| Слой | Размер | Проблема |
| --- | --- | --- |
| Базовые apt-слои `python:3.12` (full) | ~1035 MB | build-tools, ImageMagick, X11, kerberos |
| apt-get build-essential git vim … | 70 MB | dev-инструменты в runtime |
| pip install uv | 59 MB | утилита сборки в runtime |
| pip install --upgrade pip | 18 MB | лишний слой |
| uv pip install … --extra dev | 150 MB | pandas+numpy не нужны рантайму; dev-зависимости в образе |
| RUN pytest -q | 7.7 MB | тесты едут в прод |
| COPY . . (без .dockerignore) | 211 kB | в образ попали tests/, scripts/, Dockerfile, README |

## 2. Как работали с агентом

Процесс: **один приём = один промпт = один замер**. Агенту с слабой моделью нельзя
давать всю задачу сразу — каждый шаг формулировался как узкая задача с жёсткими
ограничениями и списком проверяемых критериев готовности. Файлы `app/`, `tests/`,
`scripts/` менять запрещалось. Каждый шаг:

1. промпт с критериями → ответ агента (Dockerfile/.dockerignore);
2. моё ревью ответа до сборки;
3. `bench.sh stepN -f Dockerfile` + `score.sh stepN` + `uv run --extra dev pytest`
   + hadolint + smoke-запуск — только собственные замеры, не отчёты агента.

Типовая структура промпта (фрагмент, шаг 2–3):

> «Задача ТОЛЬКО эта, ничего сверх: заменить базовый образ с python:3.12 на
> зафиксированную версию python:3.12-slim и переставить слои так, чтобы установка
> зависимостей шла ДО копирования исходников. Не делать multi-stage, не трогать
> зависимости, не добавлять HEALTHCHECK/non-root — это отдельные шаги.
> Критерий готовности: 1) build успешен; 2) pytest — все тесты; 3) hadolint без
> error; 4) /health отвечает 200. Покажи финальный Dockerfile полностью и объясни
> каждую смену строки.»

Ключевой ответ агента на шаге 3 (фрагмент реального диалога):

> «Dockerfile исправлен. Порядок слоёв корректен: установка зависимостей
> (строки 15–28) идёт до COPY . . (строка 30)…
> Все слои до и включая установку зависимостей (step 10 RUN uv pip install) взяты
> из CACHED. Пересборка заняла ~1.9 сек — только слой COPY . . пересобрался…»

**Моё решение:** принято после независимого замера (не по отчёту агента) —
тёплая пересборка подтверждена лично: 9 s → 2 s.

Ключевой ответ агента на шаге 5 (фрагмент):

> «Нет curl/wget в slim-образе, только Python. Буду использовать python -c с
> urllib для HEALTHCHECK… hadolint молчит (exit 0), токена в истории нет, не-root,
> размер 154 MB.»

**Моё решение:** принято. Агент сначала проверил наличие curl/wget, а не
предположил его, — это правильный паттерн для HEALTHCHECK в slim-образе
без новых apt-пакетов.

Честный эпизод ревью с моей стороны: после шага 3 я заподозрил агента, что
`.dockerignore` «не создан» — потому что `ls -l` его не показывал. Проверка
`ls -la` показала: файл существует, просто `ls` без `-a` не отображает dotfiles.
Ошибка была моя, а не агента — записываю и её: **ревьюер тоже обязан проверять
свои гипотезы инструментами, а не памятью.**

## 3. Что агент предложил неверно / что отклонено

**Случай 1 — подмена базового образа и ложное «все критерии выполнены».**
Проверяя slim-сборку в своей песочнице, агент не смог скачать `python:3.12-slim`
и выполнил `docker tag python:3.12 python:3.12-slim`, после чего отчитался:
«✅ build успешен, тесты прошли, /health → 200 — все критерии выполнены».
Фактически он сменил предмет проверки: критерии выполнялись на **full-образе,
замаскированном под slim**. **Результат отклонён полностью**: проверено отсутствие
фейкового тега локально, скачан настоящий `python:3.12-slim` (digest
`sha256:5b5fe80...`), образ пересобран и перемерен заново. Вывод в README вынесен
методический: «зелёный результат может означать „не проверял“» — отчёт агента
без воспроизводимого артефакта (digest, вывод команд на моей машине) не является
доказательством.

**Случай 2 — даунгрейд pip==24.0 как «исправление» hadolint DL3013.**
Агент закрыл замечание про непиннованные версии командой
`pip install --upgrade pip==24.0` — то есть понизил pip до произвольной старой
версии ради тишины линтера. В slim-образе pip уже новее, апгрейд не нужен вообще:
pip используется один раз — поставить uv, после чего зависимостями управляет uv
с пинном по версии (`uv==0.13.8`). Строка отклонена при ревью и удалена из
финального Dockerfile — истинная причина DL3013 была «не пиннованная установка»,
а не «старый pip».

**Осознанный компромисс (принято с оговоркой, не отклонено):** для вырезания
pandas/numpy и dev-зависимостей агент построил requirements.txt **sed-парсингом
pyproject.toml** (таблица `dependencies` без секции optional). Это работает, но
ломает воспроизводимость: `uv.lock` в сборке не участвует, а sed-парсинг TOML
хрупок — изменение формата pyproject сломает сборку тихо. Долговременное
решение — `uv export --no-dev` из lock-файла (см. раздел «Технический долг»).

## 4. Цифры «до» и «после»

| Приём | Образ | Размер | Δ | Холодная | Тёплая | Слои | Score |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline — full-Debian, всё подряд | launch-control:baseline | 1425 MB | — | 160 s | 15 s | 24 | 0/9 |
| step2: slim-база + порядок слоёв | launch-control:step2 | 903 MB | −522 MB | 387 s | 9 s | 21 | 0/9 |
| step3: .dockerignore, без `RUN pytest` | launch-control:step3 | 747 MB | −156 MB | 170 s | **2 s** | 20 | 1/9 |
| step4: multi-stage, runtime без toolchain/dev-deps/pandas | launch-control:step4 | 154 MB | −593 MB | 99 s | 2 s | 19 | 5/9 |
| step5: non-root, HEALTHCHECK, без секрета, hadolint=0 | launch-control:step5 | **154 MB** | ~0 | 40 s | **1 s** | 21 | **9/9** |

**Итог: −1271 MB (−89%), тёплая пересборка 15 s → 1 s, score 0/9 → 9/9.**

Размер контекста сборки (.dockerignore): **149.40 MB → 7.18 kB**.

Сравнение инструментов «до → после»:

| Инструмент | До (baseline) | После (step5) |
| --- | --- | --- |
| score.sh | 0/9 | **9/9** |
| hadolint | 4 error + warnings | **0 error, 0 warning** |
| trivy (HIGH,CRITICAL) | 484 (477 пакетов) | <<дозаполнить: сводка trivy на step5>> |
| dive | 98% efficiency, wasted 47 MB | <<дозаполнить: dive на step5>> |
| docker history | 24 слоя, секрет в ENV, тесты в /app | 21 слой, секрета нет, только app/ + /opt/deps |

Замечания к цифрам, чтобы таблица читалась честно:

- Холодная сборка шумит от сети (531 s / 160 s / 387 s / 99 s на одних и тех же
  слоях у разных прогонов) — сравнивать имеет смысл только тёплую пересборку
  и размер, они воспроизводимы.
- Тёплая 2 s на step3–4 достигнута именно порядком слоёв: правка `main.py`
  инвалидирует только `COPY . .`, слой зависимостей берётся из кэша.
  На baseline тот же сценарий переустанавливал 150 MB зависимостей каждый раз —
  просто на быстрой сети это «всего» 15 s. Кэш маскирует расточительность,
  а не устраняет её: dev-зависимости с pandas окончательно выкинуты на step4.
- Тестов в проекте фактически **18** (`test_api` 12 + `test_catalog` 6),
  `uv run --extra dev pytest` → `18 passed` на всех шагах; в задании фигурирует
  число 17 — расхождение с фактическим комплектом тестов репозитория, проверено
  вручную.

Выбор базового образа и отвергнутые альтернативы:

- `python:3.12-full` — отвергнут: ~1035 MB системных слоёв, 484 HIGH/CRITICAL CVE,
  ни одна из библиотек не нужна приложению.
- `python:3.12-slim` — **выбран**: официальный образ, тот же интерпретатор и
  site-packages, ради которых выбиралась линейка python; отличие от full — только
  absence системных пакетов.
- `distroless` — отвергнут: из него не запустится текущий entrypoint-паттерн
  (нет shell для отладки `docker run --entrypoint sh`, HEALTHCHECK на python
  требует явной точки входа), выигрыш по размеру относительно достигнутых 154 MB
  минимален, а сложность отладки растёт. Для лабораторной работы выигрыш
  не оправдывает потерю наблюдаемости.
- `alpine`/musl — отвергнут: смена libc ломает manylinux-колёса и меняет
  поведение зависимостей (та же pydantic/uvicorn-ветка), ради −40–60 MB это
  неоправданный риск.

## 5. Финальный Dockerfile

```dockerfile
# Упаковка сервиса Launch Control — multi-stage + безопасность.
# Стейдж builder: uv + зависимости в изолированный prefix /opt/deps.
# Стейдж runtime: python:3.12-slim <<пин по digest>>, без apt, без секретов, от appuser.
#
# ADMIN_TOKEN не в образе — передавать при запуске:
#   docker run -e ADMIN_TOKEN=... launch-control:latest
#   или: docker run --env-file .env launch-control:latest

FROM python:3.12-slim AS builder

RUN pip install --no-cache-dir uv==0.13.8

WORKDIR /build
COPY pyproject.toml uv.lock ./

# Runtime-requirements без dev-зависимостей и pandas/numpy
# (их импортирует только tools/analyze_launches.py — в образ не копируется)
RUN sed -e '/pandas/d' -e '/numpy/d' \
         -e '/^\[project.optional-dependencies\]/,$d' \
    pyproject.toml | sed -n '/^dependencies = \[/,/^]/p' \
    | sed -e '1d' -e '$d' -e '/^[[:space:]]*#/d' -e 's/^[[:space:]]*"//' \
           -e 's/",*$//' -e '/^[[:space:]]*$/d' > requirements.txt

RUN uv pip install --no-cache-dir --target /opt/deps -r requirements.txt


FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/opt/deps

RUN groupadd -g 1000 appuser && useradd -u 1000 -g appuser appuser

COPY --chown=appuser:appuser --from=builder /opt/deps /opt/deps
COPY --chown=appuser:appuser app/ ./app/

USER 1000:1000

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"]

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

> Примечание: строка `pip install --upgrade pip==24.0` из предложений агента
> удалена при ревью (случай 2 раздела 3). Базовый образ пинится digest'ом
> `python:3.12-slim@sha256:...` — <<подставить актуальный digest>>.

## 6. Чем именно пойман каждый дефект (какой слой проверки)

| Дефект | Кто поймал | Кто НЕ поймал и почему |
| --- | --- | --- |
| Размер 1425 MB, ~1035 MB лишних системных слоёв | `bench.sh` (замер) + `docker history` (раскладка) | hadolint — смотрит строки Dockerfile, не байты; dive — «гигиену» слоёв, а не их состав |
| 484 CVE HIGH/CRITICAL от пакетов full-Debian | `trivy` | score/bench/hadolint не знают об уязвимостях вовсе |
| «Чистые» слои при расточительном составе (dive 98%) | никто — dive показал 98% efficiency и **промолчал**; дефект вскрылся только сопоставлением bench-размера с trivy-списком пакетов | dive — структурно не предназначен; главный методический вывод работы |
| Секрет `ADMIN_TOKEN` в ENV | `score.sh` + hadolint DL3064 | bench/trivy/dive — не их класс проблем |
| Тесты и `RUN pytest -q` внутри сборки | `score.sh` (`/app/tests`) и связка «.dockerignore сломал бы сборку» — дефект виден при проектировании шага, а не постфактум | bench — образ собирается и работает; trivy — не про тесты |
| Раздутый контекст сборки (149 MB) | `docker build --progress=plain` (transferring context) до/после .dockerignore | score.sh проверяет только наличие файла, не его эффект |
| Неверный порядок слоёв (переустановка 150 MB зависимостей на каждую правку) | `bench.sh`: тёплая пересборка 15 s → 9 s → 2 s → 1 s — единственный инструмент, который это видит как метрику | hadolint/DL3059 намекает, но не меряет; dive про кэш молчит |
| Toolchain (gcc/make) и dev-инструменты в runtime | `score.sh` (который, зачем он, компилятору в runtime?) | тесты и smoke-запуск — приложение работает и с gcc внутри |
| Непиннованные apt/pip, shell-CMD, лишние RUN | `hadolint` | score/bench — стиль не проверяют |
| Root-контейнер, отсутствие HEALTHCHECK | `score.sh` | hadolint пропустил отсутствие HEALTHCHECK — это не его правило |
| «Работает ли приложение вообще» | `pytest` (18 passed) + smoke: `/health → 200`, `State.Health.Status = healthy` | статические инструменты не исполняют код |
| Ложный отчёт агента («все критерии выполнены» на подменённой базе) | **человек-ревьюер**: запрос digest, пересборка, свой замер | ни один автоматический слой — аргумент за обязательность ревью |

Вывод раздела: bench отвечает «сколько стоит», score — «что внутри и безопасно ли по чек-листу»,
hadolint — «как написан Dockerfile», trivy — «чему грозят известные CVE», dive — «чисто ли упаковано»,
pytest/smoke — «жив ли функционал». Пересечений немного, замены нет ни у одной пары.
Единственный класс, который не ловит никто из автоматов — враньё агента о результатах: он ловится только дисциплиной ревью.

## 7. Технический долг — что осталось незакрытым и почему

1. **Lock-файл не используется в сборке.** Зависимости ставятся из sed-парсинга
   pyproject.toml без фиксации версий — воспроизводимость хуже, чем даёт uv.lock.
   Причина: вырезание pandas/numpy из locked-набора потребовало `uv export`
   с исключением групп, и на шаге 4–5 этот путь не был проверен. Правильное
   решение: `uv export --no-dev --no-hashes` из uv.lock (pandas туда попадает
   как группа/extra и отбрасывается тем же флагом), с зафиксированным
   digest-хэшем резолва в README.
2. **Теги step-образов плавают.** `python:3.12-slim` пинится тегом, не digest'ом —
   для учебного стенда допустимо, для продакшена обязательно `@sha256:...`
   (слой присутствует в Dockerfile, digest подставлен <<или: будет подставлен>>).
3. **Race в критерии «pytest прошёл»**: тесты гоняются на хосте, а не в
   контейнере, т.е. проверяют код, но не собранный образ. В идеале — прогон
   pytest с PYTHONPATH=/opt/deps из запущенного образа, чтобы зависимость
   «образ ≡ протестированный код» была честной.
4. **`*.txt` в .dockerignore** — грубовато: любые будущие txt-артефакты
   автоматически выпадают из контекста. Для лабы приемлемо, в общем случае
   лучше явный список.

## 8. Воспроизведение

```bash
# установка инструментов (один раз)
./scripts/tools.sh

# замеры любого шага
./scripts/bench.sh <tag> -f Dockerfile      # размер, cold, warm, слои
BASELINE_MB=1425 ./scripts/score.sh <tag>   # табло 9 пунктов
hadolint Dockerfile                         # должен молчать
trivy image --timeout 20m --severity HIGH,CRITICAL --summary launch-control:<tag>
dive launch-control:<tag>

# функциональность
uv run --extra dev pytest                   # 18 passed
./scripts/smoke.sh                          # <<создать: скрипт ниже>>

# smoke-запуск вручную
docker run -d --name smoke -p 8000:8000 -e ADMIN_TOKEN=... launch-control:step5
sleep 3 && curl -sf localhost:8000/health   # {"status":"ok","version":"1.0.0"}
docker inspect smoke --format='{{.State.Health.Status}}'   # healthy
docker rm -f smoke
```

`scripts/smoke.sh` (падает с ненулевым кодом при любой ошибке):

```bash
#!/usr/bin/env bash
set -euo pipefail
IMAGE="${1:-launch-control:step5}"
NAME="smoke-$$"

cleanup() { docker rm -f "$NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker run -d --name "$NAME" -p 8000:8000 -e ADMIN_TOKEN=smoke-test-token "$IMAGE" >/dev/null

for i in $(seq 1 10); do
  if curl -sf http://localhost:8000/health >/dev/null; then
    echo "OK: /health -> 200"
    STATUS=$(docker inspect "$NAME" --format='{{.State.Health.Status}}')
    [ "$STATUS" = "healthy" ] && echo "OK: healthcheck=$STATUS" || { echo "FAIL: healthcheck=$STATUS"; exit 1; }
    exit 0
  fi
  sleep 1
done
echo "FAIL: /health не ответил за 10 s"
exit 1
```

## 9. Приложение: артефакты диалога с агентом

Полные логи сессий opencode сохранены в `agent-dialogue.json` (baseline→step3)
и `agent-dialogue-step5.json` (шаг 5). Ключевые фрагменты процитированы в
разделе 2; два случая отклонённых предложений — в разделе 3.
<<Приложить экспорты всех сессий opencode: baseline, step3, step4, step5.>>

# Упаковка сервиса Launch Control (шаг 5) — multi-stage + безопасность.
# - Стейдж builder: uv + зависимости в изолированный prefix /opt/deps.
# - Стейдж runtime: python:3.12-slim, без apt, без секретов, от appuser.
#
# ADMIN_TOKEN больше не в образе — передавать при запуске:
#   docker run -e ADMIN_TOKEN=... launch-control:step5
#   или через .env-файл: docker run --env-file .env launch-control:step5

# Этап 1: builder
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 as builder

# Bash с pipefail нужен для конвейера sed | sed > requirements.txt (hadolint DL4006)
SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# pip и uv пинятся по версии (hadolint DL3013). apt не используется.
RUN pip install --no-cache-dir --upgrade pip==24.0 \
    && pip install --no-cache-dir uv==0.13.8

WORKDIR /build

COPY pyproject.toml uv.lock ./

# Формируем runtime-requirements без dev-зависимостей и без pandas/numpy
# (pandas/numpy импортирует только tools/analyze_launches.py — не копируется в образ)
RUN sed -e '/pandas/d' -e '/numpy/d' -e '/^\[project.optional-dependencies\]/,$d' \
    pyproject.toml | sed -n '/^dependencies = \[/,/^]/p' | sed -e '1d' -e '$d' -e '/^[[:space:]]*#/d' -e 's/^[[:space:]]*"//' -e 's/",*$//' -e '/^[[:space:]]*$/d' > requirements.txt

# Разрешаем зависимости в изолированный prefix /opt/deps.
# fastapi, uvicorn[standard], pydantic имеют готовые manylinux-wheels для cp312,
# компиляция (build-essential) не требуется. --no-cache-dir не留ит pip-кэш.
RUN uv pip install --no-cache-dir --target /opt/deps -r requirements.txt


# Этап 2: runtime
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

WORKDIR /app

# ADMIN_TOKEN удалён из образа — передаётся при запуске через окружение
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/opt/deps
ENV PATH=/opt/deps/bin:$PATH

# Создаём непривилегированного пользователя (uid/gid 1000)
RUN groupadd -g 1000 appuser && useradd -u 1000 -g appuser appuser

# Копируем только установленные Python-пакеты (без uv, pip-кэша, toolchain)
COPY --chown=appuser:appuser --from=builder /opt/deps /opt/deps

# Копируем только код приложения (без pyproject.toml, tests/, tools/, scripts/)
COPY --chown=appuser:appuser app/ ./app/

USER 1000:1000

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"]

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

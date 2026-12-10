
## baseline

| Метрика | Значение |
| --- | --- |
| Размер образа | 1425 MB |
| Холодная сборка | 160 s |
| **Тёплая пересборка** | **15 s** |
| Слоёв в истории | 24 |

Самые тяжёлые шаги:

```
7.73MB     RUN /bin/sh -c pytest -q # buildkit
150MB      RUN /bin/sh -c uv pip install --system -r pyproject.toml --extra dev #
211kB      COPY . . # buildkit
58.8MB     RUN /bin/sh -c pip install uv # buildkit
17.8MB     RUN /bin/sh -c pip install --upgrade pip # buildkit
```

## step2

| Метрика | Значение |
| --- | --- |
| Размер образа | 903 MB |
| Холодная сборка | 387 s |
| **Тёплая пересборка** | **9 s** |
| Слоёв в истории | 21 |

Самые тяжёлые шаги:

```
7.21MB     RUN /bin/sh -c pytest -q # buildkit
149MB      COPY . . # buildkit
150MB      RUN /bin/sh -c uv pip install --system -r pyproject.toml --extra dev #
191kB      COPY pyproject.toml uv.lock ./ # buildkit
59.8MB     RUN /bin/sh -c pip install --no-cache-dir --upgrade pip==24.0     && p
```

## step3

| Метрика | Значение |
| --- | --- |
| Размер образа | 747 MB |
| Холодная сборка | 170 s |
| **Тёплая пересборка** | **2 s** |
| Слоёв в истории | 20 |

Самые тяжёлые шаги:

```
200kB      COPY . . # buildkit
150MB      RUN /bin/sh -c uv pip install --system -r pyproject.toml --extra dev #
191kB      COPY pyproject.toml uv.lock ./ # buildkit
59.8MB     RUN /bin/sh -c pip install --no-cache-dir --upgrade pip==24.0     && p
419MB      RUN /bin/sh -c apt-get update && apt-get install -y --no-install-recom
```

## step4

| Метрика | Значение |
| --- | --- |
| Размер образа | 154 MB |
| Холодная сборка | 99 s |
| **Тёплая пересборка** | **2 s** |
| Слоёв в истории | 19 |

Самые тяжёлые шаги:

```
7.07kB     COPY app/ ./app/ # buildkit
34.6MB     COPY /opt/deps /opt/deps # buildkit
36B        RUN /bin/sh -c set -eux;  for src in idle3 pip3 pydoc3 python3 python3
36.8MB     RUN /bin/sh -c set -eux;   savedAptMark="$(apt-mark showmanual)";  apt
3.81MB     RUN /bin/sh -c set -eux;  apt-get update;  apt-get install -y --no-ins
```

## step5

| Метрика | Значение |
| --- | --- |
| Размер образа | 154 MB |
| Холодная сборка | 40 s |
| **Тёплая пересборка** | **1 s** |
| Слоёв в истории | 21 |

Самые тяжёлые шаги:

```
7.07kB     COPY --chown=appuser:appuser app/ ./app/ # buildkit
34.6MB     COPY --chown=appuser:appuser /opt/deps /opt/deps # buildkit
4.36kB     RUN /bin/sh -c groupadd -g 1000 appuser && useradd -u 1000 -g appuser 
36B        RUN /bin/sh -c set -eux;  for src in idle3 pip3 pydoc3 python3 python3
36.8MB     RUN /bin/sh -c set -eux;   savedAptMark="$(apt-mark showmanual)";  apt
```

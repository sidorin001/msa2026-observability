# msa2026-observability

Учебный стенд на базе [msa2026-docker](https://github.com/sidorin001/msa2026-docker), коммит `0e1fc73`. Бизнес-часть включает Service1 на **C++17 / Qt / CMake**, две реплики Service2 на **Python / FastAPI**, две PostgreSQL, pgAdmin и Caddy. Обе реплики Service2 работают с **одной db2**. Внешний адрес стенда — `http://localhost:$DEMO_PORT`.

```mermaid
flowchart LR
    C[Клиент] --> G[Caddy gateway]
    G -->|groups| S1[service1-v1: C++ / Qt]
    S1 --> D1[(db1)]
    S1 -->|items?group_id| G
    G -->|Round Robin: здоровые реплики| A[service2-v1-a: Python]
    G -->|Round Robin: здоровые реплики| B[service2-v1-b: Python]
    A --> D2[(Общая db2)]
    B --> D2
    G --> P[pgAdmin]
    P --> D1
    P --> D2
```

Требования: [TASK.md](TASK.md). Сервисы реализуют чтение API v1. Service1 владеет groups, логический Service2 — items. Исходники независимы: `service1/src/` и `service2/app/main.py`; общего C++-кода нет. В Service1 `main.cpp` содержит запуск и обработку завершения, а `Application`, `Client`, `Config`, `Database`, `Reply` вынесены в собственные `.h`/`.cpp`; проверки идентификаторов — в `Validation.h/.cpp`.

## Запуск

Нужны Docker Engine/Desktop с Linux-контейнерами и Compose v2 с поддержкой `--wait` (рекомендуется 2.20+). Сборке нужен интернет. C++/Qt/CMake/Python для приложений устанавливаются внутри образов. Для отдельного `smoke.py` достаточно Python 3.6+, для полного набора тестов используйте Python 3.10+; CI проверяет Python 3.12. На Linux запускайте тесты командой `python3`.

```sh
export DEMO_PORT=8080
export GATEWAY_PORT="$DEMO_PORT"
git clone https://github.com/sidorin001/msa2026-observability.git
cd msa2026-observability
cp .env.example .env
```

В PowerShell задайте `$DEMO_PORT = 8080` и `$env:GATEWAY_PORT = "$DEMO_PORT"`. Для копирования используйте `Copy-Item .env.example .env`. Замените пять паролей `CHANGE_ME_…` разными значениями. Если используются специальные символы, учитывайте правила Compose dotenv. `.env` не коммитится.

```sh
docker compose config --quiet
docker compose up --build -d --wait --wait-timeout 180
docker compose ps
python3 tests/smoke.py --base-url "http://localhost:$DEMO_PORT"
```

Если на хосте установлен Python 3, запустите smoke-тест командой:

```sh
python3 tests/smoke.py --base-url "http://localhost:$DEMO_PORT"
```

В Windows используйте `py -3 tests/smoke.py --base-url "http://localhost:$DEMO_PORT"`.

Для smoke-теста без установки Python на Linux-хост доступен контейнерный вариант (стенд должен быть запущен):

```sh
docker run --rm --network host -v "$PWD:/workspace:ro" -w /workspace python:3.12.8-slim-bookworm python3 tests/smoke.py --base-url "http://localhost:$DEMO_PORT"
```

`--network host` здесь рассчитан на Docker Engine в Linux. Версия Python внутри Service2 уже задана его образом и не зависит от Python на хосте.

Образ `msa2026-observability-service2:local` собирается один раз через `service2-v1-a`, затем используется обеими репликами. Запускайте весь Compose-проект; отдельный запуск B на чистом компьютере требует сначала сборки A. Именованные контейнеры через `container_name` не задаются; другой проект можно запустить с `docker compose -p <name>` и другим внешним портом. pgAdmin может готовиться дольше API — дождитесь формы входа.

## Наблюдаемость

| Интерфейс | Адрес по умолчанию | Что смотреть |
| --- | --- | --- |
| Grafana | `http://localhost:$DEMO_PORT/grafana/` | Папка **MSA**, дашборды **HTTP и доступность** и **Логи приложений** |
| Prometheus | `http://localhost:$DEMO_PORT/prometheus/targets` | Три цели, включая обе реплики Items |
| Jaeger | `http://localhost:$DEMO_PORT/jaeger/` | Трассы сервисов `service1` и `service2` |

Для Grafana используйте логин `admin` и пароль `GRAFANA_ADMIN_PASSWORD` из `.env`. Все три интерфейса доступны через Caddy. В адресной строке браузера подставьте значение `$DEMO_PORT`. Экспортированная переменная `GATEWAY_PORT` передаёт значение `$DEMO_PORT` в Compose. Если открываете Grafana по другому имени хоста или через HTTPS, задайте `GRAFANA_ROOT_URL` полным внешним URL с окончанием `/grafana/`.

Prometheus считывает `/metrics` внутри сети Compose. Метрики API включают число ответов по HTTP-статусам и гистограмму длительности. Метрика `up` показывает, смог ли Prometheus опросить цель. Готовность API проверяется отдельно через `/ready`.

Alloy выбирает контейнеры этого проекта Compose и отправляет их stdout/stderr в Loki. Поле `trace_id` остаётся в сообщении лога. В Grafana Explore выберите Loki, раскройте строку приложения и перейдите по **TraceID** к данным Jaeger. Qt-сервис отправляет спаны в формате OpenTelemetry OTLP/HTTP JSON, Python-сервис использует OpenTelemetry SDK. Заголовок W3C `traceparent` проходит через Caddy. Jaeger хранит трассы в памяти.

Для Alloy нужен доступ к Docker API. При нестандартном пути задайте `DOCKER_SOCKET_PATH`. Даже монтирование сокета с `:ro` даёт доступ к API Docker, поэтому запускайте стенд в доверенной учебной среде. Caddy по умолчанию слушает только `127.0.0.1`. При смене `GATEWAY_BIND` Prometheus и Jaeger доступны по адресу шлюза без входа.

### Готовые наборы

Compose подключает правила, дашборды и настройки поиска при запуске. Чтобы обновить уже работающий стенд после получения изменений, выполните:

```sh
docker compose up -d --wait
docker compose restart prometheus grafana jaeger
```

Jaeger хранит трассы в памяти, поэтому после его перезапуска отправьте несколько новых запросов.

| Где открыть | Что уже настроено |
| --- | --- |
| Grafana → **MSA** → **HTTP и доступность** | RPS, доля 5xx и p95 по сервисам, доступность каждой цели, трафик по репликам и кодам HTTP, состояния правил. В верхнем меню есть ссылки на логи, трассы и правила. |
| Grafana → **MSA** → **Логи приложений** | События сервисов, ошибки 5xx и отдельная панель ответов 5xx на Caddy. Поле **TraceID** в событиях приложений открывает трассу. |
| Prometheus → **Rules**, **Alerts** | Группы `msa-http` и `msa-alerts`. Первые считают агрегаты за минуту, вторые показывают состояния `pending` и `firing`. |
| Jaeger → **MSA** в верхнем меню | Поиск за последний час по операциям Groups → Items и Items, фильтры задержки от 500 мс и ошибок, ссылки на дашборды Grafana. Если фильтры открылись без результатов, нажмите **Find Traces**. |

Правила Prometheus в [prometheus-rules.yml](observability/prometheus-rules.yml):

- `MSAScrapeTargetDown` — Prometheus не получает метрики от цели 20 секунд.
- `MSAHighErrorRate` — доля 5xx выше 20% в течение 15 секунд.
- `MSAHighLatency` — p95 выше 500 мс в течение 15 секунд.

Два последних правила оценивают минутное окно с расчётным приростом не менее трёх запросов. Состояния видны в интерфейсах Prometheus и Grafana. Внешняя доставка уведомлений не настроена.

Запросы для Prometheus или Grafana Explore с источником Prometheus:

| Что посмотреть | PromQL |
| --- | --- |
| Запросы в секунду по сервисам | `msa:http_requests:rate1m` |
| Доля ошибок за минуту | `msa:http_errors:ratio1m` |
| p95 в секундах | `msa:http_duration_seconds:p95_1m` |
| Доступность реплик Items | `up{job="service2"}` |

В Grafana Explore с источником Loki можно найти связанные события запросом `{service=~"service[12]-.+"} |= "TRACE_ID"`. Подставьте значение `trace_id` из строки лога или трассы.

## Демонстрация

В `.env.example` установлено `DEMO_ENABLED=1`. При `DEMO_ENABLED=0` сервисы игнорируют демонстрационные заголовки. На Windows используйте `curl.exe`.

```sh
# Базовый запрос Groups → Items
curl -i "http://localhost:$DEMO_PORT/api/v1/groups/2/items"

# Задержка в Items, результат 200
curl -i -H "X-Demo-Delay-Ms: 1200" "http://localhost:$DEMO_PORT/api/v1/groups/2/items"

# Отказ Items, результат 503 при прямом запросе и 502 при агрегации
curl -i -H "X-Demo-Fail: 1" "http://localhost:$DEMO_PORT/api/v1/items"
curl -i -H "X-Demo-Fail: 1" "http://localhost:$DEMO_PORT/api/v1/groups/2/items"

# Отказ одной реплики, затем обеих
docker compose stop service2-v1-b
curl -i "http://localhost:$DEMO_PORT/api/v1/groups/2/items"
docker compose stop service2-v1-a
curl -i "http://localhost:$DEMO_PORT/api/v1/groups/2/items"
docker compose start service2-v1-a service2-v1-b
```

Дайте Caddy 5–15 секунд на переоценку состояния реплик. После остановки одной реплики запрос снова обслуживается оставшейся, после остановки обеих ожидается 502. Для временных рядов запустите 10–20 запросов с интервалом 1–2 секунды и дождитесь нескольких сборов метрик.

1. Выполните базовый запрос и проследите путь Groups → Caddy → Items → PostgreSQL.
2. Откройте логи в Grafana. Найдите события обоих сервисов по общему `trace_id` и определите, какая реплика ответила.
3. Откройте цели Prometheus и графики RPS, доли 5xx и p95. Подайте обычный трафик, затем повторите запросы с задержкой и сравните графики.
4. Найдите медленную трассу в Jaeger. Сравните длительность серверного спана Groups, исходящего вызова и серверного спана Items.
5. Вызовите ошибку Items. Найдите 502 и 503 в метриках и логах, затем перейдите из лога к трассе.
6. Остановите одну реплику, затем обе. На каждом шаге сравните `up`, поведение балансировщика и ответ API. Запустите реплики снова и проверьте восстановление запросов.
7. Сопоставьте метрики, логи и трассы, чтобы определить причину сбоя и отличить замедление от недоступности.

Автоматическая проверка после запуска с `DEMO_ENABLED=1`:

```sh
python3 tests/observability.py
```

Если меняли пароль Grafana, передайте `GRAFANA_ADMIN_PASSWORD` процессу Python. Проверка ждёт поступления метрик и логов, проверяет связь спанов двух сервисов и наличие обоих дашбордов.

## API

| Метод и путь | Обработчик |
|---|---|
| `GET /api/v1/groups` | Service1: список групп |
| `GET /api/v1/groups/{id}` | Service1: одна группа |
| `GET /api/v1/groups/{id}/items` | Service1 → Caddy → здоровая реплика Service2 |
| `GET /api/v1/items` | Caddy → Service2: все элементы |
| `GET /api/v1/items/{id}` | Caddy → Service2: один элемент |
| `GET /api/v1/items?group_id={id}` | Caddy → Service2: фильтр по группе |

```sh
curl "http://localhost:$DEMO_PORT/api/v1/groups"
curl "http://localhost:$DEMO_PORT/api/v1/groups/2"
curl -i "http://localhost:$DEMO_PORT/api/v1/groups/2/items"
curl -i "http://localhost:$DEMO_PORT/api/v1/items"
curl "http://localhost:$DEMO_PORT/api/v1/items/3"
curl "http://localhost:$DEMO_PORT/api/v1/items?group_id=2"
```

В PowerShell используйте `curl.exe`. Заголовок `X-Service2-Instance` показывает обработавшую запрос реплику; Service1 сохраняет его при агрегировании. JSON от этого не меняется: группа `{"id":1,"name":"Group 1"}`, элемент `{"id":1,"group_id":1,"name":"Item 1"}`, списки — массивы, сортировка по ID.

Seed: 4 группы, 10 элементов; у групп 1–4 соответственно **2 / 3 / 5 / 0** элементов. Service1 проверяет существование группы до вызова Service2. Нет группы — `404`; группа без элементов — `200 []`; прямой фильтр Items по неизвестному положительному group_id — `200 []`.

Положительные 32-битные ID валидируются до SQL. Ошибки: `400` (включая стандартные случаи валидации FastAPI, вместо его 422), `404`, `405` с `Allow: GET, HEAD`; HEAD поддерживается, OPTIONS известного ресурса возвращает 405. Неизвестные query-параметры игнорируются; повторный `group_id` отклоняется. Старые `/context/`, неверсионированные пути, v2 и `groups-extra` не обслуживаются. Ошибки приложения: `{"error":{"code":"not_found","message":"Group not found"}}`.

Собственная БД недоступна — `503`; ошибка зависимости при агрегировании — `502`, собственный timeout Service1 — `504`. Caddy при отсутствии здоровых upstream возвращает собственный `502/503`, неизвестные внешние маршруты — текстовый `404`. Сбой зависимости не заменяется пустым массивом.

## Round Robin и здоровье реплик

Caddy содержит два явных upstream: `service2-v1-a:8080`, `service2-v1-b:8080`, политику `round_robin` и независимые активные HTTP-проверки. Балансировка происходит на каждый HTTP-запрос, в том числе при keep-alive; DNS не используется как замена балансировщику. Внешний и внутренний Items-трафик использует один обработчик Caddy и общий счётчик Round Robin, поэтому во время проверки строгого чередования не должно быть других API-запросов.

| Настройка | Значение |
|---|---|
| readiness каждой реплики | `GET /ready`, строго HTTP 200 |
| `health_interval` | 5 секунд |
| `health_timeout` | 2 секунды |
| `health_fails` | 1 неуспешная проверка исключает реплику |
| `health_passes` | 2 последовательные успешные проверки возвращают реплику |
| timeout Caddy → Service2 | connect 2s, response headers 5s |
| timeout Service1 → балансировщик | connect 2s, общий deadline 10s |
| timeout Caddy → Service1 | response headers 20s |

`/ready` выполняет запрос к db2, `/health` проверяет процесс. Оба пути доступны только внутри окружения. При одной здоровой реплике весь Items-трафик идёт ей; после успешных проверок восстановленная реплика автоматически включается без reload Caddy. Docker healthcheck полезен для запуска и диагностики, но исключение из балансировки обеспечивает именно Caddy.

Passive `fail_duration` и повторы запросов не включены: истечение таймера не возвращает неисправный экземпляр без успешной активной проверки. Между фактическим отказом и его обнаружением возможны ошибки отдельных запросов; уже начавшийся запрос не переносится автоматически. Проверки CI ожидают исключение/возврат с deadline 30 секунд. Если нездоровы обе реплики, Items API выдаёт ошибку, а Groups API продолжает работать. Общая db2 — единая зависимость двух реплик; её репликация в проект не входит.

Демонстрация (выждите обнаружение по healthcheck):

```sh
docker compose stop service2-v1-a
curl -i "http://localhost:$DEMO_PORT/api/v1/items"
curl -i "http://localhost:$DEMO_PORT/api/v1/groups/2/items"
docker compose start service2-v1-a
docker compose logs --tail 50 gateway
```

После двух успешных проверок A снова получает запросы. Аналогично можно проверить B. При `pause` процесс перестаёт отвечать, и Caddy исключает его по timeout; после проверки выполните `docker compose unpause service2-v1-a`.

## Технологии и Dockerfile

HTTP-ответы Service1 создаются как `QHttpServerResponse` (преобразование `Reply::toHttpResponse`) и отправляются штатными средствами Qt. `Client` хранит контекст ответа; ручной записи status line, отдельных wire-заголовков и тела нет. Для HEAD на Qt 6.4 используется QBuffer в позиции EOF: QHttpServerResponder сам формирует заголовки с размером GET-представления и не отправляет тело. Исходящие запросы к Service2 выполняются `QNetworkRequest`/`QNetworkAccessManager`, ответы читаются из `QNetworkReply`.

Service1: Qt 6.4.2 из Debian bookworm, C++17, CMake ≥3.22; Qt HTTP Server обрабатывает HTTP, Qt JSON — ответы, Qt Network — асинхронный вызов балансировщика, Qt SQL/QPSQL — параметризованные запросы. Qt Concurrent выполняет блокирующие SQL-запросы в пуле из 8 потоков; каждое соединение создаётся, используется и удаляется в одном worker-потоке. Главный event loop продолжает принимать запросы. GUI и display server не требуются. Ответы ограничены 1 MiB, тайм-аут сетевого вызова конечный. SIGTERM/SIGINT обрабатываются через `sigwait` и очередь Qt.

Service2: Python 3.12.8, FastAPI 0.115.6, Uvicorn 0.34.0, Psycopg 3.2.3. Все транзитивные зависимости закреплены в `service2/requirements.txt`. Синхронный обработчик выполняет DB-запросы в worker pool Starlette, не блокируя async event loop. Соединение с БД создаётся на запрос; потеря соединения не требует рестарта приложения. SQL передаётся драйверу с отдельными параметрами.

Оба Dockerfile — multi-stage. Service1 собирается в build-stage на Debian `bookworm-20250908-slim`; runtime содержит Qt shared libraries, QPSQL-плагин, бинарник и curl. Service2 собирает wheels/virtualenv на `python:3.12.8-slim-bookworm`, runtime содержит интерпретатор, virtualenv, Python-код и curl. Компиляторов и CMake в runtime нет. Обе программы работают под UID 10001, Compose использует `init: true`. Логи — stdout/stderr без паролей и тел запросов.

PostgreSQL `17.6-bookworm`, Caddy `2.10.2-alpine`, pgAdmin `9.8`. Это закреплённый учебный набор, а не обозначение самых новых версий. Системные пакеты получают доступные обновления Debian; побитная воспроизводимость apt не заявляется. Лицензии: [THIRD_PARTY.md](THIRD_PARTY.md), исходники проекта — [GPL-3.0-only](LICENSE), учитывая лицензию Qt HTTP Server.

## БД, сети и данные

db1: `groups(id INTEGER PRIMARY KEY, name TEXT NOT NULL)`. Общая db2: `items(id INTEGER PRIMARY KEY, group_id INTEGER NOT NULL, name TEXT NOT NULL)`, индекс group_id. group_id — логическая ссылка: SQL FOREIGN KEY между независимыми экземплярами PostgreSQL не создаётся. Согласованность seed детерминирована; записи API не поддерживает.

App-роли имеют CONNECT только к своей БД, USAGE public и SELECT таблиц; не имеют SUPERUSER, TEMP, DDL, INSERT/UPDATE/DELETE и CONNECT к postgres/template1. PgAdmin подключается отдельным административным пользователем postgres. Пароли в init-скриптах передаются через `psql \getenv` с SQL-экранированием.

Сети: `api` — Caddy, Service1, обе реплики Service2 и сервисы наблюдаемости; `admin` — Caddy/pgAdmin; `db1-net` (internal) — db1/Service1/pgAdmin; `db2-net` (internal) — db2/обе реплики Service2/pgAdmin. Gateway не имеет сети БД. На хост публикуется только gateway; прямых портов БД/реплик/pgAdmin нет.

Именованные volumes сохраняют db1, db2, pgAdmin и данные Caddy. SQL-init исполняется только на пустой БД: запуск второй реплики не выполняет seed заново. Изменение паролей в `.env` не меняет уже созданные роли/pgAdmin — измените их средствами БД/приложения или пересоздайте одноразовый стенд.

## Настройки и pgAdmin

Все параметры: `.env.example`. Порт gateway — `GATEWAY_BIND=127.0.0.1`, `GATEWAY_PORT=8080`. DB1/DB2 имеют отдельные имена, app-пользователей и app/admin-пароли. Внутренние порты: API 8080, PostgreSQL 5432. Compose отображает значения в `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `HTTP_PORT`.

`SERVICE2_BASE_URL=http://gateway:80`; `INSTANCE_ID` задаётся отдельно для A/B в Compose. `HTTP_CONNECT_TIMEOUT_MS=2000`, `HTTP_READ_TIMEOUT_MS=10000`; `DB_CONNECT_TIMEOUT_SECONDS=2`, `DB_STATEMENT_TIMEOUT_MS=3000`. Изменяя тайм-ауты, согласуйте их с Caddy и healthcheck. Для открытия стенда в локальной сети можно осознанно изменить bind; интернет-публикация требует отдельной защиты и TLS.

Откройте `http://localhost:$DEMO_PORT/pgadmin/`, войдите с `PGADMIN_DEFAULT_EMAIL` / `PGADMIN_DEFAULT_PASSWORD`. В группе MSA есть DB1 — Groups (`db1`) и DB2 — Items (`db2`): обе реплики используют именно DB2, третьего сервера БД нет. При подключении введите соответствующий DB1/DB2_ADMIN_PASSWORD. `servers.json` не содержит паролей. При нестандартных DB1_NAME/DB2_NAME нужная БД отображается в Databases; maintenance DB остаётся postgres.

Caddy снимает `/pgadmin` перед upstream и передаёт `X-Script-Name: /pgadmin`, сохраняя внешние ссылки/redirects. API-префикс сохраняется. PgAdmin работает в server mode; master password не требуется, enhanced cookie protection отключена для локального прокси. Браузерный CI использует стандартную локаль `en-US`, поскольку POSIX locale runner несовместима с Intl pgAdmin 9.8.

## Обслуживание и проверки

```sh
docker compose logs -f service1-v1 service2-v1-a service2-v1-b gateway
docker compose build service1-v1 service2-v1-a
docker compose up -d --wait --wait-timeout 180
docker compose exec service1-v1 sh -c 'curl -fsS "http://localhost:$HTTP_PORT/ready"'
docker compose exec service2-v1-a sh -c 'curl -fsS "http://localhost:$HTTP_PORT/ready"'
docker compose down
```

`down` сохраняет данные. **Следующая команда удаляет все данные БД и pgAdmin этого проекта; только для полного сброса одноразового стенда:**

```sh
docker compose down --volumes --remove-orphans
docker compose up --build -d --wait --wait-timeout 180
```

Если порт занят, выберите другое значение `DEMO_PORT` и снова экспортируйте `GATEWAY_PORT`. Если API не готов — `docker compose ps`, логи БД/реплик и Caddy, проверка первоначальных паролей и доступности QPSQL. Не публикуйте `.env` и полный `docker compose config`. Для Caddy: `docker compose run --rm --no-deps gateway caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile`.

Тесты и ограничения их запуска: [tests/README.md](tests/README.md). Результаты нового стенда: [GitHub Actions](https://github.com/sidorin001/msa2026-observability/actions). [VALIDATION.md](VALIDATION.md) содержит результаты исходного проекта. Проверки отказов и тестовые override-файлы предназначены только для отдельного одноразового окружения.

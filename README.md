# Боты мониторинга академии (Telegram + MAX)

Два сервиса:

- `tg-bot` — Telegram-бот (aiogram, long polling) + внутренний FastAPI `/notify`;
- `max-bot` — бот мессенджера MAX (httpx long polling) + внутренний FastAPI `/notify`.

Оба подтверждают вход на портал (`POST /api/auth/confirm` Next.js), отправляют
уведомления о заявках сисадмину и отвечают на команды `/start`, `/status`, `/help`.

## Структура

```
tg-bot/                 Telegram-бот (код, Dockerfile, тесты, .env.example)
max-bot/                MAX-бот (код, Dockerfile, тесты, .env.example)
tests/contract/         контрактные тесты общего JSON-контракта обоих ботов
scripts/run-tests.sh    запуск всех тестов (в Docker и локально на Linux)
scripts/install-server.sh  подготовка и запуск на сервере (Docker)
docker-compose.yml      прод-запуск обоих ботов (restart, healthcheck, hardening)
docker-compose.test.yml запуск тестов в контейнере
Dockerfile.test         образ для тестов
run-tests.cmd           запуск тестов в Docker на Windows (двойной щелчок)
start-bots.cmd / run-bots.ps1 / stop-bots.ps1 — локальный запуск без Docker (Windows)
```

## Секреты (токены)

- Токены хранятся **только** в `tg-bot/.env` и `max-bot/.env`.
- Эти файлы исключены из Git (`.gitignore`) и из контекста сборки Docker
  (`.dockerignore`), в образы не попадают, в логи не выводятся (есть редактирование секретов).
- В репозитории лежат только шаблоны `.env.example` с заглушками.
- На сервере файлы `.env` должны иметь права `600` (скрипт `install-server.sh` выставляет их сам).
- Тестовый контейнер секреты не получает — тесты работают на моках.

## Запуск на сервере (Linux, Docker)

1. Установите Docker Engine и плагин `docker compose` (v2), включите автозапуск:
   `sudo systemctl enable --now docker`.
2. Скопируйте проект на сервер (git clone или архив).
3. Создайте `.env`:
   ```bash
   cp tg-bot/.env.example tg-bot/.env
   cp max-bot/.env.example max-bot/.env
   ```
   Впишите в них `BOT_TOKEN` (Telegram — от `@BotFather`, MAX — от MasterBot),
   `INTERNAL_API_KEY` (одинаковый для обоих ботов и для веб-сервиса Next.js, минимум 16 символов),
   `ADMIN_CHAT_ID` и при необходимости `API_URL` (например `http://web:3000`, если веб-сервис
   поднимается в той же Docker-сети `academy_net`).
   Либо скопируйте уже готовые `.env` с рабочей машины (`scp`).
4. Запуск (сборка, подъём, ожидание healthcheck):
   ```bash
   sh scripts/install-server.sh --with-tests   # сначала тесты, затем запуск
   # или просто:
   sh scripts/install-server.sh
   ```
5. Полезные команды:
   ```bash
   docker compose ps                  # статус и healthcheck
   docker compose logs -f tg-bot max-bot
   docker compose restart tg-bot      # перезапуск одного сервиса
   docker compose down                # остановка
   docker compose up -d --build       # обновление после git pull
   ```

Контейнеры работают в изолированной сети `academy_net`, порты `3001`/`3002` наружу
**не** публикуются (`expose`), внутри образа процесс запущен под непривилегированным
пользователем, корневая ФС read-only. Политика `restart: unless-stopped` поднимает
ботов после перезагрузки сервера и падений. При временных сетевых ошибках
(недоступен `api.telegram.org` / `platform-api.max.ru`) бот не падает, а переподключается
с экспоненциальной задержкой; при неверном токене (401/403) завершается с кодом 1.

Для `/status`, входа через портал и уведомлений нужен веб-сервис Next.js (`API_URL`).
Если он не поднят, `/start` и `/help` работают, `/status` отвечает «Сервис временно недоступен».

## Тесты в Docker

```bash
# Windows: двойной щелчок по run-tests.cmd
# или из терминала:
docker compose -f docker-compose.test.yml build
docker compose -f docker-compose.test.yml run --rm tests

# Linux/macOS/сервер:
sh scripts/run-tests.sh                      # если зависимости установлены локально
docker compose -f docker-compose.test.yml run --rm --build tests
```

Тесты состоят из трёх наборов: `tg-bot/tests` (21), `max-bot/tests` (5),
`tests/contract` (4). Вывод pytest (`-v`) показывает каждый тест по имени.

## Локальный запуск без Docker (Windows)

Нужен Python 3.11+ с галочкой «Add Python to PATH».

1. Дважды щёлкните `start-bots.cmd`.
2. При первом запуске скрипт создаст venv, поставит зависимости, создаст `.env` из
   `.env.example` и попросит вписать `BOT_TOKEN`. Впишите токены и запустите снова.
3. Остановка: `stop-bots.ps1`. Логи: `tg-bot.log`, `max-bot.log`.

## Переменные окружения

| Переменная | Обязательная | По умолчанию | Описание |
|---|---|---|---|
| `BOT_TOKEN` | Да | — | Токен бота (Telegram — `@BotFather`, MAX — MasterBot) |
| `INTERNAL_API_KEY` | Да | — | Общий секрет `X-Internal-Api-Key` (мин. 16 символов) |
| `ADMIN_CHAT_ID` | Да | — | ID чата/группы сисадминов для уведомлений |
| `API_URL` | Нет | `http://web:3000` | Адрес REST API Next.js в сети `academy_net` |
| `BOT_HTTP_HOST` | Нет | `0.0.0.0` | Адрес внутреннего FastAPI (не публиковать наружу) |
| `BOT_HTTP_PORT` | Нет | `3001` / `3002` | Порт внутреннего FastAPI (`/notify`, `/health`) |
| `MAX_API_URL` | Нет | `https://platform-api.max.ru` | Базовый URL Max Bot API |
| `LOG_LEVEL` | Нет | `INFO` | Уровень логирования |
| `AUTH_TOKEN_TTL_SECONDS` | Нет | `300` | Время жизни токена авторизации |
| `TELEGRAM_PROXY_URL` (tg-bot) | Нет | — | Прокси для Telegram Bot API, если `api.telegram.org` недоступен напрямую: `socks5://host:1080`, `socks5://user:pass@host:1080` или `http://host:3128`. Можно перечислить несколько через запятую — бот автоматически переключится на рабочий (проверка каждые 60 с и при старте). Слово `direct` в списке означает прямое подключение (через VPN/обычную сеть). В `tg-bot/.env.example` стоит `direct` + публичные прокси как резерв |

## Команды ботов

| Команда | Описание |
|---|---|
| `/start` | Приветствие / вход по диплинку `?start=<token>` или 6-значному коду |
| `/status` | Проверка привязки аккаунта (нужен веб-сервис Next.js) |
| `/help` | Справка |

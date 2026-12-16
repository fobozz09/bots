# Боты мониторинга академии (Telegram + MAX)

Два бота: `tg-bot` (Telegram, aiogram) и `max-bot` (мессенджер MAX).
Оба умеют подтверждать вход на портал и отправлять уведомления сисадмину,
а также отвечают на команды `/start`, `/status`, `/help`.

## Быстрый старт на Windows (без Docker)

Нужен только установленный **Python 3.11+** (при установке отметьте «Add Python to PATH»).

1. Скачайте/распакуйте проект.
2. Дважды щёлкните **`start-bots.cmd`**.
3. При первом запуске скрипт сам создаст окружения и файлы `.env` и попросит вписать токены.
   Откройте:
   - `tg-bot\.env` — впишите `BOT_TOKEN` от [@BotFather](https://t.me/BotFather);
   - `max-bot\.env` — впишите токен MAX-бота (MasterBot в MAX), либо удалите/переименуйте
     папку `max-bot`, если MAX пока не нужен (тогда скрипт просто пропустит его).
4. Запустите `start-bots.cmd` снова — боты стартуют в фоне.
5. Остановка: `stop-bots.ps1` (или `powershell -ExecutionPolicy Bypass -File .\stop-bots.ps1`).

Логи: `tg-bot.log`, `max-bot.log` в корне проекта.

> `.env` в репозиторий не попадает — токены хранятся только у вас на компьютере.

## Быстрый старт через Docker

```bash
cp tg-bot/.env.example tg-bot/.env   # впишите BOT_TOKEN, INTERNAL_API_KEY, ADMIN_CHAT_ID
cp max-bot/.env.example max-bot/.env # то же для MAX
docker compose up -d --build
```

## Команды ботов

| Команда | Описание |
|---|---|
| `/start` | Приветствие / вход по ссылке `?start=<token>` |
| `/status` | Проверка привязки аккаунта (нужен веб-сервис Next.js) |
| `/help` | Справка |

## Что нужно для полной работы

`/status`, вход через портал и уведомления о заявках обращаются к REST API Next.js
(`API_URL`, по умолчанию `http://web:3000`). Без этого сервиса боты работают
как чат-справочник: `/start` и `/help` отвечают, `/status` — «Сервис временно недоступен».

## Структура

```
tg-bot/        Telegram-бот (aiogram + FastAPI /notify)
max-bot/       MAX-бот (httpx + FastAPI /notify)
tests/         контрактные тесты
run-bots.ps1   локальный запуск (создаёт venv, ставит зависимости, стартует ботов)
stop-bots.ps1  остановка
start-bots.cmd двойной щелчок для запуска
```

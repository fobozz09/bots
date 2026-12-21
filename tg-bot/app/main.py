"""Entrypoint launching aiogram long polling and FastAPI notify server together."""

from __future__ import annotations

import asyncio
import logging
import signal

import uvicorn
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramUnauthorizedError
from aiogram.types import BotCommand

from app.api_client import NextJsApiClient
from app.config import Settings, setup_logging
from app.handlers import callbacks_router, commands_router, start_router
from app.notify_server import create_notify_app

logger = logging.getLogger(__name__)

POLLING_RETRY_INITIAL_SECONDS = 5.0
POLLING_RETRY_MAX_SECONDS = 60.0


def _telegram_commands() -> list[BotCommand]:
    return [
        BotCommand(command="start", description="Войти на портал академии"),
        BotCommand(command="status", description="Проверить статус авторизации"),
        BotCommand(command="help", description="Справка по использованию бота"),
    ]


def build_dispatcher(api_client: NextJsApiClient, settings: Settings) -> Dispatcher:
    """Create and configure aiogram Dispatcher with routers and dependencies."""
    dp = Dispatcher()
    dp["api_client"] = api_client
    dp["settings"] = settings
    dp.include_router(start_router)
    dp.include_router(commands_router)
    dp.include_router(callbacks_router)
    return dp


async def run() -> int:
    """Start Telegram polling and the internal FastAPI server concurrently.

    Temporary network/API errors are retried with exponential backoff so the bot
    survives restarts of the network or Telegram API on a long-running server.
    Returns a process exit code (non-zero for fatal configuration errors).
    """
    settings = Settings()
    setup_logging(
        settings.LOG_LEVEL,
        secrets=[
            settings.BOT_TOKEN.get_secret_value(),
            settings.INTERNAL_API_KEY.get_secret_value(),
        ],
    )

    logger.info(
        "Starting tg-bot (API_URL=%s, HTTP_PORT=%d)",
        settings.API_URL,
        settings.BOT_HTTP_PORT,
    )

    api_client = NextJsApiClient(
        api_url=settings.API_URL,
        internal_api_key=settings.INTERNAL_API_KEY.get_secret_value(),
        provider="telegram",
    )
    proxy_url = (settings.TELEGRAM_PROXY_URL or "").strip() or None
    if proxy_url:
        logger.info("Telegram Bot API will be accessed via configured proxy")
        bot_session = AiohttpSession(proxy=proxy_url)
        bot = Bot(
            token=settings.BOT_TOKEN.get_secret_value(),
            session=bot_session,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
    else:
        bot = Bot(
            token=settings.BOT_TOKEN.get_secret_value(),
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
    dp = build_dispatcher(api_client=api_client, settings=settings)

    notify_app = create_notify_app(bot=bot, settings=settings)
    uvicorn_config = uvicorn.Config(
        app=notify_app,
        host=settings.BOT_HTTP_HOST,
        port=settings.BOT_HTTP_PORT,
        log_level=settings.LOG_LEVEL.lower(),
        access_log=False,
    )
    uvicorn_server = uvicorn.Server(uvicorn_config)

    loop = asyncio.get_running_loop()
    shutdown_event = asyncio.Event()
    exit_code = 0

    def _request_shutdown() -> None:
        logger.info("Shutdown signal received, stopping tg-bot...")
        shutdown_event.set()
        uvicorn_server.should_exit = True
        asyncio.create_task(dp.stop_polling())

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _request_shutdown)
        except NotImplementedError:
            # Windows event loops do not support add_signal_handler
            pass

    async def _sleep_or_shutdown(timeout: float) -> bool:
        """Wait ``timeout`` seconds; return True early if shutdown was requested."""
        try:
            await asyncio.wait_for(shutdown_event.wait(), timeout=timeout)
            return True
        except asyncio.TimeoutError:
            return False

    def _log_unauthorized() -> None:
        logger.error(
            "Telegram rejected BOT_TOKEN (401 Unauthorized). "
            "Verify or regenerate BOT_TOKEN in @BotFather and update tg-bot/.env."
        )

    async def _setup_bot() -> bool:
        """Delete webhook and register commands, retrying transient network errors."""
        delay = 1.0
        while not shutdown_event.is_set():
            try:
                await bot.delete_webhook(drop_pending_updates=False)
            except TelegramUnauthorizedError:
                _log_unauthorized()
                return False
            except (TelegramAPIError, asyncio.TimeoutError) as exc:
                logger.warning(
                    "Telegram API unavailable during startup (%s); retrying in %.0fs",
                    exc,
                    delay,
                )
                if await _sleep_or_shutdown(delay):
                    return False
                delay = min(delay * 2, POLLING_RETRY_MAX_SECONDS)
                continue

            try:
                await bot.set_my_commands(_telegram_commands())
            except TelegramUnauthorizedError:
                _log_unauthorized()
                return False
            except (TelegramAPIError, asyncio.TimeoutError) as exc:
                logger.warning("Could not register Telegram bot commands: %s", exc)
            return True
        return False

    async def _run_polling() -> None:
        nonlocal exit_code
        if not await _setup_bot():
            if shutdown_event.is_set():
                uvicorn_server.should_exit = True
                return
            exit_code = 1
            uvicorn_server.should_exit = True
            return

        delay = POLLING_RETRY_INITIAL_SECONDS
        while not shutdown_event.is_set():
            try:
                await dp.start_polling(bot, handle_signals=False)
                return
            except TelegramUnauthorizedError:
                _log_unauthorized()
                exit_code = 1
                uvicorn_server.should_exit = True
                return
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(
                    "Telegram polling terminated unexpectedly (%s); restarting in %.0fs",
                    exc,
                    delay,
                )
                if await _sleep_or_shutdown(delay):
                    return
                delay = min(delay * 2, POLLING_RETRY_MAX_SECONDS)

    async def _run_http() -> None:
        try:
            await uvicorn_server.serve()
        finally:
            shutdown_event.set()
            try:
                await dp.stop_polling()
            except RuntimeError:
                pass

    try:
        await asyncio.gather(_run_polling(), _run_http())
    finally:
        await api_client.aclose()
        await bot.session.close()
        logger.info("tg-bot stopped cleanly.")
    return exit_code


def main() -> None:
    """CLI entrypoint."""
    try:
        code = asyncio.run(run())
    except KeyboardInterrupt:
        code = 0
    if code:
        raise SystemExit(code)


if __name__ == "__main__":
    main()

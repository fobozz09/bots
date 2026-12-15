"""Entrypoint launching aiogram long polling and FastAPI notify server together."""

from __future__ import annotations

import asyncio
import logging
import signal

import uvicorn
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramUnauthorizedError
from aiogram.types import BotCommand

from app.api_client import NextJsApiClient
from app.config import Settings, setup_logging
from app.handlers import callbacks_router, commands_router, start_router
from app.notify_server import create_notify_app

logger = logging.getLogger(__name__)


def build_dispatcher(api_client: NextJsApiClient, settings: Settings) -> Dispatcher:
    """Create and configure aiogram Dispatcher with routers and dependencies."""
    dp = Dispatcher()
    dp["api_client"] = api_client
    dp["settings"] = settings
    dp.include_router(start_router)
    dp.include_router(commands_router)
    dp.include_router(callbacks_router)
    return dp


async def run() -> None:
    """Start Telegram polling and the internal FastAPI server concurrently."""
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
    bot = Bot(
        token=settings.BOT_TOKEN.get_secret_value(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = build_dispatcher(api_client=api_client, settings=settings)

    notify_app = create_notify_app(bot=bot, settings=settings)
    uvicorn_config = uvicorn.Config(
        app=notify_app,
        host="0.0.0.0",
        port=settings.BOT_HTTP_PORT,
        log_level=settings.LOG_LEVEL.lower(),
        access_log=False,
    )
    uvicorn_server = uvicorn.Server(uvicorn_config)

    loop = asyncio.get_running_loop()

    def _request_shutdown() -> None:
        logger.info("Shutdown signal received, stopping tg-bot...")
        uvicorn_server.should_exit = True
        asyncio.create_task(dp.stop_polling())

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _request_shutdown)
        except NotImplementedError:
            # Windows event loops do not support add_signal_handler
            pass

    async def _run_polling() -> None:
        try:
            await bot.delete_webhook(drop_pending_updates=False)
            try:
                await bot.set_my_commands(
                    [
                        BotCommand(command="start", description="Войти на портал академии"),
                        BotCommand(command="status", description="Проверить статус авторизации"),
                        BotCommand(command="help", description="Справка по использованию бота"),
                    ]
                )
            except TelegramUnauthorizedError:
                raise
            except TelegramAPIError as exc:
                logger.warning("Could not register Telegram bot commands: %s", exc)
            await dp.start_polling(bot, handle_signals=False)
        except TelegramUnauthorizedError:
            logger.error(
                "Telegram rejected BOT_TOKEN (401 Unauthorized). "
                "Verify or regenerate BOT_TOKEN in @BotFather and update tg-bot/.env."
            )
            uvicorn_server.should_exit = True
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Telegram polling terminated unexpectedly")
            uvicorn_server.should_exit = True
            raise

    async def _run_http() -> None:
        try:
            await uvicorn_server.serve()
        finally:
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


def main() -> None:
    """CLI entrypoint."""
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

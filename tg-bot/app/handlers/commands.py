"""Handlers for /help and /status commands."""

from __future__ import annotations

import html
import logging

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from app.api_client import NextJsApiClient
from app.handlers.start import safe_reply

logger = logging.getLogger(__name__)
router = Router(name="commands")

HELP_TEXT = (
    "Справка по боту мониторинга неисправностей академии:\n\n"
    "1. Для входа на портал откройте сайт академии и нажмите «Войти через Telegram».\n"
    "2. Если диплинк не сработал, скопируйте 6-значный код с портала и отправьте его сюда.\n"
    "3. Проверить статус привязки аккаунта можно командой /status.\n\n"
    "Если возникли проблемы с доступом или работой бота, обратитесь к системному администратору академии."
)


@router.message(Command("help"))
async def handle_help(message: Message) -> None:
    """Send short instructions on how to authorize and who to contact."""
    await safe_reply(message, HELP_TEXT)


@router.message(Command("status"))
async def handle_status(message: Message, api_client: NextJsApiClient) -> None:
    """Query GET /api/auth/me to check whether the Telegram account is linked."""
    user = message.from_user
    if user is None:
        await safe_reply(message, "Не удалось определить пользователя Telegram.")
        return

    result = await api_client.get_auth_status(str(user.id))

    if result.not_implemented:
        await safe_reply(message, "Функция недоступна")
        return

    if result.is_network_error:
        await safe_reply(message, "Сервис временно недоступен. Попробуйте позже.")
        return

    if result.error_code in {"INTERNAL_KEY_INVALID", "INVALID_API_KEY"}:
        logger.error(
            "Configuration error: Next.js rejected X-Internal-Api-Key on /api/auth/me (code=%s)",
            result.error_code,
        )
        await safe_reply(message, "Сервис временно недоступен.")
        return

    if result.status_code in {401, 403} or (result.success and not result.authorized):
        await safe_reply(
            message,
            'Вы ещё не авторизованы на портале. Откройте портал академии и нажмите "Войти через Telegram".',
        )
        return

    if result.success and result.authorized:
        name = result.display_name or user.full_name or str(user.id)
        await safe_reply(message, f"Вы авторизованы на портале под именем: {html.escape(name)}.")
        return

    await safe_reply(message, "Не удалось проверить статус авторизации. Попробуйте позже.")

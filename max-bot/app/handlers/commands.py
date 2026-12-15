"""Handlers for /help and /status commands in Max bot."""

from __future__ import annotations

import logging
from typing import Any

from app.api_client import NextJsApiClient
from app.handlers.start import safe_reply
from app.max_client import MaxBotClient

logger = logging.getLogger(__name__)

HELP_TEXT = (
    "Справка по боту мониторинга неисправностей академии:\n\n"
    "1. Для входа на портал откройте сайт академии и нажмите «Войти через Max».\n"
    "2. Если диплинк не сработал, скопируйте 6-значный код с портала и отправьте его сюда.\n"
    "3. Проверить статус привязки аккаунта можно командой /status.\n\n"
    "Если возникли проблемы с доступом или работой бота, обратитесь к системному администратору академии."
)


async def handle_help(
    *,
    user: dict[str, Any],
    chat_id: int | None,
    max_client: MaxBotClient,
) -> None:
    """Send short instructions on how to authorize and who to contact."""
    await safe_reply(
        max_client,
        chat_id=chat_id,
        user_id=user.get("user_id"),
        text=HELP_TEXT,
    )


async def handle_status(
    *,
    user: dict[str, Any],
    chat_id: int | None,
    max_client: MaxBotClient,
    api_client: NextJsApiClient,
) -> None:
    """Query GET /api/auth/me to check whether the Max account is linked."""
    raw_user_id = user.get("user_id")
    if raw_user_id is None:
        await safe_reply(
            max_client,
            chat_id=chat_id,
            user_id=None,
            text="Не удалось определить пользователя Max.",
        )
        return

    result = await api_client.get_auth_status(str(raw_user_id))

    if result.not_implemented:
        await safe_reply(
            max_client,
            chat_id=chat_id,
            user_id=int(raw_user_id),
            text="Функция недоступна",
        )
        return

    if result.is_network_error:
        await safe_reply(
            max_client,
            chat_id=chat_id,
            user_id=int(raw_user_id),
            text="Сервис временно недоступен. Попробуйте позже.",
        )
        return

    if result.error_code in {"INTERNAL_KEY_INVALID", "INVALID_API_KEY"}:
        logger.error(
            "Configuration error: Next.js rejected X-Internal-Api-Key on /api/auth/me (code=%s)",
            result.error_code,
        )
        await safe_reply(
            max_client,
            chat_id=chat_id,
            user_id=int(raw_user_id),
            text="Сервис временно недоступен.",
        )
        return

    if result.status_code in {401, 403} or (result.success and not result.authorized):
        await safe_reply(
            max_client,
            chat_id=chat_id,
            user_id=int(raw_user_id),
            text='Вы ещё не авторизованы на портале. Откройте портал академии и нажмите "Войти через Max".',
        )
        return

    if result.success and result.authorized:
        name = result.display_name or user.get("name") or str(raw_user_id)
        await safe_reply(
            max_client,
            chat_id=chat_id,
            user_id=int(raw_user_id),
            text=f"Вы авторизованы на портале под именем: {name}.",
        )
        return

    await safe_reply(
        max_client,
        chat_id=chat_id,
        user_id=int(raw_user_id),
        text="Не удалось проверить статус авторизации. Попробуйте позже.",
    )

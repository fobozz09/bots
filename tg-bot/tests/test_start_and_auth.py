"""Tests for /start, 6-digit fallback, /help, /status, and API error handling."""

from __future__ import annotations

import json
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import CommandObject

from app.api_client import NextJsApiClient
from app.config import SecretRedactionFilter, Settings
from app.handlers.commands import HELP_TEXT, handle_help, handle_status
from app.handlers.start import handle_six_digit_code, handle_start, is_valid_auth_token


def make_settings() -> Settings:
    return Settings(
        BOT_TOKEN="123456:SECRET_BOT_TOKEN",
        API_URL="http://web:3000",
        INTERNAL_API_KEY="super-secret-internal-key",
        ADMIN_CHAT_ID=-1001234567890,
        BOT_HTTP_PORT=3001,
        LOG_LEVEL="INFO",
        AUTH_TOKEN_TTL_SECONDS=300,
    )


def make_message(
    text: str,
    *,
    user_id: int = 9876543210123,
    username: str | None = "ivan_petrov",
    first_name: str | None = "Иван",
    last_name: str | None = "Петров",
) -> SimpleNamespace:
    return SimpleNamespace(
        text=text,
        from_user=SimpleNamespace(
            id=user_id,
            username=username,
            first_name=first_name,
            last_name=last_name,
            full_name=f"{first_name or ''} {last_name or ''}".strip(),
        ),
        answer=AsyncMock(),
    )


def test_token_validation() -> None:
    assert is_valid_auth_token("550e8400-e29b-41d4-a716-446655440000") is True
    assert is_valid_auth_token("123456") is True
    assert is_valid_auth_token("000000") is True
    assert is_valid_auth_token("12345") is False
    assert is_valid_auth_token("1234567") is False
    assert is_valid_auth_token("not-a-uuid") is False
    # UUID v1 should be rejected (only UUID v4 or 6-digit code allowed)
    assert is_valid_auth_token("550e8400-e29b-11d4-a716-446655440000") is False


@pytest.mark.asyncio
async def test_start_without_token_replies_with_instruction() -> None:
    settings = make_settings()
    api_client = NextJsApiClient(
        api_url=settings.API_URL,
        internal_api_key=settings.INTERNAL_API_KEY.get_secret_value(),
        transport=httpx.MockTransport(lambda req: httpx.Response(200)),
    )
    msg = make_message("/start")
    await handle_start(msg, CommandObject(command="start", args=None), api_client, settings)
    await api_client.aclose()

    msg.answer.assert_awaited_once()
    reply = msg.answer.call_args.args[0]
    assert 'Откройте портал академии и нажмите "Войти через Telegram"' in reply


@pytest.mark.asyncio
async def test_start_with_invalid_token_format_does_not_call_api() -> None:
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"success": True})

    settings = make_settings()
    api_client = NextJsApiClient(
        api_url=settings.API_URL,
        internal_api_key=settings.INTERNAL_API_KEY.get_secret_value(),
        transport=httpx.MockTransport(handler),
    )
    msg = make_message("/start broken_token")
    await handle_start(msg, CommandObject(command="start", args="broken_token"), api_client, settings)
    await api_client.aclose()

    assert called is False
    msg.answer.assert_awaited_once_with(
        "Ссылка авторизации повреждена. Запросите новую на портале"
    )


@pytest.mark.asyncio
async def test_start_valid_uuid_sends_exact_contract_payload() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["api_key"] = request.headers.get("X-Internal-Api-Key")
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(200, json={"success": True, "data": {"user_id": 42}})

    settings = make_settings()
    api_client = NextJsApiClient(
        api_url=settings.API_URL,
        internal_api_key=settings.INTERNAL_API_KEY.get_secret_value(),
        transport=httpx.MockTransport(handler),
    )
    token = "550e8400-e29b-41d4-a716-446655440000"
    msg = make_message(f"/start {token}", user_id=9876543210123, username=None)
    await handle_start(msg, CommandObject(command="start", args=token), api_client, settings)
    await api_client.aclose()

    assert captured["url"] == "http://web:3000/api/auth/confirm"
    assert captured["api_key"] == "super-secret-internal-key"
    assert captured["body"] == {
        "token": token,
        "provider": "telegram",
        "messenger_user_id": "9876543210123",
        "username": None,
        "first_name": "Иван",
        "last_name": "Петров",
    }
    assert isinstance(captured["body"]["messenger_user_id"], str)
    msg.answer.assert_awaited_once_with(
        "Вы успешно авторизовались на портале академии. Вернитесь в браузер."
    )


@pytest.mark.asyncio
async def test_six_digit_fallback_calls_confirm() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(200, json={"success": True})

    settings = make_settings()
    api_client = NextJsApiClient(
        api_url=settings.API_URL,
        internal_api_key=settings.INTERNAL_API_KEY.get_secret_value(),
        transport=httpx.MockTransport(handler),
    )
    msg = make_message("482910")
    await handle_six_digit_code(msg, api_client, settings)
    await api_client.aclose()

    assert captured["body"]["token"] == "482910"
    assert captured["body"]["provider"] == "telegram"
    msg.answer.assert_awaited_once_with(
        "Вы успешно авторизовались на портале академии. Вернитесь в браузер."
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("code", "expected_text"),
    [
        ("TOKEN_EXPIRED", "Срок действия ссылки истёк (5 минут). Запросите новую на портале."),
        ("TOKEN_INVALID", "Ссылка недействительна. Запросите новую на портале."),
        ("TOKEN_ALREADY_USED", "Ссылка уже была использована. Запросите новую на портале."),
        ("PROVIDER_MISMATCH", "Этот код/ссылка предназначены для другого мессенджера. Используйте нужного бота или запросите вход заново на портале."),
        ("INTERNAL_KEY_INVALID", "Сервис временно недоступен."),
    ],
)
async def test_api_error_codes_mapping(code: str, expected_text: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={"success": False, "error": {"code": code, "message": "error"}},
        )

    settings = make_settings()
    api_client = NextJsApiClient(
        api_url=settings.API_URL,
        internal_api_key=settings.INTERNAL_API_KEY.get_secret_value(),
        transport=httpx.MockTransport(handler),
    )
    msg = make_message("/start 123456")
    await handle_start(msg, CommandObject(command="start", args="123456"), api_client, settings)
    await api_client.aclose()

    msg.answer.assert_awaited_once_with(expected_text)


@pytest.mark.asyncio
async def test_5xx_retries_three_times_then_returns_unavailable() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(503, json={"success": False})

    settings = make_settings()
    api_client = NextJsApiClient(
        api_url=settings.API_URL,
        internal_api_key=settings.INTERNAL_API_KEY.get_secret_value(),
        retry_delays=(0.0, 0.0, 0.0),
        transport=httpx.MockTransport(handler),
    )
    assert NextJsApiClient.__init__.__defaults__ is not None

    msg = make_message("/start 123456")
    await handle_start(msg, CommandObject(command="start", args="123456"), api_client, settings)
    await api_client.aclose()

    # Initial attempt + 3 retries = 4 total attempts
    assert attempts == 4
    msg.answer.assert_awaited_once_with("Сервис временно недоступен. Попробуйте позже.")


@pytest.mark.asyncio
async def test_timeout_retries_and_does_not_crash() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ReadTimeout("timed out", request=request)

    settings = make_settings()
    api_client = NextJsApiClient(
        api_url=settings.API_URL,
        internal_api_key=settings.INTERNAL_API_KEY.get_secret_value(),
        retry_delays=(0.0, 0.0, 0.0),
        transport=httpx.MockTransport(handler),
    )
    msg = make_message("/start 123456")
    await handle_start(msg, CommandObject(command="start", args="123456"), api_client, settings)
    await api_client.aclose()

    assert attempts == 4
    msg.answer.assert_awaited_once_with("Сервис временно недоступен. Попробуйте позже.")


@pytest.mark.asyncio
async def test_help_and_status_commands() -> None:
    settings = make_settings()

    msg_help = make_message("/help")
    await handle_help(msg_help)
    msg_help.answer.assert_awaited_once_with(HELP_TEXT)

    # /status when 404 -> "Функция недоступна"
    api_404 = NextJsApiClient(
        api_url=settings.API_URL,
        internal_api_key=settings.INTERNAL_API_KEY.get_secret_value(),
        transport=httpx.MockTransport(lambda req: httpx.Response(404)),
    )
    msg_status_404 = make_message("/status")
    await handle_status(msg_status_404, api_404)
    await api_404.aclose()
    msg_status_404.answer.assert_awaited_once_with("Функция недоступна")

    # /status when 200 -> reports user name
    api_200 = NextJsApiClient(
        api_url=settings.API_URL,
        internal_api_key=settings.INTERNAL_API_KEY.get_secret_value(),
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                200,
                json={
                    "success": True,
                    "data": {
                        "authorized": True,
                        "first_name": "Иван",
                        "last_name": "Петров",
                    },
                },
            )
        ),
    )
    msg_status_200 = make_message("/status")
    await handle_status(msg_status_200, api_200)
    await api_200.aclose()
    assert "Петров Иван" in msg_status_200.answer.call_args.args[0]

    # /status escapes HTML characters in display name
    api_html = NextJsApiClient(
        api_url=settings.API_URL,
        internal_api_key=settings.INTERNAL_API_KEY.get_secret_value(),
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                200,
                json={"success": True, "data": {"authorized": True, "name": "<Admin & Dev>"}},
            )
        ),
    )
    msg_status_html = make_message("/status")
    await handle_status(msg_status_html, api_html)
    await api_html.aclose()
    assert "&lt;Admin &amp; Dev&gt;" in msg_status_html.answer.call_args.args[0]


@pytest.mark.asyncio
async def test_telegram_api_error_on_reply_does_not_crash() -> None:
    settings = make_settings()
    api_client = NextJsApiClient(
        api_url=settings.API_URL,
        internal_api_key=settings.INTERNAL_API_KEY.get_secret_value(),
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"success": True})),
    )
    msg = make_message("/start")
    msg.answer.side_effect = TelegramBadRequest(method=None, message="Forbidden: bot was blocked")
    await handle_start(msg, CommandObject(command="start", args=None), api_client, settings)
    await api_client.aclose()


def test_secret_redaction_filter_masks_bot_token() -> None:
    filt = SecretRedactionFilter(["123456:SECRET_BOT_TOKEN", "super-secret-internal-key"])
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Calling https://api.telegram.org/bot123456:SECRET_BOT_TOKEN/getUpdates with key=%s",
        args=("super-secret-internal-key",),
        exc_info=None,
    )
    filt.filter(record)
    rendered = record.msg % record.args
    assert "123456:SECRET_BOT_TOKEN" not in rendered
    assert "super-secret-internal-key" not in rendered
    assert "***REDACTED***" in rendered

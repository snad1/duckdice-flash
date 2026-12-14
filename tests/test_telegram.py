import asyncio
import logging

import httpx

from flash.duckapi import read_balance
from flash.telegram import HELP, Telegram

TOKEN = "123456:SECRET-TOKEN"
OWNER = 42


def updates(*messages):
    return {"ok": True, "result": [
        {"update_id": i + 1, "message": {"chat": {"id": chat}, "text": text}}
        for i, (chat, text) in enumerate(messages)
    ]}


def run(coro):
    return asyncio.run(coro)


def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_only_owner_commands_come_through():
    def handler(request):
        return httpx.Response(200, json=updates((OWNER, "/reset"), (999, "/status"),
                                                (OWNER, "/status@FlashBot"), (OWNER, "hello")))

    async def go():
        async with client(handler) as http:
            tg = Telegram(http, TOKEN, OWNER)
            return await tg.commands(), tg._offset

    commands, offset = run(go())
    assert commands == ["/reset", "/status", "/help"]
    assert offset == 5


def test_odd_owner_messages_never_raise():
    def handler(request):
        return httpx.Response(200, json=updates((OWNER, "@FlashBot"), (OWNER, "   "), (OWNER, "@"),
                                                (OWNER, "/shot@FlashBot now"), (OWNER, None)))

    async def go():
        async with client(handler) as http:
            return await Telegram(http, TOKEN, OWNER).commands()

    assert run(go()) == ["/help", "/help", "/help", "/shot", "/help"]


def test_send_failure_is_logged_without_the_token(caplog):
    def handler(request):
        return httpx.Response(500, text="boom")

    async def go():
        async with client(handler) as http:
            await Telegram(http, TOKEN, OWNER).send(HELP)

    with caplog.at_level(logging.WARNING):
        run(go())
    assert "Telegram send failed" in caplog.text
    assert TOKEN not in caplog.text


def test_poll_failure_returns_no_commands():
    def handler(request):
        raise httpx.ConnectError("down")

    async def go():
        async with client(handler) as http:
            return await Telegram(http, TOKEN, OWNER, retry_delay=0.01).commands()

    assert run(go()) == []


def test_balance_read_and_failure_hides_key(caplog):
    key = "K" * 36

    def ok(request):
        assert request.url.path == "/api/bot/stats/USDT"
        return httpx.Response(200, json={"balances": {"main": "21.95710886"}})

    def bad(request):
        return httpx.Response(403, text="Just a moment...")

    async def go(handler):
        async with client(handler) as http:
            return await read_balance(http, key, "USDT")

    assert run(go(ok)) == 21.95710886
    with caplog.at_level(logging.WARNING):
        assert run(go(bad)) is None
    assert "Balance read failed" in caplog.text
    assert key not in caplog.text


def test_control_commands_parse_and_start_is_only_help():
    def handler(request):
        return httpx.Response(200, json=updates((OWNER, "/reload"), (OWNER, "/RESTART@FlashBot"),
                                                (OWNER, "/run"), (OWNER, "/stop"), (OWNER, "/start")))

    async def go():
        async with client(handler) as http:
            return await Telegram(http, TOKEN, OWNER).commands()

    assert run(go()) == ["/reload", "/restart", "/run", "/stop", "/help"]


def test_ack_confirms_the_read_offset_without_waiting():
    seen = []

    def handler(request):
        seen.append(dict(request.url.params))
        return httpx.Response(200, json=updates((OWNER, "/restart")))

    async def go():
        async with client(handler) as http:
            tg = Telegram(http, TOKEN, OWNER)
            await tg.commands()
            await tg.ack()

    run(go())
    assert seen[-1] == {"offset": "2", "timeout": "0"}

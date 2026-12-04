"""Logging in to the game's store by QR, and tying that login to an account.

The store is a scripted stand-in behind httpx's MockTransport. Its answers are
the real ones, read on 2026-12-04: getindex.php hands out a token, and
getuser.php says -1 until the token is scanned in the game, then 0 with the
account (whose game id it calls `token`).
"""
from __future__ import annotations

import io

import httpx
import pytest
import pytest_asyncio
from PIL import Image
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from dwsbot import gamelogin
from dwsbot.db import Base
from dwsbot.gamelogin import (
    Account,
    AccountTaken,
    LoginError,
    TooMany,
    accounts_of,
    link_account,
    remove_account,
)
from dwsbot.models import AppUser, AuditLog, GameAccount


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(type_, compiler, **kw):  # noqa: ARG001
    return "JSON"


TOKEN = "c1ba0d6e-1f2a-4b3c-8d4e-5f6a7b8c9d0e"
UID = "1477932001000413"
SCANNED = {"code": 0, "message": "", "result": {"token": UID, "name": "고추바사삭Goba"}}


def store(answers):
    """A store that answers getuser.php from `answers`, one per poll, the last repeating."""
    polls = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/getindex.php":
            return httpx.Response(200, json={"token": TOKEN, "serverTime": 1, "apkurl": ""})
        if request.url.path == "/getuser.php":
            polls.append(request.url.params.get("uuid"))
            body = answers[min(len(polls), len(answers)) - 1]
            return httpx.Response(200, json=body)
        return httpx.Response(404)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client, polls


async def _no_sleep(_):
    return None


async def test_a_new_login_is_the_token_the_store_hands_out():
    client, _ = store([{"code": -1}])
    async with client:
        assert await gamelogin.new_token(client) == TOKEN


async def test_a_store_that_hands_out_nothing_is_an_error():
    client = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"serverTime": 1})))
    async with client:
        with pytest.raises(LoginError):
            await gamelogin.new_token(client)


async def test_waiting_ends_with_the_account_once_it_is_scanned():
    client, polls = store([{"code": -1}, {"code": -1}, SCANNED])
    async with client:
        account = await gamelogin.wait_for_scan(client, TOKEN, sleep=_no_sleep)
    assert account == Account(uid=UID, name="고추바사삭Goba")
    assert polls == [TOKEN] * 3


async def test_nobody_scanning_runs_out_of_time():
    client, polls = store([{"code": -1}])
    ticks = iter(range(0, 1000, 2))
    async with client:
        account = await gamelogin.wait_for_scan(
            client, TOKEN, seconds=10, sleep=_no_sleep, clock=lambda: next(ticks))
    assert account is None
    assert 4 <= len(polls) <= 7


async def test_a_refused_login_is_an_error_not_a_wait():
    client, _ = store([{"code": 10006, "message": "system fail"}])
    async with client:
        with pytest.raises(LoginError):
            await gamelogin.wait_for_scan(client, TOKEN, sleep=_no_sleep)


async def test_a_dropped_poll_is_tried_again():
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ConnectError("boom")
        return httpx.Response(200, json=SCANNED)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    async with client:
        assert (await gamelogin.wait_for_scan(client, TOKEN, sleep=_no_sleep)).uid == UID


def test_the_qr_is_a_png_of_the_token():
    image = Image.open(io.BytesIO(gamelogin.qr_png(TOKEN)))
    assert image.format == "PNG"
    assert image.width >= 200


def test_the_phone_link_keeps_the_token_out_of_the_server_logs():
    link = gamelogin.phone_link("https://pou.migrate413.com/", TOKEN)
    # After the #, so the browser never sends it to GitHub Pages.
    assert link == f"https://pou.migrate413.com/game-login/#{TOKEN}"


# ---------------------------------------------------------------- the account

@pytest_asyncio.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


ME = Account(uid=UID, name="고추바사삭Goba")
ALT = Account(uid="1477932001000999", name="Goba alt")


async def test_a_scan_adds_the_game_account_with_auto_redeem_on(db):
    async with db() as s:
        account, added = await link_account(s, discord_id=7, username="gnar_.", account=ME,
                                            token=TOKEN)
        assert added is True
    async with db() as s:
        account = await s.scalar(select(GameAccount))
        assert (account.game_uid, account.name, account.game_uuid, account.auto_redeem) == (
            UID, "고추바사삭Goba", TOKEN, True)
        assert (await s.get(AppUser, account.owner_id)).discord_id == 7
        audit = await s.scalar(select(AuditLog))
        assert audit.action == "giftcode.login"
        # The token is a credential: never in the history.
        assert TOKEN not in str(audit.detail)


async def test_scanning_another_game_account_adds_it_beside_the_first(db):
    async with db() as s:
        await link_account(s, discord_id=7, username="gnar_.", account=ME, token=TOKEN)
    async with db() as s:
        _, added = await link_account(s, discord_id=7, username="gnar_.", account=ALT,
                                      token="alt-token-0000-1111-2222")
        assert added is True
    async with db() as s:
        assert [a.game_uid for a in await accounts_of(s, 7)] == [UID, ALT.uid]


async def test_scanning_the_same_account_again_renews_its_login(db):
    from datetime import UTC, datetime
    async with db() as s:
        await link_account(s, discord_id=7, username="gnar_.", account=ME, token="old-token-000000")
    async with db() as s:
        account = await s.scalar(select(GameAccount))
        account.login_failed_at = datetime.now(UTC)
        account.auto_redeem = False
        await s.commit()
    async with db() as s:
        _, added = await link_account(s, discord_id=7, username="gnar_.", account=ME, token=TOKEN)
        assert added is False
    async with db() as s:
        account = await s.scalar(select(GameAccount))
        assert (account.game_uuid, account.login_failed_at, account.auto_redeem) == (
            TOKEN, None, True)
        assert len(await accounts_of(s, 7)) == 1


async def test_one_game_account_belongs_to_one_discord_account(db):
    async with db() as s:
        await link_account(s, discord_id=8, username="someone", account=ME, token=TOKEN)
    async with db() as s:
        with pytest.raises(AccountTaken):
            await link_account(s, discord_id=7, username="gnar_.", account=ME, token=TOKEN)
    async with db() as s:
        assert await accounts_of(s, 7) == []


async def test_there_is_a_ceiling_on_accounts_per_person(db):
    async with db() as s:
        for n in range(gamelogin.MAX_ACCOUNTS):
            await link_account(s, discord_id=7, username="gnar_.",
                               account=Account(uid=f"10000000000000{n:02d}", name=f"alt {n}"),
                               token=TOKEN)
    async with db() as s:
        with pytest.raises(TooMany):
            await link_account(s, discord_id=7, username="gnar_.", account=ME, token=TOKEN)


async def test_people_remove_only_their_own_accounts(db):
    async with db() as s:
        await link_account(s, discord_id=7, username="gnar_.", account=ME, token=TOKEN)
        await link_account(s, discord_id=8, username="someone", account=ALT, token=TOKEN)
    async with db() as s:
        assert await remove_account(s, discord_id=7, game_uid=ALT.uid) is None
        assert await remove_account(s, discord_id=7, game_uid=UID) == "고추바사삭Goba"
    async with db() as s:
        assert [a.game_uid for a in await s.scalars(select(GameAccount))] == [ALT.uid]

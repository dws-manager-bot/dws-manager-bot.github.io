"""Reading gift codes off the two fan sites.

The fixtures are the sites' real pages, read on 2027-01-01 and trimmed: the
Telegram channel's last posts, and the data behind ATLANTIS's page for the codes
since 12-15 plus WELCOMEDWX, a permanent code added there in September.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from dwsbot import fancodes
from dwsbot.db import Base
from dwsbot.fancodes import FanWatch, parse_atlantis, parse_telegram
from dwsbot.models import GiftCode

FIXTURES = Path(__file__).parent / "fixtures" / "fancodes"
TELEGRAM = (FIXTURES / "telegram.html").read_text()
ATLANTIS = (FIXTURES / "atlantis.html").read_text()
NOW = datetime(2027, 1, 1, 7, 30, tzinfo=UTC)


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(type_, compiler, **kw):  # noqa: ARG001
    return "JSON"


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


def client(pages: dict[str, str | int | Exception]) -> httpx.AsyncClient:
    def handle(request: httpx.Request) -> httpx.Response:
        page = pages[request.url.host]
        if isinstance(page, Exception):
            raise page
        return httpx.Response(page) if isinstance(page, int) else httpx.Response(200, text=page)
    return httpx.AsyncClient(transport=httpx.MockTransport(handle))


def post(text: str, when: str = "2027-01-01T05:02:13+00:00") -> str:
    return (
        '<div class="tgme_widget_message_wrap js-widget_message_wrap">'
        f'<div class="tgme_widget_message_text js-message_text" dir="auto">{text}</div>'
        f'<time datetime="{when}" class="time">05:02</time></div>'
    )


def test_telegram_posts_are_read():
    listed = parse_telegram(TELEGRAM)
    assert listed[-1].code == "HAPPYNY2027"
    assert listed[-1].added == datetime(2027, 1, 1, 5, 2, 13, tzinfo=UTC)
    # Both of the channel's wordings: with markup, and on one line without.
    assert [i.code for i in listed].count("CHOCOLAT3") == 2


@pytest.mark.parametrize("text", [
    "New Gift Code Code: OLDCODE1 Status: EXPIRED",
    "New Gift Code Code: OLDCODE1 Status: INVALID",
    "Gift codes are checked daily. Status: VALID",
    "",
])
def test_telegram_posts_without_a_working_code_are_passed_over(text):
    assert parse_telegram(post(text)) == []


def test_atlantis_lists_only_the_codes_that_still_work():
    assert [i.code for i in parse_atlantis(ATLANTIS)] == [
        "HAPPYNY2027", "CHEERS31", "CHOCOLAT3", "2MERRYXMAS6", "YULETIDE", "WELCOMEDWX",
    ]
    assert "XMA5JOY" in ATLANTIS        # there, but expired


@pytest.mark.parametrize("parse", [parse_telegram, parse_atlantis])
@pytest.mark.parametrize("page", ["", "<html></html>", 'code:"ABCD",active:!0,created_at:"soon"'])
def test_an_odd_page_is_no_codes(parse, page):
    assert parse(page) == []


async def test_new_codes_are_stored_once_whichever_site_has_them(db):
    async with db() as s:
        s.add(GiftCode(code="CHEERS31", source="discord", note="#atlantis-gift-code"))
        await s.commit()
    watch = FanWatch()
    async with client({"t.me": TELEGRAM, "atlantisdws.com": ATLANTIS}) as c:
        added = await watch.poll(c, db, NOW)
        assert await watch.poll(c, db, NOW) == []
    async with db() as s:
        rows = {c.code: c for c in await s.scalars(select(GiftCode))}
    assert "HAPPYNY2027" in added and "YULETIDE" in added and "CHEERS31" not in added
    assert len(added) == len(set(added)) == len(rows) - 1
    assert rows["HAPPYNY2027"].note == "the Dark War Rewards Telegram"
    assert rows["YULETIDE"].note == "ATLANTIS's gift-codes page"
    assert rows["CHEERS31"].source == "discord"
    assert "WELCOMEDWX" not in rows     # months old
    assert rows["YULETIDE"].source == fancodes.SOURCE
    assert len(fancodes.SOURCE) <= GiftCode.source.type.length


async def test_a_deleted_code_does_not_come_straight_back(db):
    watch = FanWatch()
    async with client({"t.me": TELEGRAM, "atlantisdws.com": ATLANTIS}) as c:
        await watch.poll(c, db, NOW)
        async with db() as s:
            await s.delete(await s.scalar(select(GiftCode).where(GiftCode.code == "HAPPYNY2027")))
            await s.commit()
        assert await watch.poll(c, db, NOW) == []


@pytest.mark.parametrize("broken", [503, "<html>new design</html>", httpx.ConnectError("down")])
async def test_one_site_down_leaves_the_other_working_and_is_said_once(db, caplog, broken):
    watch = FanWatch()
    with caplog.at_level(logging.INFO):
        async with client({"t.me": broken, "atlantisdws.com": ATLANTIS}) as c:
            assert "HAPPYNY2027" in await watch.poll(c, db, NOW)
            await watch.poll(c, db, NOW)
        assert caplog.text.count("cannot read gift codes from https://t.me") == 1
        async with client({"t.me": TELEGRAM, "atlantisdws.com": ATLANTIS}) as c:
            await watch.poll(c, db, NOW)
    assert "reading gift codes from https://t.me/s/darkwarrewards again" in caplog.text


async def test_a_failed_save_is_tried_again(db, monkeypatch):
    watch = FanWatch()

    async def fails(*a, **kw):
        raise RuntimeError("database is down")

    async with client({"t.me": TELEGRAM, "atlantisdws.com": ATLANTIS}) as c:
        with monkeypatch.context() as m:
            m.setattr(fancodes, "ingest", fails)
            with pytest.raises(RuntimeError):
                await watch.poll(c, db, NOW)
        assert "HAPPYNY2027" in await watch.poll(c, db, NOW)


@pytest.mark.parametrize("found", [["HAPPYNY2027"], [], RuntimeError("database is down")])
async def test_the_cog_starts_a_redeem_run_only_for_new_codes(monkeypatch, caplog, found):
    from dwsbot.discord_bot.cogs import giftcodes as cog_module

    runs: list[bool] = []

    class Watch:
        async def poll(self, client, maker, now):  # noqa: ARG002
            if isinstance(found, Exception):
                raise found
            return found

    monkeypatch.setattr(cog_module.giftcodes, "request_run", lambda: runs.append(True))
    monkeypatch.setattr(cog_module, "get_sessionmaker", lambda: None)
    cog = cog_module.GiftCodes.__new__(cog_module.GiftCodes)
    cog.fan_watch = Watch()
    with caplog.at_level(logging.ERROR):
        await cog.fans.coro(cog)
    assert runs == ([True] if found == ["HAPPYNY2027"] else [])
    assert ("fan sites failed" in caplog.text) == isinstance(found, Exception)

"""Reading gift codes out of the followed announcement channels.

The samples are the real posts, as the bot read them on 2026-12-04: the
official server's #all-gift-code and ATLANTIS's #gift-codes, both followed
into the dws-gift-code server.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from dwsbot.db import Base
from dwsbot.giftwatch import extract_codes, ingest, is_recent
from dwsbot.models import GiftCode


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(type_, compiler, **kw):  # noqa: ARG001
    return "JSON"


OFFICIAL = """# **🎉 Tuesday Bonus**

@Rex's Companion

December is here! ❄️

🎁 **Gift Code:** `ITSDECEMBER`

[How to redeem your Gift Code]
- Visit the [Official Dawn Badges Store](https://darkwar-survival.com/#/en/order)
- Log in at the top right hand corner
- Click on the menu icon (☰)
- Click on "Official Mall"
- Scroll down to the Gift Center and enter the Code
"""

ATLANTIS = """## 🎁  NEW GIFT CODE! 🎁


## `FROST2`

Redeem it at https://atlantisdws.com/gift-codes

> 🎁 AtlantisPlus members gets automatic redemptions!

**Claim your rewards today with AtlantisHub!** 🎉

@everyone"""

# Before November, ATLANTIS wrote the code in bold rather than as code.
ATLANTIS_OLD = """## 🎃 NEW GIFT CODE! 🎁


**BOOBOO28**

Redeem it at https://atlantisdws.com/gift-codes

**Claim your rewards today with AtlantisHub!** 🎉"""


@pytest.mark.parametrize(
    ("text", "codes"),
    [
        (OFFICIAL, ["ITSDECEMBER"]),
        (ATLANTIS, ["FROST2"]),
        (ATLANTIS_OLD, ["BOOBOO28"]),
        ("> **WEBINVITEEVENT**\n\nRedeem it at https://atlantisdws.com/gift-codes",
         ["WEBINVITEEVENT"]),
        # Headings, bold phrases and the instructions are not codes.
        ("# **Happy Halloween!**\n**Gift Code:** soon\nClick on \"Official Mall\"", []),
        ("", []),
        # Lower case is a word someone styled, not a code the game hands out.
        ("`hello` and **world**", []),
        # One post, two codes, one repeated: each once, in order.
        ("`AAA111` then **BBB222** and `AAA111` again", ["AAA111", "BBB222"]),
    ],
)
def test_codes_are_read_from_how_each_channel_writes_them(text, codes):
    assert extract_codes(text) == codes


def test_only_recent_posts_are_caught_up_on():
    now = datetime(2026, 12, 4, tzinfo=UTC)
    assert is_recent(now - timedelta(days=3), now)
    assert not is_recent(now - timedelta(days=30), now)


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def stored(db):
    async with db() as s:
        codes = await s.scalars(select(GiftCode).order_by(GiftCode.id))
        return [(c.code, c.source, c.note) for c in codes]


async def test_new_codes_are_stored_once_whoever_posts_them(db):
    assert await ingest(db, ["ITSDECEMBER"], "official-gift-code") == ["ITSDECEMBER"]
    # ATLANTIS reposts the official code, in another case for good measure.
    assert await ingest(db, ["itsdecember", "FROST2"], "atlantis-gift-code") == ["FROST2"]
    assert await stored(db) == [
        ("ITSDECEMBER", "discord", "#official-gift-code"),
        ("FROST2", "discord", "#atlantis-gift-code"),
    ]


async def test_a_code_typed_in_by_hand_is_not_added_again(db):
    async with db() as s:
        s.add(GiftCode(code="CROW21", source="manual"))
        await s.commit()
    assert await ingest(db, ["CROW21"], "official-gift-code") == []
    assert await stored(db) == [("CROW21", "manual", None)]


def test_a_code_inside_an_embed_is_read_too():
    from types import SimpleNamespace

    from dwsbot.discord_bot.cogs.giftcodes import post_text

    # The official PUMPKIN7 post came as an embed with no message text.
    embed = SimpleNamespace(title=None, description="🎁 **Gift Code:** `PUMPKIN7`",
                            fields=[SimpleNamespace(value="**EXTRA9**")])
    message = SimpleNamespace(content="", embeds=[embed])
    assert extract_codes(post_text(message)) == ["PUMPKIN7", "EXTRA9"]


def test_the_allow_list_and_channels_come_from_plain_comma_lists(monkeypatch):
    from dwsbot.config import Settings

    monkeypatch.setenv("GIFT_LOGIN_DISCORD_IDS", "307004256588791808")
    monkeypatch.setenv("GIFT_CODE_CHANNEL_IDS", "1561054772528807977, 1561054741008617614")
    s = Settings()
    assert s.gift_login_discord_ids == [307004256588791808]
    assert s.gift_code_channel_ids == [1561054772528807977, 1561054741008617614]


def test_nobody_may_log_in_and_nothing_is_watched_unless_configured(monkeypatch):
    from dwsbot.config import Settings

    monkeypatch.delenv("GIFT_LOGIN_DISCORD_IDS", raising=False)
    monkeypatch.delenv("GIFT_CODE_CHANNEL_IDS", raising=False)
    s = Settings(_env_file=None)
    assert (s.gift_login_discord_ids, s.gift_code_channel_ids) == ([], [])

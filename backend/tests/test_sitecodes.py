"""Reading gift codes out of the game website's news.

The fixtures are the site's real answers, read on 2026-12-20: the news list
(trimmed to its newest eight posts, plus an October code post and an April
notice whose title is close to a code post's), two English code posts, the
Korean copy of the newest and an ordinary update notice.
"""
from __future__ import annotations

import json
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

from dwsbot import sitecodes
from dwsbot.db import Base
from dwsbot.models import GiftCode
from dwsbot.sitecodes import SiteWatch, extract_code, is_code_post, parse_list, poll_minutes

FIXTURES = Path(__file__).parent / "fixtures" / "sitecodes"
NEWEST = "78f5ecf158a3dcf94927e90ea476e008"     # WEBADVENTCALENDAR, 12-19
OLDER = "2f631b7e3b01722b9d8b88f85ed874da"      # TOPUPBENEFITS, 12-12
NOTICE = "710ff72662e09f4b75a233f7b0059c6e"     # December 18 Update Notice
# The day after the newest code post: 12-19 and 12-12 are within 14 days,
# 12-05 (WEBSURPRISEII) just outside.
NOW = datetime(2026, 12, 20, 2, 0, tzinfo=UTC)


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(type_, compiler, **kw):  # noqa: ARG001
    return "JSON"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


# ------------------------------------------------------------- extraction

@pytest.mark.parametrize(
    ("fixture", "code"),
    [
        ("post-code.json", "WEBADVENTCALENDAR"),     # with a trailing space on the line
        ("post-code-older.json", "TOPUPBENEFITS"),
        ("post-code-ko.json", "WEBADVENTCALENDAR"),  # 교환 코드: …
        ("post-notice.json", None),
    ],
)
def test_the_code_is_read_from_real_posts(fixture, code):
    assert extract_code(load(fixture)["content"]) == code


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("<p>Redemption Code:</p><p><b>WEBCOUPON</b></p>", "WEBCOUPON"),
        ("REDEMPTION CODE：WEBSATURDAY", "WEBSATURDAY"),     # full-width colon
        ("redemption code:&nbsp;WEBCHOICE<br>Valid Period", "WEBCHOICE"),
        # The quantity line is not a code, and nor is a word in lower case.
        ("Redemption Code QTY: 30,000", None),
        ("Redemption Code: coming soon", None),
        ("", None),
        (None, None),
    ],
)
def test_the_code_survives_markup_and_spacing(text, code):
    assert extract_code(text) == code


def test_titles_are_read_without_the_games_color_tags():
    posts = parse_list(load("list.json"))
    assert len(posts) == 10
    assert posts[1].title == "December 18 Update Notice"
    assert posts[0].posted == datetime(2026, 12, 19, 7, 45, tzinfo=UTC)
    assert [p.title for p in posts if is_code_post(p.title)] == [
        "Official Website Exclusive Redemption Code"
    ] * 5
    assert not is_code_post("Official Website Exclusive Perks!")
    assert is_code_post("공식 홈페이지 전용 교환 코드")


@pytest.mark.parametrize("body", [None, [], {}, {"latest_content": "x"}, "<html>"])
def test_an_odd_list_answer_is_no_posts(body):
    assert parse_list(body) == []


# --------------------------------------------------------------- schedule

@pytest.mark.parametrize(
    ("utc", "minutes"),
    [
        (datetime(2026, 12, 18, 12, 0, tzinfo=UTC), 15),   # Friday 10:00 ST
        (datetime(2026, 12, 19, 23, 0, tzinfo=UTC), 15),   # Saturday 21:00 ST
        # Sunday 01:00 UTC is still Saturday 23:00 ST.
        (datetime(2026, 12, 20, 1, 0, tzinfo=UTC), 15),
        (datetime(2026, 12, 20, 2, 0, tzinfo=UTC), 60),    # Sunday 00:00 ST
        # Friday 01:00 UTC is Thursday 23:00 ST.
        (datetime(2026, 12, 18, 1, 0, tzinfo=UTC), 60),
        (datetime(2026, 12, 16, 12, 0, tzinfo=UTC), 60),   # Wednesday
    ],
)
def test_polling_is_every_15_minutes_on_friday_and_saturday_server_time(utc, minutes):
    assert poll_minutes(utc) == minutes


# ---------------------------------------------------------------- polling

class FakeSite:
    """The site's two endpoints, answered from the fixtures."""

    def __init__(self, bodies: dict[str, dict] | None = None) -> None:
        self.bodies = bodies if bodies is not None else {
            NEWEST: load("post-code.json"),
            OLDER: load("post-code-older.json"),
        }
        self.opened: list[str] = []
        self.lists = 0
        self.fail_list = False

    def handle(self, request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["lang"] == "en"
        if request.url.path == "/getsite_new.php":
            self.lists += 1
            if self.fail_list:
                return httpx.Response(502)
            return httpx.Response(200, json=load("list.json"))
        assert request.url.path == "/getsite.php"
        self.opened.append(payload["id"])
        if payload["id"] not in self.bodies:
            return httpx.Response(500)
        return httpx.Response(200, json=self.bodies[payload["id"]])

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handle))


async def test_only_recent_code_posts_are_opened_and_each_only_once():
    site, watch = FakeSite(), SiteWatch()
    async with site.client() as client:
        assert await watch.new_codes(client, NOW) == ["TOPUPBENEFITS", "WEBADVENTCALENDAR"]
        # The notices, the October code post and the 12-05 one are never opened.
        assert site.opened == [OLDER, NEWEST]
        assert NOTICE in watch.read

        assert await watch.new_codes(client, NOW) == []
    assert site.opened == [OLDER, NEWEST]
    assert site.lists == 2


async def test_a_post_that_failed_to_open_is_tried_again():
    site, watch = FakeSite(bodies={OLDER: load("post-code-older.json")}), SiteWatch()
    async with site.client() as client:
        assert await watch.new_codes(client, NOW) == ["TOPUPBENEFITS"]
        site.bodies[NEWEST] = load("post-code.json")
        assert await watch.new_codes(client, NOW) == ["WEBADVENTCALENDAR"]
    assert site.opened == [OLDER, NEWEST, NEWEST]


async def test_a_failed_list_is_logged_not_raised(caplog):
    site, watch = FakeSite(), SiteWatch()
    site.fail_list = True
    async with site.client() as client:
        with caplog.at_level(logging.WARNING, logger="dwsbot.sitecodes"):
            assert await watch.new_codes(client, NOW) == []
    assert "news list" in caplog.text
    assert watch.read == set()


async def test_a_code_post_without_a_code_is_warned_about_once(caplog):
    reworded = {**load("post-code.json"), "content": "This week's code: WEBADVENTCALENDAR"}
    site = FakeSite(bodies={NEWEST: reworded, OLDER: load("post-code-older.json")})
    watch = SiteWatch()
    async with site.client() as client:
        with caplog.at_level(logging.WARNING, logger="dwsbot.sitecodes"):
            assert await watch.new_codes(client, NOW) == ["TOPUPBENEFITS"]
            assert await watch.new_codes(client, NOW) == []
    warnings = [r for r in caplog.records if NEWEST in r.getMessage()]
    assert len(warnings) == 1
    assert warnings[0].levelno == logging.WARNING
    assert "no code was found" in warnings[0].getMessage()


# ------------------------------------------------------------ registering

@pytest_asyncio.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def test_new_codes_are_stored_as_from_the_official_site(db):
    async with db() as s:
        # Already seen on Discord: not added again, and its source is left alone.
        s.add(GiftCode(code="TOPUPBENEFITS", source="discord", note="#official-gift-code"))
        await s.commit()

    site, watch = FakeSite(), SiteWatch()
    async with site.client() as client:
        assert await watch.poll(client, db, NOW) == ["WEBADVENTCALENDAR"]
        assert await watch.poll(client, db, NOW) == []

    async with db() as s:
        rows = (await s.scalars(select(GiftCode).order_by(GiftCode.id))).all()
    assert [(c.code, c.source, c.note) for c in rows] == [
        ("TOPUPBENEFITS", "discord", "#official-gift-code"),
        ("WEBADVENTCALENDAR", sitecodes.SOURCE, sitecodes.NOTE),
    ]
    assert sitecodes.SOURCE == "official site"
    assert len(sitecodes.SOURCE) <= GiftCode.source.type.length


async def test_the_cog_hands_new_codes_to_the_redeemer(monkeypatch):
    """The bot's loop stores what the watch found and starts a redeem run."""
    from dwsbot.discord_bot.cogs import giftcodes as cog_module

    runs: list[bool] = []
    intervals: list[int] = []

    class Watch:
        async def poll(self, client, maker, now):  # noqa: ARG002
            return ["WEBADVENTCALENDAR"]

    monkeypatch.setattr(cog_module.giftcodes, "request_run", lambda: runs.append(True))
    monkeypatch.setattr(cog_module, "get_sessionmaker", lambda: None)

    cog = cog_module.GiftCodes.__new__(cog_module.GiftCodes)
    cog.site_watch = Watch()
    loop = cog.site     # the copy bound to this cog, which the body itself reaches
    monkeypatch.setattr(loop, "change_interval", lambda minutes: intervals.append(minutes))
    await loop.coro(cog)
    assert runs == [True]
    assert intervals and intervals[0] in (15, 60)


async def test_a_broken_poll_does_not_end_the_loop(monkeypatch, caplog):
    from dwsbot.discord_bot.cogs import giftcodes as cog_module

    class Watch:
        async def poll(self, client, maker, now):  # noqa: ARG002
            raise RuntimeError("database is down")

    monkeypatch.setattr(cog_module, "get_sessionmaker", lambda: None)
    monkeypatch.setattr(cog_module.giftcodes, "request_run", lambda: pytest.fail("no run"))
    cog = cog_module.GiftCodes.__new__(cog_module.GiftCodes)
    cog.site_watch = Watch()
    loop = cog.site
    monkeypatch.setattr(loop, "change_interval", lambda minutes: None)
    with caplog.at_level(logging.ERROR):
        await loop.coro(cog)
    assert "official site failed" in caplog.text

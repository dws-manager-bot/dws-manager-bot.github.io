"""Event names in the members' languages.

An admin types the translations on the Events form; the members' Events page
shows the one for the reader's language, and English (`name`) where there is
none. The rules are input rules, so they sit on EventCreate: a stored row is
read back whatever the language list says by then.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from dwsbot.api.deps import current_user, get_session, require_admin
from dwsbot.api.routers import events
from dwsbot.db import Base
from dwsbot.schemas import EVENT_NAME_LANGUAGES, EventCreate, EventOut, MeOut


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(type_, compiler, **kw):  # noqa: ARG001
    return "JSON"


ADMIN = MeOut(discord_id=1, username="Admin", is_admin=True)

DAILY = {
    "key": "core-embers",
    "name": "Core Embers",
    "schedule_type": "weekly",
    "weekdays": [0, 1, 2, 3, 4, 5, 6],
    "start_time": "12:00",
    "duration_minutes": 30,
    "timezone": "Etc/GMT+2",
}


def make(**over):
    return EventCreate(**{**DAILY, **over})


# ---------------------------------------------------------------- the schema

def test_the_fifteen_languages_other_than_english():
    assert len(EVENT_NAME_LANGUAGES) == 15
    assert "en" not in EVENT_NAME_LANGUAGES
    assert {"ko", "ar", "zh-Hans", "zh-Hant", "ru"} <= EVENT_NAME_LANGUAGES


def test_names_are_trimmed_and_blanks_mean_english():
    ev = make(name_i18n={"ko": "  코어 엠버  ", "ja": "", "ar": "   ", "de": None})
    assert ev.name_i18n == {"ko": "코어 엠버"}


@pytest.mark.parametrize("empty", [None, {}, {"ko": ""}, {"ko": "  ", "ja": None}])
def test_nothing_given_is_null(empty):
    assert make(name_i18n=empty).name_i18n is None


@pytest.mark.parametrize("lang", ["en", "kr", "zh", "ZH-HANT", "pt-BR"])
def test_an_unknown_language_is_refused(lang):
    with pytest.raises(ValidationError, match="no language"):
        make(name_i18n={lang: "x"})


def test_a_name_is_capped_like_the_english_one():
    assert make(name_i18n={"ko": "가" * 120}).name_i18n == {"ko": "가" * 120}
    # Trimmed first, so surrounding spaces do not count.
    assert make(name_i18n={"ko": f"  {'가' * 120}  "}).name_i18n == {"ko": "가" * 120}
    with pytest.raises(ValidationError, match="longer than 120"):
        make(name_i18n={"ko": "가" * 121})


def test_a_name_must_be_text():
    with pytest.raises(ValidationError):
        make(name_i18n={"ko": 5})


def test_a_stored_row_reads_back_whatever_it_holds():
    # The read model has no input rules: a language dropped from the site later
    # must not turn every read of an old row into a 500.
    out = EventOut(id=1, **DAILY, name_i18n={"xx": "old"})
    assert out.name_i18n == {"xx": "old"}


# ------------------------------------------------------------------- the API

@pytest_asyncio.fixture
async def client():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    app = FastAPI()
    app.include_router(events.router)

    async def _session():
        async with maker() as s:
            yield s

    async def _admin():
        return ADMIN

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[current_user] = _admin
    app.dependency_overrides[require_admin] = _admin
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c
    await engine.dispose()


NAMES = {"ko": "코어 엠버", "ar": "جمرات النواة", "zh-Hant": "核心餘燼"}


async def test_translations_are_stored_and_handed_back(client):
    r = await client.post("/events", json={**DAILY, "name_i18n": {**NAMES, "ja": " "}})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["name"] == "Core Embers"
    assert body["name_i18n"] == NAMES

    r = await client.get("/events")
    assert r.json()[0]["name_i18n"] == NAMES


async def test_members_get_them_with_what_is_on(client):
    r = await client.post("/events", json={**DAILY, "name_i18n": NAMES})
    assert r.status_code == 201, r.text
    start = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    r = await client.get("/events/upcoming", params={"days": 3, "start": start})
    assert r.status_code == 200, r.text
    items = r.json()
    assert items, "a daily event has runs in three days"
    assert all(item["name"] == "Core Embers" for item in items)
    assert all(item["name_i18n"] == NAMES for item in items)


async def test_an_event_without_translations_hands_back_null(client):
    r = await client.post("/events", json=DAILY)
    assert r.status_code == 201, r.text
    assert r.json()["name_i18n"] is None
    r = await client.get("/events/upcoming", params={"days": 2})
    assert all(item["name_i18n"] is None for item in r.json())


async def test_an_unknown_language_is_a_422(client):
    r = await client.post("/events", json={**DAILY, "name_i18n": {"en": "Core Embers"}})
    assert r.status_code == 422
    assert "no language en" in r.text


async def test_an_edit_without_the_field_keeps_them_and_null_clears(client):
    r = await client.post("/events", json={**DAILY, "name_i18n": NAMES})
    event_id = r.json()["id"]

    # A page from before translations sends no name_i18n: nothing is lost.
    r = await client.put(f"/events/{event_id}", json={**DAILY, "duration_minutes": 45})
    assert r.status_code == 200, r.text
    assert r.json()["duration_minutes"] == 45
    assert r.json()["name_i18n"] == NAMES

    r = await client.put(f"/events/{event_id}", json={**DAILY, "name_i18n": {"ko": "엠버"}})
    assert r.json()["name_i18n"] == {"ko": "엠버"}

    r = await client.put(f"/events/{event_id}", json={**DAILY, "name_i18n": None})
    assert r.json()["name_i18n"] is None

    r = await client.put(f"/events/{event_id}", json={**DAILY, "name_i18n": {"ko": "엠버"}})
    r = await client.put(f"/events/{event_id}", json={**DAILY, "name_i18n": {"ko": ""}})
    assert r.json()["name_i18n"] is None


async def test_the_preview_takes_a_form_with_translations(client):
    r = await client.post("/events/preview", json={**DAILY, "name_i18n": NAMES})
    assert r.status_code == 200, r.text
    assert len(r.json()) == 10

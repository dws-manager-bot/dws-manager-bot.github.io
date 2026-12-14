"""The members' Events page: the admins' calendar, read-only.

What a member sees must be what will actually happen, so it comes through
resolve_occurrences like everything else, and an event already under way is
still listed until it ends.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from dwsbot.occurrences import happening

SEOUL = ZoneInfo("Asia/Seoul")
UTC = ZoneInfo("UTC")


class FakeSession:
    def __init__(self, rows=()):
        self._rows = list(rows)

    async def scalars(self, _stmt):
        return SimpleNamespace(all=lambda: self._rows)


def frankenstein(**over):
    """Every 3 days at 22:00 KST from 5 Sep 2026, an hour long."""
    base = dict(
        id=1, enabled=True, schedule_type="rotation", weekdays=None, rotation_days=3,
        reference_date=datetime(2026, 9, 5, tzinfo=SEOUL), fixed_dates=None,
        start_time="22:00", timezone="Asia/Seoul", duration_minutes=60, name_i18n=None,
    )
    base.update(over)
    return SimpleNamespace(**base)


def skip(original):
    return SimpleNamespace(
        id=1, original_starts_at=original.astimezone(UTC), starts_at=original.astimezone(UTC),
        cancelled=True, override_note=None,
    )


async def test_lists_every_date_inside_the_window():
    now = datetime(2026, 9, 4, 12, 0, tzinfo=SEOUL)
    got = await happening(FakeSession(), frankenstein(), now=now, until=now + timedelta(days=7))
    assert [o.starts_at for o in got] == [
        datetime(2026, 9, 5, 22, 0, tzinfo=SEOUL),
        datetime(2026, 9, 8, 22, 0, tzinfo=SEOUL),
    ]


async def test_an_event_under_way_is_still_on():
    now = datetime(2026, 9, 5, 22, 30, tzinfo=SEOUL)     # half an hour in
    got = await happening(FakeSession(), frankenstein(), now=now, until=now + timedelta(days=1))
    assert [o.starts_at for o in got] == [datetime(2026, 9, 5, 22, 0, tzinfo=SEOUL)]


async def test_one_that_has_ended_is_gone():
    now = datetime(2026, 9, 5, 23, 0, tzinfo=SEOUL)      # the hour is up
    got = await happening(FakeSession(), frankenstein(), now=now, until=now + timedelta(days=1))
    assert got == []


async def test_a_skipped_date_is_not_shown():
    now = datetime(2026, 9, 4, 12, 0, tzinfo=SEOUL)
    got = await happening(
        FakeSession([skip(datetime(2026, 9, 5, 22, 0, tzinfo=SEOUL))]),
        frankenstein(), now=now, until=now + timedelta(days=7),
    )
    assert [o.starts_at for o in got] == [datetime(2026, 9, 8, 22, 0, tzinfo=SEOUL)]


async def test_a_long_window_keeps_a_frequent_event_whole():
    """A daily event over 31 days is 31 dates, not the first handful."""
    daily = frankenstein(rotation_days=1)
    now = datetime(2026, 9, 4, 12, 0, tzinfo=SEOUL)
    got = await happening(FakeSession(), daily, now=now, until=now + timedelta(days=31))
    assert len(got) == 31


# ------------------------------------------------- a window that opens in the past
#
# The calendar asks for a whole month grid, whose first days are usually over.
# The same rules hold there: a moved date shows where it went, a skipped one is
# gone, and the rotation keeps its own days.


def moved(original, to, note=None):
    return SimpleNamespace(
        id=2, original_starts_at=original.astimezone(UTC), starts_at=to.astimezone(UTC),
        cancelled=False, override_note=note,
    )


async def test_a_past_window_applies_moves_and_skips():
    start = datetime(2026, 9, 1, 0, 0, tzinfo=SEOUL)
    got = await happening(
        FakeSession([
            skip(datetime(2026, 9, 8, 22, 0, tzinfo=SEOUL)),
            moved(datetime(2026, 9, 11, 22, 0, tzinfo=SEOUL),
                  datetime(2026, 9, 12, 21, 0, tzinfo=SEOUL), note="SvS"),
        ]),
        frankenstein(), now=start, until=start + timedelta(days=14),
    )
    assert [(o.starts_at, o.moved, o.note) for o in got] == [
        (datetime(2026, 9, 2, 22, 0, tzinfo=SEOUL), False, None),
        (datetime(2026, 9, 5, 22, 0, tzinfo=SEOUL), False, None),
        (datetime(2026, 9, 12, 21, 0, tzinfo=SEOUL), True, "SvS"),
        (datetime(2026, 9, 14, 22, 0, tzinfo=SEOUL), False, None),
    ]


async def test_a_date_moved_into_a_past_window_from_before_it_is_kept():
    """Pushed from the 5th to the 7th: a window opening on the 6th still has it."""
    start = datetime(2026, 9, 6, 0, 0, tzinfo=SEOUL)
    got = await happening(
        FakeSession([moved(datetime(2026, 9, 5, 22, 0, tzinfo=SEOUL),
                           datetime(2026, 9, 7, 20, 0, tzinfo=SEOUL))]),
        frankenstein(), now=start, until=start + timedelta(days=3),
    )
    assert [o.starts_at for o in got] == [
        datetime(2026, 9, 7, 20, 0, tzinfo=SEOUL),
        datetime(2026, 9, 8, 22, 0, tzinfo=SEOUL),
    ]


# ------------------------------------------------------------- GET /events/upcoming
#
# Moves and skips are held to above, on happening(): SQLite hands datetimes back
# without their zone, which the override rows cannot be compared through.

import pytest_asyncio  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy.dialects.postgresql import JSONB  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.ext.compiler import compiles  # noqa: E402

from dwsbot.api.deps import current_user, get_session, require_admin  # noqa: E402
from dwsbot.api.routers import events  # noqa: E402
from dwsbot.db import Base  # noqa: E402
from dwsbot.schemas import MeOut  # noqa: E402


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(type_, compiler, **kw):  # noqa: ARG001
    return "JSON"


ADMIN = MeOut(discord_id=1, username="Admin", is_admin=True)

# Temple Strife as the alliance has it: fixed Saturdays, 12:00 ST (14:00 UTC), 2 h.
TEMPLE = {
    "key": "temple-strife",
    "name": "Temple Strife",
    "schedule_type": "fixed",
    "fixed_dates": ["2026-11-28", "2026-12-05", "2026-12-19"],
    "start_time": "12:00",
    "duration_minutes": 120,
    "timezone": "Etc/GMT+2",
}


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


async def _starts(client, **params):
    """The instants listed, in UTC: the API writes them in the event's own zone."""
    r = await client.get("/events/upcoming", params=params)
    assert r.status_code == 200, r.text
    return [
        datetime.fromisoformat(u["starts_at"]).astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")
        for u in r.json()
    ]


async def test_start_lists_dates_already_over(client):
    assert (await client.post("/events", json=TEMPLE)).status_code == 201
    got = await _starts(client, start="2026-11-23T15:00:00Z", days=62)
    assert got == ["2026-11-28T14:00Z", "2026-12-05T14:00Z", "2026-12-19T14:00Z"]


async def test_start_without_an_offset_is_utc(client):
    assert (await client.post("/events", json=TEMPLE)).status_code == 201
    # 12:00 ST is 14:00 UTC; a two-hour run is over at 16:00 UTC.
    assert await _starts(client, start="2026-12-05T15:59", days=1) == ["2026-12-05T14:00Z"]
    assert await _starts(client, start="2026-12-05T16:00", days=1) == []
    # A bare date is midnight UTC.
    assert await _starts(client, start="2026-12-05", days=1) == ["2026-12-05T14:00Z"]


async def test_days_reach_a_six_week_grid_and_no_further(client):
    assert (await client.get("/events/upcoming", params={"days": 62})).status_code == 200
    assert (await client.get("/events/upcoming", params={"days": 63})).status_code == 422
    assert (await client.get("/events/upcoming", params={"start": "soon"})).status_code == 422


async def test_without_start_nothing_over_is_listed(client):
    daily = {**TEMPLE, "key": "daily", "schedule_type": "rotation", "fixed_dates": None,
             "rotation_days": 1, "reference_date": "2026-01-01T02:00:00Z"}
    assert (await client.post("/events", json=daily)).status_code == 201
    before = datetime.now(UTC)
    r = await client.get("/events/upcoming", params={"days": 3})
    starts = [datetime.fromisoformat(u["starts_at"]) for u in r.json()]
    assert len(starts) in (3, 4)
    assert all(s + timedelta(minutes=120) > before for s in starts)


async def test_each_event_gets_the_same_color_slot_whatever_the_window():
    """The slot is the event's place among the enabled events in id order, not
    among the ones a window happens to hold, so it cannot shift as a member
    pages through months."""
    from dwsbot.api.routers.events import upcoming

    class Session:
        def __init__(self, defs):
            self.calls = 0
            self.defs = defs

        async def scalars(self, _stmt):
            self.calls += 1
            rows = self.defs if self.calls == 1 else []      # then: no moves or skips
            return SimpleNamespace(all=lambda: rows)

    defs = [frankenstein(id=1, key="f1", name="F1"), frankenstein(id=10, key="f2", name="F2", start_time="23:00")]
    got = await upcoming(Session(defs), None, days=3, start=datetime(2026, 9, 5, tzinfo=UTC))
    assert {(u.key, u.color) for u in got} == {("f1", 0), ("f2", 1)}

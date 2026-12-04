"""Gift codes: reading the site's answers, the redeemer's bookkeeping, and the API.

Runs on SQLite, like the players tests. The site itself is a scripted stand-in:
what matters is what the redeemer does with each answer, above all that it never
calls twice for a pair that is finished.
"""
from __future__ import annotations

from datetime import UTC, datetime

import pytest
import pytest_asyncio
from fastapi import FastAPI, HTTPException, status
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from dwsbot import giftcodes
from dwsbot.api.deps import current_user, get_session, require_admin
from dwsbot.api.routers import giftcodes as router
from dwsbot.db import Base
from dwsbot.giftcodes import MAX_ATTEMPTS, Outcome, interpret, run
from dwsbot.models import AppUser, AuditLog, GameAccount, GiftCode, GiftCodeRedemption
from dwsbot.schemas import MeOut


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(type_, compiler, **kw):  # noqa: ARG001
    return "JSON"


ADMIN = MeOut(discord_id=1, username="Admin", is_admin=True)
MEMBER = MeOut(discord_id=2, username="Member", is_admin=False)
UID_A, UID_B = "1000000000000001", "1000000000000002"
TOKEN = "00000000-aaaa-4bbb-8ccc-000000000001"


# ---------------------------------------------------------------- the answers

@pytest.mark.parametrize(
    ("body", "outcome"),
    [
        ({"errorCode": "ok", "message": "ok"}, Outcome.OK),
        ({"errorCode": "E004", "message": "gift code not exist"}, Outcome.NOT_FOUND),
        ({"errorCode": "E005", "message": "code expired"}, Outcome.EXPIRED),
        ({"errorCode": "E006", "message": "code already exchanged"}, Outcome.ALREADY),
        ({"errorCode": "E007", "message": "count limit"}, Outcome.EXHAUSTED),
        ({"errorCode": "E009", "message": "in cd"}, Outcome.COOLDOWN),
        ({"errorCode": "E001", "message": "boom"}, Outcome.ERROR),
        ({"errorCode": "E999", "message": "never seen"}, Outcome.ERROR),
        ({"code": 10006, "message": "system fail"}, Outcome.LOGIN),
        ("<html>", Outcome.ERROR),
        (None, Outcome.ERROR),
    ],
)
def test_interpret(body, outcome):
    assert interpret(body)[0] is outcome


def test_an_unrecognised_answer_keeps_what_the_site_said():
    assert interpret({"errorCode": "E999", "message": "never seen"})[1] == "never seen"


# ------------------------------------------------------------------- fixtures

@pytest_asyncio.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def add_user(db, discord_id, uid=UID_A, *, token=TOKEN, auto=True, name="Goba"):
    """A Discord account, and a game account it owns unless `uid` is None.

    Returns the game account's id.
    """
    async with db() as s:
        owner = await s.scalar(select(AppUser).where(AppUser.discord_id == discord_id))
        if owner is None:
            owner = AppUser(discord_id=discord_id, username=name)
            s.add(owner)
            await s.flush()
        if uid is None:
            await s.commit()
            return None
        a = GameAccount(owner_id=owner.id, game_uid=uid, name=name, game_uuid=token,
                        auto_redeem=auto)
        s.add(a)
        await s.commit()
        return a.id


async def add_code(db, code, **extra):
    async with db() as s:
        c = GiftCode(code=code, **extra)
        s.add(c)
        await s.commit()
        return c.id


class Site:
    """A stand-in for the gift-code site: answers from a script, remembers the calls."""

    def __init__(self, script):
        self.script = {k: list(v) for k, v in script.items()}
        self.calls = []

    async def __call__(self, uid, uuid, code):
        self.calls.append((uid, code))
        queue = self.script[(uid, code)] if (uid, code) in self.script else self.script[code]
        outcome, message = queue.pop(0) if len(queue) > 1 else queue[0]
        return outcome, message


async def _no_sleep(_):
    return None


async def go(db, site):
    return await run(db, site, cooldown=0, sleep=_no_sleep)


async def rows(db):
    async with db() as s:
        return list(await s.scalars(select(GiftCodeRedemption)))


# ---------------------------------------------------------------- the redeemer

async def test_a_finished_pair_is_never_called_again(db):
    await add_user(db, 10)
    await add_code(db, "ZOM8IE")
    site = Site({"ZOM8IE": [(Outcome.OK, "ok")]})

    assert await go(db, site) == {"ok": 1}
    assert await go(db, site) == {}
    assert len(site.calls) == 1
    assert [r.state for r in await rows(db)] == ["redeemed"]


async def test_having_it_already_is_final_too(db):
    await add_user(db, 10)
    await add_code(db, "DWDC12LS")
    site = Site({"DWDC12LS": [(Outcome.ALREADY, "code already exchanged")]})

    await go(db, site)
    await go(db, site)
    assert len(site.calls) == 1
    assert (await rows(db))[0].state == "already"


async def test_newest_code_goes_first(db):
    await add_user(db, 10)
    await add_code(db, "OLDER1")
    await add_code(db, "NEWER2")
    site = Site({"OLDER1": [(Outcome.OK, "ok")], "NEWER2": [(Outcome.OK, "ok")]})

    await go(db, site)
    assert [c for _, c in site.calls] == ["NEWER2", "OLDER1"]


async def test_a_used_up_code_is_closed_for_everyone(db):
    a = await add_user(db, 10, UID_A)
    await add_user(db, 11, UID_B, name="Nyx")
    capped = await add_code(db, "MOONCAKE8")
    live = await add_code(db, "LIVE9999")
    site = Site({"MOONCAKE8": [(Outcome.EXHAUSTED, "count limit")],
                 "LIVE9999": [(Outcome.OK, "ok")]})

    summary = await go(db, site)

    # The newer code is tried first; the capped one stops after a single call.
    assert [c for _, c in site.calls].count("MOONCAKE8") == 1
    assert summary["codes_closed"] == 1
    async with db() as s:
        closed = await s.get(GiftCode, capped)
        assert (closed.status, closed.closed_response) == ("exhausted", "count limit")
        assert closed.closed_at is not None
        assert (await s.get(GiftCode, live)).status == "active"
    assert a  # the first account is the one that found it out

    # Closed means closed: a second run does not touch it.
    site.calls.clear()
    await go(db, site)
    assert "MOONCAKE8" not in [c for _, c in site.calls]


async def test_an_expired_code_is_closed(db):
    await add_user(db, 10)
    code = await add_code(db, "DWDC6R4M")
    await go(db, Site({"DWDC6R4M": [(Outcome.EXPIRED, "code expired")]}))
    async with db() as s:
        assert (await s.get(GiftCode, code)).status == "expired"


async def test_an_unknown_code_is_given_up_on_after_a_few_tries(db):
    await add_user(db, 10)
    await add_code(db, "TYPO123")
    site = Site({"TYPO123": [(Outcome.NOT_FOUND, "gift code not exist")]})

    for _ in range(MAX_ATTEMPTS + 2):
        await go(db, site)
    assert len(site.calls) == MAX_ATTEMPTS
    assert (await rows(db))[0].attempts == MAX_ATTEMPTS


async def test_a_refused_login_stops_that_account_only(db):
    bad = await add_user(db, 10, UID_A)
    await add_user(db, 11, UID_B, name="Nyx")
    await add_code(db, "ONE11111")
    await add_code(db, "TWO22222")
    site = Site({
        (UID_A, "ONE11111"): [(Outcome.LOGIN, "system fail")],
        (UID_A, "TWO22222"): [(Outcome.LOGIN, "system fail")],
        (UID_B, "ONE11111"): [(Outcome.OK, "ok")],
        (UID_B, "TWO22222"): [(Outcome.OK, "ok")],
    })

    summary = await go(db, site)

    assert summary == {"login_refused": 1, "ok": 2}
    assert [uid for uid, _ in site.calls].count(UID_A) == 1     # not once per code
    async with db() as s:
        assert (await s.get(GameAccount, bad)).login_failed_at is not None
    assert all(r.state == "redeemed" for r in await rows(db))   # and no row for the refusal


async def test_a_login_that_works_again_clears_the_warning(db):
    account = await add_user(db, 10)
    await add_code(db, "CODE1111")
    async with db() as s:
        (await s.get(GameAccount, account)).login_failed_at = datetime.now(UTC)
        await s.commit()

    await go(db, Site({"CODE1111": [(Outcome.OK, "ok")]}))
    async with db() as s:
        assert (await s.get(GameAccount, account)).login_failed_at is None


async def test_rate_limiting_is_retried_once_and_costs_no_attempt(db):
    await add_user(db, 10)
    await add_code(db, "BUSY1111")

    site = Site({"BUSY1111": [(Outcome.COOLDOWN, "in cd"), (Outcome.OK, "ok")]})
    await go(db, site)
    assert len(site.calls) == 2
    assert (await rows(db))[0].state == "redeemed"


async def test_still_rate_limited_after_the_retry_leaves_no_trace(db):
    await add_user(db, 10)
    await add_code(db, "BUSY2222")
    site = Site({"BUSY2222": [(Outcome.COOLDOWN, "in cd")]})

    assert await go(db, site) == {"cooldown": 1}
    assert await rows(db) == []


async def test_only_accounts_that_asked_and_can_be_served_are_called(db):
    await add_user(db, 10, UID_A, auto=False)
    await add_user(db, 11, UID_B, token=None, name="Nyx")
    await add_user(db, 12, None, name="Sol")
    await add_code(db, "NOBODY11")
    site = Site({"NOBODY11": [(Outcome.OK, "ok")]})

    assert await go(db, site) == {}
    assert site.calls == []


# ------------------------------------------------------------------------ API

@pytest_asyncio.fixture
async def client_factory(db, monkeypatch):
    monkeypatch.setattr(giftcodes, "start", lambda maker=None: True)
    giftcodes.state.running = False

    def build(user: MeOut):
        app = FastAPI()
        app.include_router(router.router)

        async def _session():
            async with db() as s:
                yield s

        async def _user():
            return user

        async def _admin():
            if not user.is_admin:
                raise HTTPException(status.HTTP_403_FORBIDDEN, "admins only")
            return user

        app.dependency_overrides[get_session] = _session
        app.dependency_overrides[current_user] = _user
        app.dependency_overrides[require_admin] = _admin
        return AsyncClient(transport=ASGITransport(app=app), base_url="http://t")

    return build


async def test_members_cannot_touch_any_of_it(client_factory):
    async with client_factory(MEMBER) as c:
        for method, path in [("get", "/giftcodes"), ("post", "/giftcodes"),
                             ("get", "/giftcodes/accounts"), ("post", "/giftcodes/run")]:
            assert (await getattr(c, method)(path)).status_code == 403


async def test_register_a_code_and_list_it(client_factory, db):
    async with client_factory(ADMIN) as c:
        r = await c.post("/giftcodes", json={"code": "  ZOM8IE ", "note": "from the game"})
        assert r.status_code == 201, r.text
        assert r.json()["code"] == "ZOM8IE"      # whitespace stripped
        assert r.json()["status"] == "active"
        assert r.json()["source"] == "manual"

        listed = (await c.get("/giftcodes")).json()
        assert [x["code"] for x in listed] == ["ZOM8IE"]
    async with db() as s:
        entry = await s.scalar(select(AuditLog).where(AuditLog.action == "giftcode.create"))
        assert entry.detail == {"name": "ZOM8IE"}


async def test_the_same_code_twice_is_a_conflict_whatever_the_case(client_factory):
    async with client_factory(ADMIN) as c:
        await c.post("/giftcodes", json={"code": "ZOM8IE"})
        for again in ("ZOM8IE", "zom8ie"):
            r = await c.post("/giftcodes", json={"code": again})
            assert r.status_code == 409          # an application error, not a 5xx


@pytest.mark.parametrize("bad", ["", "ab", "has space", "semi;colon", "x" * 41])
async def test_a_code_must_look_like_one(client_factory, bad):
    async with client_factory(ADMIN) as c:
        assert (await c.post("/giftcodes", json={"code": bad})).status_code == 422


async def test_a_stored_code_that_breaks_todays_rules_still_reads_back(client_factory, db):
    """The pattern is on the input only: a row stored before it, or by hand, must list."""
    await add_code(db, "x")
    async with client_factory(ADMIN) as c:
        r = await c.get("/giftcodes")
        assert r.status_code == 200
        assert r.json()[0]["code"] == "x"


async def test_deleting_a_code_removes_its_history(client_factory, db):
    await add_user(db, 10)
    code = await add_code(db, "OOPS1234")
    await go(db, Site({"OOPS1234": [(Outcome.OK, "ok")]}))
    assert len(await rows(db)) == 1

    async with client_factory(ADMIN) as c:
        assert (await c.delete(f"/giftcodes/{code}")).status_code == 204
        assert (await c.delete(f"/giftcodes/{code}")).status_code == 404
    assert await rows(db) == []


async def test_the_list_says_who_is_done_and_who_is_still_owed(client_factory, db):
    await add_user(db, 10, UID_A)
    await add_user(db, 11, UID_B, name="Nyx")
    await add_code(db, "HALFWAY1")
    await go(db, Site({"HALFWAY1": [(Outcome.OK, "ok")]}))
    await add_user(db, 12, "1000000000000003", name="Sol")     # joins afterwards

    async with client_factory(ADMIN) as c:
        item = (await c.get("/giftcodes")).json()[0]
    assert (item["redeemed"], item["waiting"]) == (2, 1)
    assert {r["name"] for r in item["results"]} == {"Goba", "Nyx"}
    assert "uuid" not in str(item)


async def test_a_closed_code_is_waiting_on_nobody(client_factory, db):
    await add_user(db, 10)
    await add_code(db, "CLOSED11", status="expired")
    async with client_factory(ADMIN) as c:
        assert (await c.get("/giftcodes")).json()[0]["waiting"] == 0


async def test_the_accounts_list_never_carries_the_token(client_factory, db):
    await add_user(db, 10)
    async with client_factory(ADMIN) as c:
        r = await c.get("/giftcodes/accounts")
    account = r.json()[0]
    assert (account["game_uid"], account["name"], account["username"]) == (UID_A, "Goba", "Goba")
    assert account["has_login"] is True and TOKEN not in r.text
    # Ids travel as strings: a Discord id is past what a JavaScript number holds.
    assert isinstance(account["discord_id"], str)


async def test_one_person_can_have_several_game_accounts(client_factory, db):
    await add_user(db, 10, UID_A)
    await add_user(db, 10, UID_B, name="Goba alt")
    await add_code(db, "BOTH1111")
    site = Site({"BOTH1111": [(Outcome.OK, "ok")]})
    assert await go(db, site) == {"ok": 2}
    assert sorted(uid for uid, _ in site.calls) == [UID_A, UID_B]
    async with client_factory(ADMIN) as c:
        assert len((await c.get("/giftcodes/accounts")).json()) == 2


async def test_an_admin_can_pause_and_resume_an_account(client_factory, db):
    account = await add_user(db, 10)
    async with client_factory(ADMIN) as c:
        r = await c.patch(f"/giftcodes/accounts/{account}", json={"auto_redeem": False})
        assert (r.status_code, r.json()["auto_redeem"]) == (200, False)
        r = await c.patch(f"/giftcodes/accounts/{account}", json={"auto_redeem": True})
        assert r.json()["auto_redeem"] is True
    async with db() as s:
        entry = await s.scalar(select(AuditLog).where(AuditLog.action == "giftcode.account"))
        assert TOKEN not in str(entry.detail)


async def test_an_account_without_a_login_cannot_be_resumed(client_factory, db):
    account = await add_user(db, 10, token=None, auto=False)
    async with client_factory(ADMIN) as c:
        r = await c.patch(f"/giftcodes/accounts/{account}", json={"auto_redeem": True})
        assert r.status_code == 409


async def test_a_login_cannot_be_typed_in_any_more(client_factory, db):
    account = await add_user(db, 10, token=None, auto=False)
    async with client_factory(ADMIN) as c:
        r = await c.patch(f"/giftcodes/accounts/{account}", json={"game_uuid": TOKEN})
        assert r.status_code == 422
    async with db() as s:
        assert (await s.get(GameAccount, account)).game_uuid is None


async def test_removing_an_account_takes_its_history_and_leaves_the_owner(client_factory, db):
    account = await add_user(db, 10)
    await add_code(db, "GONE1111")
    await go(db, Site({"GONE1111": [(Outcome.OK, "ok")]}))
    async with client_factory(ADMIN) as c:
        assert (await c.delete(f"/giftcodes/accounts/{account}")).status_code == 204
        assert (await c.delete(f"/giftcodes/accounts/{account}")).status_code == 404
    assert await rows(db) == []
    async with db() as s:
        assert await s.scalar(select(AppUser)) is not None


async def test_a_run_needs_someone_to_redeem_for_and_something_to_redeem(client_factory, db):
    async with client_factory(ADMIN) as c:
        assert (await c.post("/giftcodes/run")).status_code == 409      # nobody set up
        await add_user(db, 10)
        assert (await c.post("/giftcodes/run")).status_code == 409      # no codes
        await add_code(db, "READY111")
        r = await c.post("/giftcodes/run")
        assert r.status_code == 202, r.text


async def test_a_second_run_cannot_start_over_the_first(client_factory, db):
    await add_user(db, 10)
    await add_code(db, "READY222")
    giftcodes.state.running = True
    try:
        async with client_factory(ADMIN) as c:
            assert (await c.post("/giftcodes/run")).status_code == 409
            assert (await c.get("/giftcodes/run")).json()["running"] is True
    finally:
        giftcodes.state.running = False


# ------------------------------------------------------- a login that runs out

async def test_the_owner_hears_once_when_their_login_runs_out(db):
    await add_user(db, 10)
    await add_code(db, "AAA111")
    await add_code(db, "BBB222")
    told = []

    async def notify(account):
        told.append(account.owner.discord_id)

    site = Site({"AAA111": [(Outcome.LOGIN, "system fail")],
                 "BBB222": [(Outcome.LOGIN, "system fail")]})
    await run(db, site, cooldown=0, sleep=_no_sleep, on_login_lost=notify)
    # A later run finds it still refused: no second message.
    await run(db, site, cooldown=0, sleep=_no_sleep, on_login_lost=notify)
    assert told == [10]


async def test_a_message_that_cannot_be_sent_does_not_stop_the_run(db):
    await add_user(db, 10)
    await add_user(db, 11, UID_B, name="Kagura")
    await add_code(db, "AAA111")

    async def notify(user):
        raise RuntimeError("DMs closed")

    site = Site({(UID_A, "AAA111"): [(Outcome.LOGIN, "system fail")],
                 (UID_B, "AAA111"): [(Outcome.OK, "ok")]})
    summary = await run(db, site, cooldown=0, sleep=_no_sleep, on_login_lost=notify)
    assert summary == {"login_refused": 1, "ok": 1}


async def test_a_code_arriving_mid_run_gets_a_run_of_its_own(db, monkeypatch):
    runs = []

    async def fake_run(maker, caller, **kw):
        runs.append(1)
        if len(runs) == 1:
            # A new code is posted while the first run is still going.
            assert giftcodes.request_run(db) is False
        return {}

    monkeypatch.setattr(giftcodes, "run", fake_run)
    assert giftcodes.request_run(db) is True
    await giftcodes.state.task
    assert runs == [1, 1]
    assert giftcodes.state.running is False


def test_request_urls_never_reach_the_log():
    """The gift-code site takes the login token in the URL; httpx logs URLs at INFO."""
    import logging

    from dwsbot.main import configure_logging

    configure_logging("INFO")
    assert not logging.getLogger("httpx").isEnabledFor(logging.INFO)
    assert not logging.getLogger("httpcore").isEnabledFor(logging.INFO)
    assert logging.getLogger("httpx").isEnabledFor(logging.WARNING)


# ------------------------------------------------------ results, by DM

async def test_each_owner_gets_what_happened_to_their_accounts(db):
    await add_user(db, 10, UID_A)                         # Goba's main
    await add_user(db, 10, UID_B, name="Goba alt")        # and alt
    await add_user(db, 11, "1000000000000003", name="Nyx")
    await add_code(db, "OLD11111")
    await add_code(db, "NEW22222")
    site = Site({
        "NEW22222": [(Outcome.OK, "ok")],
        (UID_A, "OLD11111"): [(Outcome.ALREADY, "code already exchanged")],
        (UID_B, "OLD11111"): [(Outcome.OK, "ok")],
        ("1000000000000003", "OLD11111"): [(Outcome.NOT_FOUND, "gift code not exist")],
    })
    heard = {}

    async def report(by_owner):
        heard.update(by_owner)

    await run(db, site, cooldown=0, sleep=_no_sleep, on_results=report)

    assert sorted(heard) == [10, 11]
    assert [(r.account, r.code, r.outcome) for r in heard[10]] == [
        ("Goba", "NEW22222", Outcome.OK),
        ("Goba alt", "NEW22222", Outcome.OK),
        ("Goba", "OLD11111", Outcome.ALREADY),
        ("Goba alt", "OLD11111", Outcome.OK),
    ]
    assert [(r.code, r.outcome, r.message) for r in heard[11]] == [
        ("NEW22222", Outcome.OK, "ok"), ("OLD11111", Outcome.NOT_FOUND, "gift code not exist")]


async def test_a_run_that_calls_nobody_reports_to_nobody(db):
    await add_user(db, 10)
    heard = []

    async def report(by_owner):
        heard.append(by_owner)

    await run(db, Site({}), cooldown=0, sleep=_no_sleep, on_results=report)
    assert heard == []


async def test_a_refused_login_is_left_to_its_own_message(db):
    await add_user(db, 10)
    await add_code(db, "AAA11111")
    heard = []

    async def report(by_owner):
        heard.append(by_owner)

    await run(db, Site({"AAA11111": [(Outcome.LOGIN, "system fail")]}),
              cooldown=0, sleep=_no_sleep, on_results=report)
    assert heard == []


async def test_a_report_that_cannot_be_sent_does_not_break_the_run(db):
    await add_user(db, 10)
    await add_code(db, "AAA11111")

    async def report(by_owner):
        raise RuntimeError("DMs closed")

    summary = await run(db, Site({"AAA11111": [(Outcome.OK, "ok")]}),
                        cooldown=0, sleep=_no_sleep, on_results=report)
    assert summary == {"ok": 1}


def test_the_message_says_what_each_result_means():
    from dwsbot.discord_bot.cogs.giftcodes import results_embeds
    from dwsbot.giftcodes import Result

    results = [
        Result(10, "Goba", "NEW1", Outcome.OK, "ok"),
        Result(10, "Goba", "OLD1", Outcome.ALREADY, "code already exchanged"),
        Result(10, "Goba", "GONE1", Outcome.EXPIRED, "code expired"),
        Result(10, "Goba", "FULL1", Outcome.EXHAUSTED, "count limit"),
        Result(10, "Goba", "HUH1", Outcome.NOT_FOUND, "gift code not exist"),
        Result(10, "Goba", "BAD1", Outcome.ERROR, "E001 boom"),
        Result(10, "Goba alt", "NEW1", Outcome.OK, "ok"),
    ]
    [embed] = results_embeds(results)
    text = embed.description
    assert "**Goba**" in text and "**Goba alt**" in text
    assert text.index("**Goba**") < text.index("**Goba alt**")
    for line in ("✅ `NEW1`", "☑️ `OLD1`", "❌ `GONE1`", "❌ `FULL1`", "❌ `HUH1`", "⚠️ `BAD1`"):
        assert line in text
    assert "expired" in text and "limit" in text and "E001 boom" in text
    assert embed.footer.text == "2 new rewards in your in-game mail"


def test_a_long_report_is_split_to_fit_discord():
    from dwsbot.discord_bot.cogs.giftcodes import results_embeds
    from dwsbot.giftcodes import Result

    results = [Result(10, f"Alt {n}", f"CODE{i:04d}", Outcome.EXPIRED, "code expired")
               for n in range(10) for i in range(30)]
    embeds = results_embeds(results)
    assert len(embeds) > 1
    assert all(len(e.description) <= 4096 for e in embeds)
    assert sum(e.description.count("CODE") for e in embeds) == 300
    assert embeds[-1].footer.text == "Nothing new this time"


def test_the_channel_post_is_easy_to_copy_and_says_how_to_use_it():
    from dwsbot.discord_bot.cogs.giftcodes import closed_embed, code_embed

    post = code_embed("FROST2", "#atlantis-gift-code")
    assert "```\nFROST2\n```" in post.description
    assert any("/giftcode login" in f.value for f in post.fields)
    assert post.footer.text == "Seen in #atlantis-gift-code"
    done = closed_embed("FROST2", "exhausted", None)
    assert "FROST2" in done.title and "used up" in done.description


# ------------------------------------------- posting codes that work

class Channel:
    """A stand-in for the alliance's #gift-codes: remembers posts and edits."""

    def __init__(self, fail=False):
        self.posted, self.closed, self.fail = [], [], fail

    async def post(self, code):
        if self.fail:
            raise RuntimeError("no permission")
        self.posted.append(code.code)
        return 5000 + len(self.posted)

    async def close(self, code):
        self.closed.append((code.code, code.status, code.announce_message_id))


async def go_posting(db, site, channel):
    return await run(db, site, cooldown=0, sleep=_no_sleep,
                     on_working=channel.post, on_closed=channel.close)


async def test_a_code_is_posted_once_the_first_time_it_works(db):
    await add_user(db, 10, UID_A)
    await add_user(db, 11, UID_B, name="Nyx")
    await add_code(db, "WORKS111")
    channel = Channel()
    await go_posting(db, Site({"WORKS111": [(Outcome.OK, "ok")]}), channel)
    # A third account joins later and redeems it too: no second post.
    await add_user(db, 12, "1000000000000003", name="Sol")
    await go_posting(db, Site({"WORKS111": [(Outcome.OK, "ok")]}), channel)

    assert channel.posted == ["WORKS111"]
    async with db() as s:
        code = await s.scalar(select(GiftCode))
        assert code.announce_message_id == 5001 and code.announced_at is not None


async def test_a_code_nobody_could_redeem_is_never_posted(db):
    await add_user(db, 10)
    await add_code(db, "HADIT111")
    await add_code(db, "DEAD1111")
    channel = Channel()
    await go_posting(db, Site({"HADIT111": [(Outcome.ALREADY, "code already exchanged")],
                               "DEAD1111": [(Outcome.EXPIRED, "code expired")]}), channel)
    assert channel.posted == [] and channel.closed == []


async def test_a_posted_code_that_closes_gets_its_post_marked(db):
    await add_user(db, 10, UID_A)
    await add_code(db, "SHORT111")
    channel = Channel()
    await go_posting(db, Site({"SHORT111": [(Outcome.OK, "ok")]}), channel)
    await add_user(db, 11, UID_B, name="Nyx")
    await go_posting(db, Site({"SHORT111": [(Outcome.EXHAUSTED, "count limit")]}), channel)
    assert channel.closed == [("SHORT111", "exhausted", 5001)]


async def test_a_post_that_fails_is_tried_again_at_the_next_success(db):
    await add_user(db, 10, UID_A)
    await add_code(db, "RETRY111")
    await go_posting(db, Site({"RETRY111": [(Outcome.OK, "ok")]}), Channel(fail=True))
    async with db() as s:
        assert (await s.scalar(select(GiftCode))).announced_at is None

    await add_user(db, 11, UID_B, name="Nyx")
    channel = Channel()
    summary = await go_posting(db, Site({"RETRY111": [(Outcome.OK, "ok")]}), channel)
    assert channel.posted == ["RETRY111"] and summary == {"ok": 1}


async def test_codes_that_worked_before_posting_existed_are_caught_up_on(db):
    from dwsbot.giftcodes import announce_backlog

    account = await add_user(db, 10)
    worked = await add_code(db, "FROST2")
    had = await add_code(db, "ITSDECEMBER")
    await add_code(db, "GONE1111", status="expired")
    async with db() as s:
        s.add_all([
            GiftCodeRedemption(code_id=worked, account_id=account, state="redeemed", attempts=1),
            GiftCodeRedemption(code_id=had, account_id=account, state="already", attempts=1),
        ])
        await s.commit()
    channel = Channel()

    assert await announce_backlog(db, channel.post) == 1
    assert await announce_backlog(db, channel.post) == 0       # once only
    # Only a code that really redeemed for someone; "already had it" proves less.
    assert channel.posted == ["FROST2"]


async def test_two_catch_ups_at_once_still_post_each_code_once(db):
    """Start-up and the first run's end both catch up; it posted everything twice."""
    import asyncio

    from dwsbot.giftcodes import announce_backlog

    account = await add_user(db, 10)
    code = await add_code(db, "FROST2")
    async with db() as s:
        s.add(GiftCodeRedemption(code_id=code, account_id=account, state="redeemed", attempts=1))
        await s.commit()
    posted = []

    async def slow_post(c):
        await asyncio.sleep(0.01)          # the Discord round trip
        posted.append(c.code)
        return 7000 + len(posted)

    await asyncio.gather(announce_backlog(db, slow_post), announce_backlog(db, slow_post))
    assert posted == ["FROST2"]

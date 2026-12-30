"""Daily store claims: what is claimed, what never is, and who opted in.

The store is a scripted stand-in, keyed by page. What matters: only ready
check-in days are claimed and never as a paid make-up; the pass is claimed with
"Claim all"; tasks are claimed after the visits that make them ready; Member Center
packs only for levels the account has reached; nobody is claimed for without opting in;
and a refused login stops that account only.
"""
from __future__ import annotations

import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from dwsbot import gamelogin, storeclaims
from dwsbot.db import Base
from dwsbot.models import AppUser, AuditLog, GameAccount
from dwsbot.storeclaims import claim_account, run, set_auto_claim


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(type_, compiler, **kw):  # noqa: ARG001
    return "JSON"


UID_A, UID_B = "1000000000000001", "1000000000000002"
TOKEN = "00000000-aaaa-4bbb-8ccc-000000000001"


def week(*statuses, score=3580):
    return {"score": score, "reward": [
        {"day": n, "status": s, "score": str(5 + 5 * n), "buscore": 100 if s == -1 else None}
        for n, s in enumerate(statuses, 1)
    ]}


TASKS_BEFORE = [
    {"id": "login", "type": "day", "status": 1, "score": 20},
    {"id": "buy1000", "type": "day", "status": 0, "score": 200},
    {"id": "viewucenter", "type": "day", "status": 1, "score": 15},
    {"id": "viewshop", "type": "day", "status": 1, "score": 15},
    {"id": "weeksignin6", "type": "week", "status": 0, "score": 100},
    {"id": "first2000", "type": "forever", "status": 2},
]


def member(level=5, *, week_claimed=(), forever_claimed=(4, 5)):
    """getvip.php as the store sends it: no code, every unreached level "unclaimed"."""
    return {
        "vlevel": level, "total": 184850,
        "rewardWeekConfig": [{"id": n, "status": int(n in week_claimed)} for n in range(16)],
        "rewardForeverConfig": [{"id": n, "status": int(n in forever_claimed)}
                                for n in range(4, 16)],
    }


class Store:
    """Answers each page from a script; remembers every call, body and all."""

    def __init__(self, **pages):
        self.pages = {
            "getday7_new.php": week(2, 2, 2, 1, -1, 0, 0),
            "sendday7_new.php": {"code": 0},
            "sendwarpass.php": {"code": 0, "tier": "all",
                                "successDays": [{"tier": "free", "day": 7},
                                                {"tier": "free", "day": 8}]},
            "task.php": {"code": 0},
            "getshop.php": {"score": 3655},
            "getvip.php": member(week_claimed=(5,)),
            "sendvip.php": {"code": 0, "status": 1},
            "gettask_new.php": TASKS_BEFORE,
            "sendtask_new.php": {"code": 0},
            **{k.replace("_php", ".php"): v for k, v in pages.items()},
        }
        self.calls: list[tuple[str, dict]] = []

    async def __call__(self, page, body):
        self.calls.append((page, body))
        answer = self.pages.get(page)
        return answer(body) if callable(answer) else answer

    def sent(self, page):
        return [b for p, b in self.calls if p == page]


async def _no_sleep(_):
    return None


async def claim(store):
    return await claim_account(store, UID_A, TOKEN, owner=10, label="Goba",
                               gap=0, sleep=_no_sleep)


# --------------------------------------------------------------- one account

async def test_only_the_ready_check_in_day_is_claimed_and_never_as_a_make_up():
    store = Store()
    got = await claim(store)
    assert store.sent("sendday7_new.php") == [
        {"uid": UID_A, "uuid": TOKEN, "fromkoc": "", "day": 4, "dtype": 0, "lang": "en"}]
    assert got.checkin == [(4, 25)]


async def test_a_week_with_nothing_ready_claims_no_check_in():
    store = Store(getday7_new_php=week(2, 2, 2, 2, -1, -1, 0))
    got = await claim(store)
    assert store.sent("sendday7_new.php") == []
    assert got.checkin == []


async def test_no_call_ever_asks_for_a_paid_make_up():
    store = Store(getday7_new_php=week(-1, -1, 1, -1, 1, 0, 0))
    await claim(store)
    sent = store.sent("sendday7_new.php")
    assert [b["day"] for b in sent] == [3, 5]
    assert all(b["dtype"] == 0 for b in sent)


async def test_the_pass_is_claimed_with_claim_all():
    store = Store()
    got = await claim(store)
    assert store.sent("sendwarpass.php") == [
        {"uid": UID_A, "uuid": TOKEN, "fromkoc": "", "day": 0, "tier": "all", "lang": "en"}]
    assert got.passes == [("free", 7), ("free", 8)]


async def test_a_pass_with_nothing_ready_is_no_trouble():
    store = Store(sendwarpass_php={"code": 10002001, "message": "no reward"})
    got = await claim(store)
    assert got.passes == []
    assert got.checkin == [(4, 25)]


async def test_tasks_are_claimed_after_the_visits_that_make_them_ready():
    store = Store()
    got = await claim(store)
    pages = [p for p, _ in store.calls]
    first_claim = pages.index("sendtask_new.php")
    for visit in ("task.php", "getshop.php", "getvip.php", "gettask_new.php"):
        assert pages.index(visit) < first_claim
    assert [b["type"] for b in store.sent("sendtask_new.php")] == [
        "login", "viewucenter", "viewshop"]
    assert got.tasks == [("login", 20), ("viewucenter", 15), ("viewshop", 15)]
    assert store.sent("task.php")[0]["type"] == "login"


async def test_every_call_carries_the_account_and_its_login():
    store = Store()
    await claim(store)
    assert all(b["uid"] == UID_A and b["uuid"] == TOKEN and b["fromkoc"] == ""
               for _, b in store.calls)


async def test_points_before_and_after():
    got = await claim(Store())
    assert (got.points_before, got.points_after) == (3580, 3655)


async def test_a_refused_login_stops_the_account_at_once():
    store = Store(getday7_new_php={"code": 10006, "message": "system fail"})
    got = await claim(store)
    assert got.login_refused
    assert [p for p, _ in store.calls] == ["getday7_new.php"]


async def test_an_unreadable_answer_is_noted_and_the_rest_still_claimed():
    store = Store(getday7_new_php=None)
    got = await claim(store)
    assert got.checkin == []
    assert got.passes and got.tasks
    assert got.problems == ["check-in: unreadable"]


async def test_the_weekly_pack_is_claimed_for_the_members_own_level_only():
    store = Store(getvip_php=member(5))
    got = await claim(store)
    assert store.sent("sendvip.php") == [
        {"uid": UID_A, "uuid": TOKEN, "fromkoc": "", "vlevel": 5, "type": "week", "lang": "en"}]
    assert got.packs == [("week", 5)]
    assert got.problems == []


async def test_level_0_has_a_weekly_pack_too():
    store = Store(getvip_php=member(0, forever_claimed=()))
    got = await claim(store)
    assert got.packs == [("week", 0)]


async def test_a_weekly_pack_already_claimed_sends_nothing():
    store = Store(getvip_php=member(5, week_claimed=(5,)))
    got = await claim(store)
    assert store.sent("sendvip.php") == []
    assert got.packs == []
    assert len(store.sent("getvip.php")) == 1


async def test_one_time_packs_are_claimed_up_to_the_level_reached():
    store = Store(getvip_php=member(6, week_claimed=(6,), forever_claimed=(4,)))
    got = await claim(store)
    assert got.packs == [("forever", 5), ("forever", 6)]


async def test_a_pack_the_store_does_not_give_is_noted_not_reported():
    store = Store(getvip_php=member(5), sendvip_php=None)      # an empty body
    got = await claim(store)
    assert got.packs == []
    assert got.problems == ["week pack level 5: None"]
    assert got.points_after == 3655


async def test_an_unreadable_member_center_claims_no_pack():
    for answer in (None, {"code": 1}, {"rewardWeekConfig": [{"id": 0, "status": 0}]}):
        store = Store(getvip_php=answer)
        got = await claim(store)
        assert store.sent("sendvip.php") == []
        assert got.problems == ["member center: unreadable"]
        assert got.checkin and got.tasks


# ------------------------------------------------------------- who and when

@pytest_asyncio.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def add_account(db, discord_id, uid=UID_A, *, claim=None, token=TOKEN, name="Goba"):
    async with db() as s:
        owner = await s.scalar(select(AppUser).where(AppUser.discord_id == discord_id))
        if owner is None:
            owner = AppUser(discord_id=discord_id, username=name)
            s.add(owner)
            await s.flush()
        a = GameAccount(owner_id=owner.id, game_uid=uid, name=name, game_uuid=token)
        if claim is not None:
            a.auto_claim = claim
        s.add(a)
        await s.commit()
        return a.id


async def account(db, uid=UID_A):
    async with db() as s:
        return await s.scalar(select(GameAccount).where(GameAccount.game_uid == uid))


async def test_a_new_account_is_not_claimed_for(db):
    await add_account(db, 10)
    assert (await account(db)).auto_claim is False
    store = Store()
    summary = await run(db, store, gap=0, sleep=_no_sleep)
    assert store.calls == []
    assert summary["accounts"] == 0


async def test_logging_in_again_for_gift_codes_does_not_turn_claims_on(db):
    async with db() as s:
        await gamelogin.link_account(
            s, discord_id=10, username="Goba",
            account=gamelogin.Account(uid=UID_A, name="Goba"), token=TOKEN)
    assert (await account(db)).auto_claim is False
    async with db() as s:
        await set_auto_claim(s, discord_id=10, username="Goba", on=True)
    async with db() as s:     # a renewed login keeps the choice
        await gamelogin.link_account(
            s, discord_id=10, username="Goba",
            account=gamelogin.Account(uid=UID_A, name="Goba"), token=TOKEN)
    assert (await account(db)).auto_claim is True


async def test_only_opted_in_accounts_with_a_login_are_claimed_for(db):
    await add_account(db, 10, UID_A, claim=True)
    await add_account(db, 11, UID_B, claim=False, name="Kagura")
    await add_account(db, 12, "1000000000000003", claim=True, token=None, name="Nyx")
    store = Store()
    summary = await run(db, store, gap=0, sleep=_no_sleep)
    assert {b["uid"] for _, b in store.calls} == {UID_A}
    assert summary == {"accounts": 1, "claimed": 1, "login_refused": 0}


async def test_on_and_off_for_one_account_or_all(db):
    await add_account(db, 10, UID_A)
    await add_account(db, 10, UID_B, name="Goba alt")
    await add_account(db, 11, "1000000000000003", name="Nyx")
    async with db() as s:
        changed = await set_auto_claim(s, discord_id=10, username="Goba", on=True)
    assert sorted(a.game_uid for a in changed) == [UID_A, UID_B]
    async with db() as s:
        changed = await set_auto_claim(s, discord_id=10, username="Goba", on=False,
                                       game_uid=UID_B)
    assert [a.game_uid for a in changed] == [UID_B]
    assert (await account(db, UID_A)).auto_claim is True
    assert (await account(db, UID_B)).auto_claim is False
    assert (await account(db, "1000000000000003")).auto_claim is False
    async with db() as s:
        actions = [a.action for a in await s.scalars(select(AuditLog).order_by(AuditLog.id))]
    assert actions == ["autoclaim.on", "autoclaim.on", "autoclaim.off"]


async def test_an_account_without_a_login_cannot_be_turned_on(db):
    await add_account(db, 10, token=None)
    async with db() as s:
        changed = await set_auto_claim(s, discord_id=10, username="Goba", on=True)
    assert changed == []


async def test_someone_elses_account_cannot_be_turned_on(db):
    await add_account(db, 11, UID_B, name="Kagura")
    async with db() as s:
        changed = await set_auto_claim(s, discord_id=10, username="Goba", on=True,
                                       game_uid=UID_B)
    assert changed == []
    assert (await account(db, UID_B)).auto_claim is False


async def test_turning_it_on_claims_just_that_account(db):
    a = await add_account(db, 10, UID_A, claim=True)
    await add_account(db, 11, UID_B, claim=True, name="Kagura")
    store = Store()
    await run(db, store, ids={a}, gap=0, sleep=_no_sleep)
    assert {b["uid"] for _, b in store.calls} == {UID_A}


async def test_each_owner_hears_what_their_accounts_got(db):
    await add_account(db, 10, UID_A, claim=True)
    await add_account(db, 11, UID_B, claim=True, name="Kagura")
    heard = {}

    async def report(by_owner):
        heard.update(by_owner)

    await run(db, Store(), gap=0, sleep=_no_sleep, on_results=report)
    assert sorted(heard) == [10, 11]
    assert heard[10][0].checkin == [(4, 25)]


async def test_nothing_claimed_means_no_message(db):
    await add_account(db, 10, claim=True)
    store = Store(getday7_new_php=week(2, 2, 2, 2, 0, 0, 0),
                  sendwarpass_php={"code": 0, "successDays": []},
                  gettask_new_php=[{"id": "login", "status": 2}])
    heard = []

    async def report(by_owner):
        heard.append(by_owner)

    summary = await run(db, store, gap=0, sleep=_no_sleep, on_results=report)
    assert heard == []
    assert summary["claimed"] == 0


async def test_a_refused_login_is_told_once_and_marked(db):
    await add_account(db, 10, claim=True)
    store = Store(getday7_new_php={"code": 10006})
    told = []

    async def notify(acc):
        told.append(acc.owner.discord_id)

    await run(db, store, gap=0, sleep=_no_sleep, on_login_lost=notify)
    await run(db, store, gap=0, sleep=_no_sleep, on_login_lost=notify)
    assert told == [10]
    assert (await account(db)).login_failed_at is not None


async def test_a_login_that_works_again_clears_the_mark(db):
    await add_account(db, 10, claim=True)
    await run(db, Store(getday7_new_php={"code": 10006}), gap=0, sleep=_no_sleep)
    await run(db, Store(), gap=0, sleep=_no_sleep)
    assert (await account(db)).login_failed_at is None


async def test_a_report_that_cannot_be_sent_does_not_break_the_run(db):
    await add_account(db, 10, claim=True)

    async def report(by_owner):
        raise RuntimeError("DMs closed")

    summary = await run(db, Store(), gap=0, sleep=_no_sleep, on_results=report)
    assert summary["claimed"] == 1


async def test_a_run_asked_for_mid_run_goes_round_again(db, monkeypatch):
    runs = []

    async def fake_run(maker, post, *, ids=None, **kw):
        runs.append(ids)
        if len(runs) == 1:
            assert storeclaims.request_run(db, ids={7}) is False
        return {}

    monkeypatch.setattr(storeclaims, "run", fake_run)
    assert storeclaims.request_run(db) is True
    await storeclaims.state.task
    assert runs == [None, {7}]
    assert storeclaims.state.running is False


# ------------------------------------------------------------------ the DM

def test_the_message_says_what_came_in():
    from dwsbot.discord_bot.cogs.autoclaim import claimed_embed

    got = storeclaims.Claimed(
        owner=10, account="Goba", game_uid=UID_A, checkin=[(4, 25)],
        passes=[("free", 7), ("free", 8)], tasks=[("viewshop", 15)],
        packs=[("week", 5), ("forever", 6)],
        points_before=3580, points_after=3655)
    text = claimed_embed([got]).description
    assert "**Goba**" in text
    assert "7-day check-in: Day 4 (+25 points)" in text
    assert "Special pass (free track): days 7, 8" in text
    assert "Visit the Points Shop (+15 points)" in text
    assert "Weekly Privilege Pack (level 5)" in text
    assert "Membership Level Pack (level 6)" in text
    assert "3,580 → **3,655**" in text


def test_the_accounts_list_shows_the_daily_claims():
    from dwsbot.discord_bot.cogs.giftcodes import account_line

    a = GameAccount(game_uid=UID_A, name="Goba", game_uuid=TOKEN, auto_redeem=True,
                    auto_claim=False)
    assert "daily auto-claim off" in account_line(a)
    a.auto_claim = True
    assert "daily auto-claim on" in account_line(a)

"""Claiming the game store's free daily rewards, for members who opted in.

The store (pay.darkwar-survival.com, the same one `/giftcode login` signs in
to) hands out four kinds of free rewards, each claimed with a button on its
page. Every button is one POST, read from the store's own script and tried live
on the owner's account (2026-12-18; the Member Center on 2026-12-30):

- **7-day check-in** (`getday7_new` / `sendday7_new`). Each day's `status` is
  2 claimed, 1 ready, -1 missed, 0 locked. A missed day can be made up, but
  that *costs points* (`buscore`), so only `status == 1` is ever claimed and
  `dtype` is always 0. Never 1.
- **Special pass** (`sendwarpass`, `day: 0, tier: "all"`): the page's "Claim
  all". It claims every ready day of the tracks the account already owns, the
  free one for most; it buys nothing.
- **Point tasks** (`gettask_new` / `sendtask_new`), daily, weekly and
  achievements, each `status` 2 claimed, 1 ready, 0 not done. The free daily
  ones are visits, done by loading a page's data: the shop (`getshop`), the
  member center (`getvip`) and the login itself (`task.php`, which the store's
  page sends when someone logs in; sent here too, untried).
- **Member Center packs** (`getvip` / `sendvip`), by membership level (`vlevel`).
  Here `status` is 1 claimed and **0 not claimed, for every level, reached or
  not**, so the level is checked too. The weekly pack (`rewardWeekConfig`, back
  every Monday) is claimed for the member's own level only; the one-time level
  packs (`rewardForeverConfig`) for each level reached. The page is read daily
  anyway, for its visit task, so `sendvip` goes out only when a pack is waiting:
  once a week for most. A pack already claimed answers with an empty body.
  The one-time claim (`type: "forever"`) is from the script, not tried live.

Every call is a POST of JSON with the game id in a `Usertoken` header and the
id, the login token (`uuid`) and `fromkoc` in the body. The token is the same
credential gift codes use; nothing here logs it, or the request that carries it.
A token the store does not know answers `{"code": 10006}`, as on the gift-code
site, and the account's owner is told once, through the gift-code path.

Days reset at 00:00 server time (02:00 UTC); the bot's run is a few minutes
after, plus one for an account the moment its owner opts in.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from .db import get_sessionmaker
from .models import AppUser, AuditLog, GameAccount

log = logging.getLogger(__name__)

STORE = "https://pay.darkwar-survival.com/"
HEADERS = {
    "Origin": "https://pay.darkwar-survival.com",
    "Referer": "https://pay.darkwar-survival.com/",
}
LANG = "en"
GAP_SECONDS = 1.0
_LOGIN_REFUSED = 10006

# What each task is, the way the store's English page words it.
TASK_NAMES = {
    "login": "Log in and visit the official site",
    "viewshop": "Visit the Points Shop",
    "viewucenter": "Visit the Member Center",
    "weeksignin6": "Check in 6 days this week",
    "getday7": "Claim a 7-day check-in reward",
    "buy1000": "Buy 1,000 Dawn Badges or a pack today",
    "week10000": "Buy 10,000 Dawn Badges this week",
    "desktopin": "Open the store from the desktop",
    "desktopsave": "Add the store to the desktop",
}

# POSTs `body` to a store page and returns its JSON, or None if unreadable.
Post = Callable[[str, dict], Awaitable[object]]


def http_post(client: httpx.AsyncClient) -> Post:
    async def post(page: str, body: dict) -> object:
        try:
            resp = await client.post(
                STORE + page, json=body, headers={**HEADERS, "Usertoken": body["uid"]}
            )
            return resp.json()
        except (httpx.HTTPError, ValueError):
            # Nothing about the request: some httpx messages quote the body's URL.
            return None

    return post


def _code(body: object) -> object:
    return body.get("code") if isinstance(body, dict) else None


def _int(value: object) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


@dataclass
class Claimed:
    """What one account got from one run."""

    owner: int                  # Discord id
    account: str                # its label
    game_uid: str
    checkin: list[tuple[int, int | None]] = field(default_factory=list)   # (day, points)
    passes: list[tuple[str, int]] = field(default_factory=list)          # (tier, day)
    tasks: list[tuple[str, int | None]] = field(default_factory=list)    # (task id, points)
    packs: list[tuple[str, int]] = field(default_factory=list)           # (week|forever, level)
    points_before: int | None = None
    points_after: int | None = None
    login_refused: bool = False
    problems: list[str] = field(default_factory=list)

    @property
    def anything(self) -> bool:
        return bool(self.checkin or self.passes or self.tasks or self.packs)


def packs_ready(vip: object) -> list[tuple[str, int]] | None:
    """The Member Center packs waiting for this account, or None if unreadable.

    The store shows packs of levels not reached yet as unclaimed too, so the
    level decides: the weekly pack of the account's own level, and the one-time
    packs up to it.
    """
    if not isinstance(vip, dict) or not isinstance(vip.get("rewardWeekConfig"), list):
        return None
    level = _int(vip.get("vlevel"))
    if level is None:
        return None

    def unclaimed(rows: object) -> list[int]:
        return [
            n for row in (rows if isinstance(rows, list) else [])
            if isinstance(row, dict) and _int(row.get("status")) == 0
            and (n := _int(row.get("id"))) is not None
        ]

    return (
        [("week", n) for n in unclaimed(vip["rewardWeekConfig"]) if n == level]
        + [("forever", n) for n in unclaimed(vip.get("rewardForeverConfig")) if n <= level]
    )


class _Refused(Exception):
    """The store does not accept this account's login any more."""


async def claim_account(
    post: Post,
    uid: str,
    uuid: str,
    *,
    owner: int = 0,
    label: str = "",
    gap: float = GAP_SECONDS,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> Claimed:
    """Claim everything free and ready for one account. Spends nothing, buys nothing."""
    got = Claimed(owner=owner, account=label or uid, game_uid=uid)
    base = {"uid": uid, "uuid": uuid, "fromkoc": ""}
    first = True

    async def call(page: str, **extra) -> object:
        nonlocal first
        if not first:
            await sleep(gap)
        first = False
        body = await post(page, {**base, **extra})
        if _code(body) == _LOGIN_REFUSED:
            raise _Refused()
        return body

    def ok(body: object) -> bool:
        return _code(body) == 0

    try:
        # 1. The 7-day check-in: ready days only, never a paid make-up.
        week = await call("getday7_new.php")
        if isinstance(week, dict) and isinstance(week.get("reward"), list):
            got.points_before = _int(week.get("score"))
            for day in week["reward"]:
                if not isinstance(day, dict) or day.get("status") != 1:
                    continue
                n = _int(day.get("day"))
                if n is None:
                    continue
                res = await call("sendday7_new.php", day=n, dtype=0, lang=LANG)
                if ok(res):
                    got.checkin.append((n, _int(day.get("score"))))
                else:
                    got.problems.append(f"check-in day {n}: {_code(res)}")
        else:
            got.problems.append("check-in: unreadable")

        # 2. The special pass: "Claim all", for the tracks the account owns.
        res = await call("sendwarpass.php", day=0, tier="all", lang=LANG)
        if ok(res):
            for d in res.get("successDays") or []:
                if isinstance(d, dict) and _int(d.get("day")) is not None:
                    got.passes.append((str(d.get("tier") or "free"), _int(d["day"])))
        # A pass that is over, or nothing ready, answers otherwise: nothing to do.

        # 3. Point tasks: the visits first, so they turn ready, then every ready one.
        await call("task.php", type="login", lang=LANG)
        shop = await call("getshop.php")
        if got.points_before is None and isinstance(shop, dict):
            got.points_before = _int(shop.get("score"))
        vip = await call("getvip.php", lang=LANG)
        tasks = await call("gettask_new.php", lang=LANG)
        if isinstance(tasks, list):
            for task in tasks:
                if not isinstance(task, dict) or task.get("status") != 1 or not task.get("id"):
                    continue
                res = await call("sendtask_new.php", type=str(task["id"]), lang=LANG)
                if ok(res):
                    got.tasks.append((str(task["id"]), _int(task.get("score"))))
                else:
                    got.problems.append(f"task {task['id']}: {_code(res)}")
        else:
            got.problems.append("tasks: unreadable")

        # 4. The Member Center's packs, from the page the visit above loaded.
        ready = packs_ready(vip)
        if ready is None:
            got.problems.append("member center: unreadable")
        for kind, level in ready or []:
            res = await call("sendvip.php", vlevel=level, type=kind, lang=LANG)
            if ok(res):
                got.packs.append((kind, level))
            else:
                got.problems.append(f"{kind} pack level {level}: {_code(res)}")

        # Points now, from the shop, which is where they are spent.
        shop = await call("getshop.php")
        if isinstance(shop, dict):
            got.points_after = _int(shop.get("score"))
    except _Refused:
        got.login_refused = True
    return got


# Told about a game account whose login the store has just stopped accepting.
LoginLost = Callable[[GameAccount], Awaitable[None]]
# Told, once a run ends, what each owner's accounts got: only those that got something.
ResultsReady = Callable[[dict[int, list[Claimed]]], Awaitable[None]]


async def opted_in(session: AsyncSession, ids: set[int] | None = None) -> list[GameAccount]:
    """Accounts that asked for daily claims and have a login to claim with."""
    stmt = (
        select(GameAccount)
        .options(selectinload(GameAccount.owner))
        .where(GameAccount.auto_claim.is_(True), GameAccount.game_uuid.is_not(None))
        .order_by(GameAccount.id)
    )
    if ids is not None:
        stmt = stmt.where(GameAccount.id.in_(ids))
    return list(await session.scalars(stmt))


async def run(
    maker: async_sessionmaker[AsyncSession],
    post: Post,
    *,
    ids: set[int] | None = None,
    gap: float = GAP_SECONDS,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    on_login_lost: LoginLost | None = None,
    on_results: ResultsReady | None = None,
) -> dict[str, int]:
    """Claim for every opted-in account (or just `ids`). Returns a summary."""
    summary = {"accounts": 0, "claimed": 0, "login_refused": 0}
    claimed: list[Claimed] = []
    async with maker() as session:
        accounts = await opted_in(session, ids)
        for n, account in enumerate(accounts):
            if n:
                await sleep(gap)
            summary["accounts"] += 1
            got = await claim_account(
                post, account.game_uid, account.game_uuid,
                owner=account.owner.discord_id, label=account.label, gap=gap, sleep=sleep,
            )
            state.last[account.id] = (datetime.now(UTC), got)
            if got.login_refused:
                summary["login_refused"] += 1
                newly = account.login_failed_at is None
                account.login_failed_at = datetime.now(UTC)
                await session.commit()
                if newly and on_login_lost is not None:
                    try:
                        await on_login_lost(account)
                    except Exception:
                        log.exception("could not tell game account %s its login ran out",
                                      account.id)
                continue
            if account.login_failed_at is not None:
                account.login_failed_at = None      # the token works again
                await session.commit()
            if got.anything:
                summary["claimed"] += 1
                claimed.append(got)
            if got.problems:
                # Task ids and store codes only: never the request.
                log.warning("store claims for account %s: %s", account.id,
                            "; ".join(got.problems))
    if claimed and on_results is not None:
        by_owner: dict[int, list[Claimed]] = {}
        for got in claimed:
            by_owner.setdefault(got.owner, []).append(got)
        try:
            await on_results(by_owner)
        except Exception:
            log.exception("could not report store claims")
    return summary


async def set_auto_claim(
    session: AsyncSession, *, discord_id: int, username: str | None, on: bool,
    game_uid: str | None = None,
) -> list[GameAccount]:
    """Turn daily claims on or off for one of the caller's accounts, or all of them.

    Returns the accounts changed (only those with a login can be turned on).
    """
    stmt = (
        select(GameAccount)
        .join(AppUser, AppUser.id == GameAccount.owner_id)
        .where(AppUser.discord_id == discord_id)
        .order_by(GameAccount.id)
    )
    if game_uid is not None:
        stmt = stmt.where(GameAccount.game_uid == game_uid)
    changed = []
    for account in await session.scalars(stmt):
        if on and not account.game_uuid:
            continue
        account.auto_claim = on
        changed.append(account)
        session.add(AuditLog(
            actor_discord_id=discord_id, actor_name=username,
            action="autoclaim.on" if on else "autoclaim.off",
            entity="game_account", entity_id=account.game_uid,
            detail={"game_uid": account.game_uid, "name": account.name},
        ))
    await session.commit()
    return changed


# ------------------------------------------------------------- the one run

@dataclass
class RunState:
    running: bool = False
    task: asyncio.Task | None = None
    # Accounts asked for while a run was going; None in the set's place = everyone.
    pending: set[int] | None = field(default_factory=set)
    again: bool = False
    summary: dict[str, int] = field(default_factory=dict)
    # Last result per account id, for `/autoclaim status`. Gone on restart.
    last: dict[int, tuple[datetime, Claimed]] = field(default_factory=dict)


state = RunState()
# Set by the bot once it is up.
login_lost: LoginLost | None = None
results_ready: ResultsReady | None = None


async def _guarded(maker: async_sessionmaker[AsyncSession], ids: set[int] | None) -> None:
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            while True:
                state.again = False
                state.summary = await run(
                    maker, http_post(client), ids=ids,
                    on_login_lost=login_lost, on_results=results_ready,
                )
                if not state.again:
                    break
                ids, state.pending = state.pending, set()
    except Exception:
        log.exception("store-claim run failed")
    finally:
        state.running = False


def request_run(
    maker: async_sessionmaker[AsyncSession] | None = None, ids: set[int] | None = None
) -> bool:
    """Start a run (for `ids`, or every opted-in account), or queue it after the current one."""
    if state.running:
        state.again = True
        if ids is None or state.pending is None:
            state.pending = None
        else:
            state.pending |= ids
        return False
    state.running = True
    state.pending = set()
    # Kept on the state: the loop only holds a weak reference to a task.
    state.task = asyncio.create_task(_guarded(maker or get_sessionmaker(), ids))
    return True

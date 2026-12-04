"""Redeeming gift codes on the game's own site.

The site's "exchange center" is one GET: the account's game id, the code, and
the login token (`uuid`) that the site issues when someone scans its QR code
with the game. The id also goes in a `userToken` header. A token the site does
not know answers `{"code": 10006}`; everything else answers `{"errorCode": ...}`.

Nothing here logs or stores the request, which carries the token. What is kept
is the site's own `message`.

One run at a time, started by an admin, by a new code in a watched channel,
by a fresh login, or every few hours for whatever is still owed. The site
rate-limits a little (E009, which clears in about six seconds), so calls are
spaced out and a run takes roughly six seconds per call. That is why it runs
in the background rather than inside the request that started it.
"""
from __future__ import annotations

import asyncio
import enum
import logging
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from .db import get_sessionmaker
from .models import GameAccount, GiftCode, GiftCodeRedemption, GiftCodeStatus, RedemptionState

log = logging.getLogger(__name__)

REDEEM_URL = "https://giftcenter.darkwar-survival.com/code.php"
COOLDOWN_SECONDS = 6.0
# Calls per account per code before an unknown code or a system error is left alone.
MAX_ATTEMPTS = 3
# An account in either of these is done with the code: it is never called for again.
FINAL = {RedemptionState.REDEEMED.value, RedemptionState.ALREADY.value}


class Outcome(enum.StrEnum):
    """What one call to the site came to."""

    OK = "ok"
    ALREADY = "already"
    NOT_FOUND = "not_found"
    EXPIRED = "expired"
    EXHAUSTED = "exhausted"
    COOLDOWN = "cooldown"
    LOGIN = "login"        # the site does not accept this account's token
    ERROR = "error"


_BY_CODE = {
    "ok": Outcome.OK,
    "E004": Outcome.NOT_FOUND,
    "E005": Outcome.EXPIRED,
    "E006": Outcome.ALREADY,
    "E007": Outcome.EXHAUSTED,
    "E009": Outcome.COOLDOWN,
}
_STATE = {
    Outcome.OK: RedemptionState.REDEEMED,
    Outcome.ALREADY: RedemptionState.ALREADY,
    Outcome.NOT_FOUND: RedemptionState.NOT_FOUND,
    Outcome.EXPIRED: RedemptionState.EXPIRED,
    Outcome.EXHAUSTED: RedemptionState.EXHAUSTED,
    Outcome.ERROR: RedemptionState.ERROR,
}
_LOGIN_REFUSED = 10006


def interpret(body: object) -> tuple[Outcome, str]:
    """Read the site's answer. Anything unrecognised is an error, kept verbatim."""
    if not isinstance(body, dict):
        return Outcome.ERROR, "unreadable response"
    message = str(body.get("message") or "")[:200]
    if body.get("code") == _LOGIN_REFUSED:
        return Outcome.LOGIN, message
    # E001-E003 and E008 are the site's own system errors, so they land here too.
    outcome = _BY_CODE.get(body.get("errorCode"), Outcome.ERROR)
    return outcome, message or str(body.get("errorCode") or "")


Caller = Callable[[str, str, str], Awaitable[tuple[Outcome, str]]]
# Told about a game account whose login the site has just stopped accepting.
LoginLost = Callable[[GameAccount], Awaitable[None]]


@dataclass(frozen=True)
class Result:
    """How one call went, for the owner's report."""

    owner: int          # Discord id of the account's owner
    account: str        # the game account's name, or its id
    code: str
    outcome: Outcome
    message: str


# Told, once a run ends, how each call went, grouped by the owner's Discord id.
ResultsReady = Callable[[dict[int, list[Result]]], Awaitable[None]]
# Posts a code that works in the alliance channel; returns the message id.
Announce = Callable[[GiftCode], Awaitable[int | None]]
# Marks the post of a code that has just closed.
Closed = Callable[[GiftCode], Awaitable[None]]


def http_caller(client: httpx.AsyncClient) -> Caller:
    async def call(uid: str, uuid: str, code: str) -> tuple[Outcome, str]:
        try:
            resp = await client.get(
                REDEEM_URL,
                params={"uid": uid, "code": code, "uuid": uuid, "fromkoc": ""},
                headers={"userToken": uid},
            )
            body = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            # The class name only: some httpx messages quote the URL, token and all.
            return Outcome.ERROR, f"request failed ({type(exc).__name__})"
        return interpret(body)

    return call


async def eligible_accounts(session: AsyncSession) -> list[GameAccount]:
    """Every game account that wants its codes redeemed and can be."""
    stmt = (
        select(GameAccount)
        .options(selectinload(GameAccount.owner))
        .where(GameAccount.auto_redeem.is_(True), GameAccount.game_uuid.is_not(None))
        .order_by(GameAccount.id)
    )
    return list(await session.scalars(stmt))


def is_owed(row: GiftCodeRedemption | None) -> bool:
    """Whether the account still has a call coming for a code it has a row for."""
    return row is None or (row.state not in FINAL and row.attempts < MAX_ATTEMPTS)


async def run(
    maker: async_sessionmaker[AsyncSession],
    caller: Caller,
    *,
    cooldown: float = COOLDOWN_SECONDS,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    on_login_lost: LoginLost | None = None,
    on_results: ResultsReady | None = None,
    on_working: Announce | None = None,
    on_closed: Closed | None = None,
) -> dict[str, int]:
    """Redeem every live code for every account that is owed one.

    Newest code first: a first-come-first-served code is the one that can run out
    while we work. A code the site calls expired or used up is closed for all
    accounts and the run moves on. Each call is committed as it lands, so a run
    that dies halfway loses nothing it had already done.

    An account whose login the site refuses is told once, through
    `on_login_lost`, when it goes from working to refused; a later run that
    finds it still refused says nothing more. Everything else the site answered
    goes to `on_results` at the end, grouped by owner, so each person hears
    once per run what happened to their accounts.

    The first time a code redeems for anyone it goes to `on_working`, to be
    posted for the alliance, once; a posted code that closes goes to
    `on_closed`, so the post can say so.
    """
    results: list[Result] = []
    summary: Counter[str] = Counter()
    async with maker() as session:
        codes = list(
            await session.scalars(
                select(GiftCode)
                .where(GiftCode.status == GiftCodeStatus.ACTIVE.value)
                .order_by(GiftCode.id.desc())
            )
        )
        accounts = await eligible_accounts(session)
        refused: set[int] = set()
        called = False

        for code in codes:
            rows = {
                r.account_id: r
                for r in await session.scalars(
                    select(GiftCodeRedemption).where(GiftCodeRedemption.code_id == code.id)
                )
            }
            for account in accounts:
                row = rows.get(account.id)
                if account.id in refused or not is_owed(row):
                    continue
                if called:
                    await sleep(cooldown)
                called = True

                outcome, message = await caller(account.game_uid, account.game_uuid, code.code)
                if outcome is Outcome.COOLDOWN:
                    await sleep(cooldown * 2)
                    outcome, message = await caller(
                        account.game_uid, account.game_uuid, code.code
                    )

                now = datetime.now(UTC)
                if outcome is Outcome.LOGIN:
                    newly = account.login_failed_at is None
                    account.login_failed_at = now
                    refused.add(account.id)
                    summary["login_refused"] += 1
                    await session.commit()
                    if newly and on_login_lost is not None:
                        try:
                            await on_login_lost(account)
                        except Exception:
                            log.exception("could not tell game account %s its login ran out",
                                          account.id)
                    continue
                if outcome is Outcome.COOLDOWN:
                    # Still rate-limited: not the code's fault, so no attempt is spent.
                    summary["cooldown"] += 1
                    continue

                if row is None:
                    row = GiftCodeRedemption(code_id=code.id, account_id=account.id, attempts=0)
                    session.add(row)
                    rows[account.id] = row
                row.state = _STATE[outcome].value
                row.attempts += 1
                row.response = message or None
                row.last_attempt_at = now
                account.login_failed_at = None     # the token worked
                summary[outcome.value] += 1
                results.append(Result(
                    account.owner.discord_id, account.label, code.code, outcome, message
                ))

                if outcome in (Outcome.EXPIRED, Outcome.EXHAUSTED):
                    code.status = _STATE[outcome].value
                    code.closed_response = message or None
                    code.closed_at = now
                    summary["codes_closed"] += 1
                    await session.commit()
                    if code.announce_message_id is not None and on_closed is not None:
                        await _quietly(on_closed(code), "mark the post of", code.code)
                    break
                await session.commit()
                if outcome is Outcome.OK and code.announced_at is None and on_working:
                    await _announce(session, code, on_working)
    if results and on_results is not None:
        by_owner: dict[int, list[Result]] = {}
        for result in results:
            by_owner.setdefault(result.owner, []).append(result)
        try:
            await on_results(by_owner)
        except Exception:
            log.exception("could not report gift-code results")
    return dict(summary)


async def _quietly(call: Awaitable[object], what: str, code: str) -> object:
    """A post the run can live without: logged if it fails, never raised."""
    try:
        return await call
    except Exception:
        log.exception("could not %s gift code %s", what, code)
        return None


# Posting is one at a time: start-up and the end of a run both catch up, and
# without this they each found the same unposted codes and posted them twice.
_posting = asyncio.Lock()


async def _announce(session: AsyncSession, code: GiftCode, post: Announce) -> None:
    async with _posting:
        await session.refresh(code, ["announced_at"])
        if code.announced_at is not None:
            return                          # posted meanwhile by the other caller
        message_id = await _quietly(post(code), "post", code.code)
        if message_id is not None:
            code.announced_at = datetime.now(UTC)
            code.announce_message_id = message_id
            await session.commit()


async def announce_backlog(maker: async_sessionmaker[AsyncSession], post: Announce) -> int:
    """Post every live code that has worked for someone and is not posted yet.

    Catches up on codes that worked before posting existed, or whose post
    failed. Returns how many were posted.
    """
    posted = 0
    async with maker() as session:
        worked = (
            select(GiftCodeRedemption.code_id)
            .where(GiftCodeRedemption.state == RedemptionState.REDEEMED.value)
        )
        codes = list(await session.scalars(
            select(GiftCode)
            .where(
                GiftCode.status == GiftCodeStatus.ACTIVE.value,
                GiftCode.announced_at.is_(None),
                GiftCode.id.in_(worked),
            )
            .order_by(GiftCode.id)
        ))
        for code in codes:
            await _announce(session, code, post)
            posted += code.announced_at is not None
    return posted


# ------------------------------------------------------------- the one run
#
# Module state, because there is one app process. A second would also hold a
# second Discord session, which the deployment already forbids.

@dataclass
class RunState:
    running: bool = False
    started_at: datetime | None = None
    finished_at: datetime | None = None
    summary: dict[str, int] = field(default_factory=dict)
    error: str | None = None
    task: asyncio.Task | None = None
    # A run was asked for while one was going: go round once more at the end,
    # so a code posted mid-run is not left waiting for the next timer.
    again: bool = False


state = RunState()
# Set by the bot once it is up: how an account hears its login ran out.
login_lost: LoginLost | None = None
# And how each person hears what a run did for them.
results_ready: ResultsReady | None = None
# And how a code that works reaches the alliance channel, and its post is marked closed.
announce: Announce | None = None
announce_closed: Closed | None = None


async def _guarded(maker: async_sessionmaker[AsyncSession]) -> None:
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            while True:
                state.again = False
                state.summary = await run(
                    maker, http_caller(client), on_login_lost=login_lost,
                    on_results=results_ready, on_working=announce, on_closed=announce_closed,
                )
                if announce is not None:
                    await announce_backlog(maker, announce)
                if not state.again:
                    break
    except Exception:
        log.exception("gift-code run failed")
        state.error = "The run stopped on an error. The server log has the details."
    finally:
        state.running = False
        state.finished_at = datetime.now(UTC)


def start(maker: async_sessionmaker[AsyncSession] | None = None) -> bool:
    """Begin a run in the background. False if one is already going."""
    if state.running:
        return False
    state.running = True
    state.started_at = datetime.now(UTC)
    state.finished_at = None
    state.summary = {}
    state.error = None
    # Kept on the state: the loop only holds a weak reference to a task.
    state.task = asyncio.create_task(_guarded(maker or get_sessionmaker()))
    return True


def request_run(maker: async_sessionmaker[AsyncSession] | None = None) -> bool:
    """Start a run, or, if one is going, have it go round once more. True if started."""
    if state.running:
        state.again = True
        return False
    return start(maker)

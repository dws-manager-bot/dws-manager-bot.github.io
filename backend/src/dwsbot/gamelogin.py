"""Logging in to the game's store by QR, the way its own page does.

The store (darkwar-survival.com, "Official Mall") logs a player in without a
password: `getindex.php` hands out a fresh token, the page shows that token as
a QR code, and the player scans it with the game, which authorises it. Until
then `getuser.php?uuid=<token>` answers `code: -1`; afterwards `code: 0` with
the account, whose game id it calls `token`. The store's page polls every two
seconds and gives up after five minutes, and so does this.

The authorised token is what the gift-code site wants as `uuid` beside the game
id, which is why it is kept: it is a credential, and nothing here logs it. On a
phone, where there is no second screen to scan, the store opens the game with
`darkwarapp://login?token=…` instead; `phone_link` points at a page of our own
that does the same.

Read from the store's own script on 2026-12-04 (assets_v2026-12-3).
"""
from __future__ import annotations

import asyncio
import io
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx
import segno
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from .models import AppUser, AuditLog, GameAccount

STORE = "https://pay.darkwar-survival.com/"
LOGIN_SECONDS = 300
POLL_SECONDS = 2.0
_TOKEN = re.compile(r"^[A-Za-z0-9-]{16,64}$")
# The store answers a browser; it has not been seen to care, but there is no
# reason to look like anything else.
HEADERS = {"Origin": "https://darkwar-survival.com", "Referer": "https://darkwar-survival.com/"}


class LoginError(Exception):
    """The store would not hand out a login, or refused the one it handed out."""


class AccountTaken(Exception):
    """That game account already belongs to someone else's Discord account."""

    def __init__(self, holder: str | None) -> None:
        super().__init__(holder or "another account")
        self.holder = holder


@dataclass(frozen=True)
class Account:
    uid: str
    name: str


async def new_token(client: httpx.AsyncClient) -> str:
    """A fresh login token, to be shown as a QR code and scanned in the game."""
    try:
        body = (await client.post(STORE + "getindex.php", json={}, headers=HEADERS)).json()
    except (httpx.HTTPError, ValueError) as exc:
        raise LoginError(f"the store did not answer ({type(exc).__name__})") from None
    token = body.get("token") if isinstance(body, dict) else None
    if not isinstance(token, str) or not _TOKEN.match(token):
        raise LoginError("the store did not hand out a login")
    return token


async def check(client: httpx.AsyncClient, token: str) -> Account | None:
    """None while nobody has scanned the token; the account once someone has."""
    body = (
        await client.get(STORE + "getuser.php", params={"uuid": token}, headers=HEADERS)
    ).json()
    code = body.get("code") if isinstance(body, dict) else None
    if isinstance(code, int) and code < 0:
        return None
    if code == 0:
        result = body.get("result") or {}
        uid = str(result.get("token") or "")
        if not uid.isdigit():
            raise LoginError("the store logged in an account without a game id")
        return Account(uid=uid, name=str(result.get("name") or ""))
    raise LoginError(f"the store refused the login ({code})")


async def wait_for_scan(
    client: httpx.AsyncClient,
    token: str,
    *,
    seconds: float = LOGIN_SECONDS,
    interval: float = POLL_SECONDS,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> Account | None:
    """Poll until the token is scanned (the account) or time runs out (None)."""
    deadline = clock() + seconds
    while True:
        try:
            account = await check(client, token)
        except (httpx.HTTPError, ValueError):
            account = None      # a dropped poll; the store's page shrugs these off too
        if account is not None:
            return account
        if clock() >= deadline:
            return None
        await sleep(interval)


def qr_png(token: str) -> bytes:
    """The token as a QR code, the same content the store's own QR carries."""
    out = io.BytesIO()
    segno.make(token, error="m").save(out, kind="png", scale=8, border=3)
    return out.getvalue()


def phone_link(frontend_url: str, token: str) -> str:
    """Our page that opens the game to authorise the token, for a phone.

    The token goes after the `#`, which a browser never sends, so it reaches
    neither GitHub Pages nor any log on the way.
    """
    return f"{frontend_url.rstrip('/')}/game-login/#{token}"


MAX_ACCOUNTS = 10


class TooMany(Exception):
    """The Discord account already holds MAX_ACCOUNTS game accounts."""


async def link_account(
    session: AsyncSession, *, discord_id: int, username: str | None, account: Account, token: str
) -> tuple[GameAccount, bool]:
    """Add the scanned game account to the Discord account that asked, or refresh its login.

    Returns the game account and whether it was new. One game account belongs
    to one Discord account; one Discord account may hold several game accounts.
    """
    existing = await session.scalar(
        select(GameAccount)
        .options(selectinload(GameAccount.owner))
        .where(GameAccount.game_uid == account.uid)
    )
    if existing is not None and existing.owner.discord_id != discord_id:
        raise AccountTaken(existing.owner.username)

    owner = await session.scalar(select(AppUser).where(AppUser.discord_id == discord_id))
    if owner is None:
        owner = AppUser(discord_id=discord_id, username=username)
        session.add(owner)
        await session.flush()

    added = existing is None
    if added:
        held = await session.scalar(
            select(func.count()).select_from(GameAccount).where(GameAccount.owner_id == owner.id)
        )
        if held >= MAX_ACCOUNTS:
            raise TooMany()
        existing = GameAccount(owner_id=owner.id, game_uid=account.uid)
        session.add(existing)
    existing.name = account.name or existing.name
    existing.game_uuid = token
    existing.login_failed_at = None
    existing.auto_redeem = True
    # The game id and name only: the token is a credential and stays out of the history.
    session.add(AuditLog(
        actor_discord_id=discord_id, actor_name=username, action="giftcode.login",
        entity="game_account", entity_id=account.uid,
        detail={"game_uid": account.uid, "name": account.name, "added": added},
    ))
    await session.commit()
    return existing, added


async def accounts_of(session: AsyncSession, discord_id: int) -> list[GameAccount]:
    return list(await session.scalars(
        select(GameAccount)
        .join(AppUser, AppUser.id == GameAccount.owner_id)
        .where(AppUser.discord_id == discord_id)
        .order_by(GameAccount.id)
    ))


async def remove_account(session: AsyncSession, *, discord_id: int, game_uid: str) -> str | None:
    """Drop one of the caller's game accounts. Returns its label, or None if not theirs."""
    for account in await accounts_of(session, discord_id):
        if account.game_uid == game_uid:
            label = account.label
            await session.delete(account)
            session.add(AuditLog(
                actor_discord_id=discord_id, action="giftcode.remove", entity="game_account",
                entity_id=game_uid, detail={"game_uid": game_uid, "name": account.name},
            ))
            await session.commit()
            return label
    return None

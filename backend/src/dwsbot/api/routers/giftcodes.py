"""Gift codes: the list, the game accounts they are redeemed for, and the run itself.

Admins only. Game accounts are added by their owners scanning /giftcode login;
here an admin can pause, resume or drop one. The login token is never sent
back: the list says only whether there is one.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from ... import giftcodes
from ...models import GameAccount, GiftCode, GiftCodeStatus
from ...schemas import (
    GiftAccountOut,
    GiftAccountUpdate,
    GiftCodeCreate,
    GiftCodeOut,
    GiftRunOut,
    RedemptionOut,
)
from ..deps import AdminUser, DbSession, write_audit

router = APIRouter(prefix="/giftcodes", tags=["gift codes"])


def _account_out(account: GameAccount) -> GiftAccountOut:
    return GiftAccountOut(
        id=account.id,
        discord_id=account.owner.discord_id,
        username=account.owner.username,
        game_uid=account.game_uid,
        name=account.name,
        auto_redeem=account.auto_redeem,
        has_login=bool(account.game_uuid),
        login_failed_at=account.login_failed_at,
    )


def _run_out() -> GiftRunOut:
    s = giftcodes.state
    return GiftRunOut(
        running=s.running,
        started_at=s.started_at,
        finished_at=s.finished_at,
        summary=s.summary,
        error=s.error,
    )


# ------------------------------------------------------------------ accounts

async def _account(session, account_id: int) -> GameAccount:
    account = await session.scalar(
        select(GameAccount).options(selectinload(GameAccount.owner))
        .where(GameAccount.id == account_id)
    )
    if account is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such game account")
    return account


@router.get("/accounts", response_model=list[GiftAccountOut],
            summary="Every game account set up by /giftcode login, with its owner")
async def list_accounts(session: DbSession, _: AdminUser):
    accounts = await session.scalars(
        select(GameAccount).options(selectinload(GameAccount.owner)).order_by(GameAccount.id)
    )
    return [_account_out(a) for a in accounts]


@router.patch("/accounts/{account_id}", response_model=GiftAccountOut,
              summary="Pause or resume redeeming for one game account")
async def update_account(
    account_id: int, payload: GiftAccountUpdate, session: DbSession, user: AdminUser
):
    account = await _account(session, account_id)
    if payload.auto_redeem and not account.game_uuid:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This account has no login: its owner has to scan /giftcode login first",
        )
    account.auto_redeem = payload.auto_redeem
    # The token is deliberately absent from the audit trail.
    await write_audit(
        session, user, "giftcode.account", "game_account", account.id,
        {"name": account.label, "game_uid": account.game_uid, "auto_redeem": account.auto_redeem},
    )
    await session.commit()
    return _account_out(account)


@router.delete("/accounts/{account_id}", status_code=status.HTTP_204_NO_CONTENT,
               summary="Drop a game account, its login and its redemption history")
async def delete_account(account_id: int, session: DbSession, user: AdminUser):
    account = await _account(session, account_id)
    await write_audit(
        session, user, "giftcode.account.delete", "game_account", account.id,
        {"name": account.label, "game_uid": account.game_uid},
    )
    await session.delete(account)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ----------------------------------------------------------------------- run

@router.get("/run", response_model=GiftRunOut, summary="Is a run going, and how did the last end")
async def run_status(_: AdminUser):
    return _run_out()


@router.post("/run", response_model=GiftRunOut, status_code=status.HTTP_202_ACCEPTED,
             summary="Redeem the live codes for every account that has asked for it")
async def start_run(session: DbSession, user: AdminUser):
    if giftcodes.state.running:
        raise HTTPException(status.HTTP_409_CONFLICT, "A run is already going")
    if not await giftcodes.eligible_accounts(session):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "No game account is set up yet: someone has to scan /giftcode login first",
        )
    live = await session.scalar(
        select(func.count()).select_from(GiftCode).where(
            GiftCode.status == GiftCodeStatus.ACTIVE.value
        )
    )
    if not live:
        raise HTTPException(status.HTTP_409_CONFLICT, "There are no live codes to redeem")

    await write_audit(session, user, "giftcode.run", "giftcode", None, {"codes": live})
    await session.commit()
    if not giftcodes.start():
        raise HTTPException(status.HTTP_409_CONFLICT, "A run is already going")
    return _run_out()


# --------------------------------------------------------------------- codes

@router.get("", response_model=list[GiftCodeOut], summary="Every code, newest first")
async def list_codes(session: DbSession, _: AdminUser):
    codes = list(
        await session.scalars(
            select(GiftCode)
            .options(selectinload(GiftCode.redemptions))
            .order_by(GiftCode.id.desc())
        )
    )
    accounts = {
        a.id: a for a in await session.scalars(
            select(GameAccount).options(selectinload(GameAccount.owner))
        )
    }
    eligible = await giftcodes.eligible_accounts(session)

    out = []
    for code in codes:
        by_account = {r.account_id: r for r in code.redemptions}
        live = code.status == GiftCodeStatus.ACTIVE.value
        item = GiftCodeOut.model_validate(code)
        item.redeemed = sum(1 for r in code.redemptions if r.state in giftcodes.FINAL)
        item.waiting = (
            sum(1 for a in eligible if giftcodes.is_owed(by_account.get(a.id))) if live else 0
        )
        item.results = [
            RedemptionOut(
                account_id=r.account_id,
                name=accounts[r.account_id].label if r.account_id in accounts else None,
                owner=(accounts[r.account_id].owner.username
                       if r.account_id in accounts else None),
                state=r.state,
                attempts=r.attempts,
                response=r.response,
                last_attempt_at=r.last_attempt_at,
            )
            for r in code.redemptions
        ]
        out.append(item)
    return out


@router.post("", response_model=GiftCodeOut, status_code=status.HTTP_201_CREATED)
async def add_code(payload: GiftCodeCreate, session: DbSession, user: AdminUser):
    # Whether the site ignores case is unknown, so two spellings count as one code.
    clash = await session.scalar(
        select(GiftCode.id).where(func.lower(GiftCode.code) == payload.code.lower())
    )
    if clash is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{payload.code} is already in the list")

    code = GiftCode(
        code=payload.code,
        note=payload.note or None,
        source="manual",
        created_by_id=user.discord_id,
        created_by_name=user.username,
    )
    session.add(code)
    await session.flush()
    await write_audit(session, user, "giftcode.create", "giftcode", code.id, {"name": code.code})
    await session.commit()
    await session.refresh(code, ["redemptions"])
    out = GiftCodeOut.model_validate(code)
    out.waiting = len(await giftcodes.eligible_accounts(session))
    if out.waiting:
        giftcodes.request_run()      # straight away, as a code from Discord would be
    return out


@router.delete("/{code_id}", status_code=status.HTTP_204_NO_CONTENT,
               summary="For a code entered by mistake; its redemption history goes with it")
async def delete_code(code_id: int, session: DbSession, user: AdminUser):
    code = await session.get(GiftCode, code_id)
    if code is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such code")
    await write_audit(session, user, "giftcode.delete", "giftcode", code.id, {"name": code.code})
    await session.delete(code)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

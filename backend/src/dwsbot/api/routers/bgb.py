"""Black Gold Battlefield: recording a registration, and the cards it produces.

The roster is the game's, read off the Participants popup once registration
locks. An admin records it by marking the two-team spreadsheet this hands out,
and gets back the briefing cards the alliance is given — one per team, in each
of the fifteen languages the game ships BGB text for.

Admins only, like the rest of the backoffice.
"""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import delete, func, select

from ...bgb import cards, publish, sheet
from ...config import get_settings
from ...models import BgbEvent, BgbRegistration, Player
from ...schemas import (
    BgbCpChangeOut,
    BgbEventOut,
    BgbLanguageOut,
    BgbOutcomeOut,
    BgbPublishIn,
    BgbPublishOut,
    BgbResultApplyIn,
    BgbResultPreviewOut,
    BgbResultRowIn,
    BgbResultTeamOut,
    BgbRosterApplyIn,
    BgbRosterPreviewOut,
    BgbSeatOut,
    BgbSheetRowIn,
    BgbTeamOut,
)
from ...servertime import SERVER_TZ
from ..deps import AdminUser, DbSession, write_audit

router = APIRouter(prefix="/bgb", tags=["bgb"])

MAX_UPLOAD = 4 * 1024 * 1024
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

Team = Literal["A", "B"]


def _strongest_first(seats: list) -> list:
    return sorted(seats, key=lambda s: (-(s.bgb_cp or 0), s.name))


async def _event(session, event_id: int) -> BgbEvent:
    event = await session.get(BgbEvent, event_id)
    if event is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No roster has been recorded for that date")
    return event


async def _registrations(session, event_id: int, team: str | None = None) -> list[BgbRegistration]:
    stmt = select(BgbRegistration).where(BgbRegistration.event_id == event_id)
    if team:
        stmt = stmt.where(BgbRegistration.team == team)
    return _strongest_first(list(await session.scalars(stmt)))


@router.get("/languages", response_model=list[BgbLanguageOut],
            summary="The languages a card can be drawn in")
async def languages(_: AdminUser):
    return cards.LANGUAGES


@router.get("/events", response_model=list[BgbEventOut], summary="Battles already recorded")
async def list_events(session: DbSession, _: AdminUser):
    events = list(await session.scalars(select(BgbEvent).order_by(BgbEvent.battle_date.desc())))
    counts = await session.execute(
        select(BgbRegistration.event_id, BgbRegistration.team, BgbRegistration.role,
               func.count())
        .group_by(BgbRegistration.event_id, BgbRegistration.team, BgbRegistration.role)
    )
    tally: dict[int, dict[str, dict[str, int]]] = {}
    for event_id, team, role, count in counts:
        tally.setdefault(event_id, {sheet.STARTER: {}, sheet.SUBSTITUTE: {}})[role][team] = count
    return [
        BgbEventOut(
            id=event.id, battle_date=event.battle_date, recorded_at=event.updated_at,
            results_at=event.results_at, published_at=event.published_at,
            thread_url=(publish.thread_url(get_settings().guild_id, event.thread_id)
                        if event.thread_id else None),
            starters=tally.get(event.id, {}).get(sheet.STARTER, {}),
            substitutes=tally.get(event.id, {}).get(sheet.SUBSTITUTE, {}),
        )
        for event in events
    ]


@router.get("/template.xlsx", summary="One sheet per team, every member on both")
async def template(session: DbSession, _: AdminUser):
    players = list(await session.scalars(select(Player).where(Player.active.is_(True))))
    book = sheet.build_template(players, dt.date.today())
    stamp = dt.date.today().isoformat()
    return Response(
        content=book, media_type=XLSX,
        headers={"Content-Disposition": f'attachment; filename="pou-bgb-roster-{stamp}.xlsx"'},
    )


@router.post("/roster/preview", response_model=BgbRosterPreviewOut,
             summary="The roster an uploaded sheet holds; writes nothing")
async def preview_roster(
    session: DbSession,
    _: AdminUser,
    file: Annotated[UploadFile, File()],
    battle_date: Annotated[dt.date, Form()],
):
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(status.HTTP_409_CONFLICT, "That file is larger than 4 MB.")
    rows, problems = sheet.read_workbook(data)
    players = list(await session.scalars(select(Player)))
    plan = sheet.plan_roster(rows, players)
    plan.problems = problems + plan.problems
    replaces = await session.scalar(
        select(func.count())
        .select_from(BgbRegistration)
        .join(BgbEvent)
        .where(BgbEvent.battle_date == battle_date)
    )
    return _preview(plan, rows, players, battle_date, replaces or 0)


@router.post("/roster/apply", response_model=BgbRosterPreviewOut,
             summary="Record a registration the person has looked at and agreed to")
async def apply_roster(payload: BgbRosterApplyIn, session: DbSession, user: AdminUser):
    players = list(await session.scalars(select(Player)))
    if sheet.fingerprint(players) != payload.fingerprint:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The member list changed while you were looking at this. Upload the file again.")
    rows = [sheet.SheetRow(**row.model_dump()) for row in payload.rows]
    plan = sheet.plan_roster(rows, players)
    if plan.problems:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, " ".join(plan.problems))

    event = await session.scalar(
        select(BgbEvent).where(BgbEvent.battle_date == payload.battle_date))
    if event is None:
        event = BgbEvent(battle_date=payload.battle_date)
        session.add(event)
        await session.flush()
    else:
        # Re-uploading a date replaces its roster; registration is a snapshot of
        # one moment, so a second reading of it supersedes the first rather than
        # adding to it.
        await session.execute(
            delete(BgbRegistration).where(BgbRegistration.event_id == event.id))

    for seat in plan.seats:
        session.add(BgbRegistration(
            event_id=event.id, team=seat.team, role=seat.role, name=seat.name,
            bgb_cp=seat.bgb_cp,
            # A mercenary is nobody's player, so the seat points at no row.
            player_id=uuid.UUID(seat.player_id) if seat.player_id else None))

    by_id = {str(p.id): p for p in players}
    read = dt.datetime.now(SERVER_TZ).date()
    for change in plan.cp_changes:
        by_id[change.player_id].bgb_cp = change.after
        by_id[change.player_id].mark_read(["bgb_cp"], read)

    counts = {t: {"starters": len(plan.of(t, sheet.STARTER)),
                  "substitutes": len(plan.of(t, sheet.SUBSTITUTE)),
                  "mercenaries": sum(1 for s in plan.seats if s.team == t and s.mercenary)}
              for t in sheet.TEAMS}
    summary = "BGB {}: {}".format(payload.battle_date, ", ".join(
        f"Team {t} {counts[t]['starters']}+{counts[t]['substitutes']}" for t in sheet.TEAMS))
    await write_audit(session, user, "bgb.roster", "bgb_event", str(event.id), {
        "name": summary,
        "battle_date": payload.battle_date.isoformat(),
        "uploaded_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "file": payload.file_name,
        "counts": counts,
        "cp_updated": len(plan.cp_changes),
    })
    await session.commit()
    fresh = list(await session.scalars(select(Player)))
    out = _preview(plan, rows, fresh, payload.battle_date, 0)
    out.event_id = event.id
    return out


@router.get("/events/{event_id}/card.png", summary="One team's briefing card")
async def card(
    event_id: int,
    session: DbSession,
    _: AdminUser,
    team: Annotated[Team, Query()],
    lang: Annotated[str, Query()] = "en",
):
    if lang not in cards.CODES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No card is drawn in “{lang}”")
    event = await _event(session, event_id)
    registrations = await _registrations(session, event_id, team)
    if not registrations:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Team {team} has nobody registered")
    png = cards.render(registrations, team, event.battle_date, lang)
    return Response(
        content=png, media_type="image/png",
        headers={"Content-Disposition":
                 f'inline; filename="{cards.file_name(team, lang)}"'},
    )


@router.get("/events/{event_id}/cards.zip", summary="Every card for a battle, zipped")
async def all_cards(event_id: int, session: DbSession, _: AdminUser):
    event = await _event(session, event_id)
    registrations = await _registrations(session, event_id)
    if not registrations:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nobody is registered for that battle")
    by_team = {t: [r for r in registrations if r.team == t] for t in sheet.TEAMS}
    stamp = event.battle_date.strftime("%Y%m%d")
    return Response(
        content=cards.render_all(by_team, event.battle_date),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="bgb-{stamp}-cards.zip"'},
    )


@router.get("/events/{event_id}", response_model=list[BgbTeamOut],
            summary="A recorded roster, team by team")
async def event_roster(event_id: int, session: DbSession, _: AdminUser):
    await _event(session, event_id)
    registrations = await _registrations(session, event_id)
    return [
        BgbTeamOut(
            team=team,
            starters=[_seat(r) for r in registrations
                      if r.team == team and r.role == sheet.STARTER],
            substitutes=[_seat(r) for r in registrations
                         if r.team == team and r.role == sheet.SUBSTITUTE],
            warnings=cards.warnings([r for r in registrations if r.team == team], team),
        )
        for team in sheet.TEAMS
        if any(r.team == team for r in registrations)
    ]


def _seat(registration: BgbRegistration) -> BgbSeatOut:
    return BgbSeatOut(
        registration_id=registration.id,
        player_id=str(registration.player_id) if registration.player_id else None,
        name=registration.name, team=registration.team, role=registration.role,
        bgb_cp=registration.bgb_cp, mercenary=registration.player_id is None,
        score=registration.score, participated=registration.participated)


def _preview(plan: sheet.Plan, rows: list, players: list, battle_date: dt.date,
             replaces: int) -> BgbRosterPreviewOut:
    teams = [
        BgbTeamOut(
            team=team,
            starters=[BgbSeatOut(**vars(s))
                      for s in _strongest_first(plan.of(team, sheet.STARTER))],
            substitutes=[BgbSeatOut(**vars(s))
                         for s in _strongest_first(plan.of(team, sheet.SUBSTITUTE))],
            warnings=cards.warnings(plan.of(team, sheet.STARTER)
                                    + plan.of(team, sheet.SUBSTITUTE), team),
        )
        for team in sheet.TEAMS
        if plan.of(team, sheet.STARTER) or plan.of(team, sheet.SUBSTITUTE)
    ]
    return BgbRosterPreviewOut(
        battle_date=battle_date, fingerprint=sheet.fingerprint(players),
        rows=[BgbSheetRowIn(**vars(r)) for r in rows], teams=teams,
        cp_changes=[BgbCpChangeOut(**vars(c)) for c in plan.cp_changes],
        problems=plan.problems, replaces=replaces,
    )


# --- the result -------------------------------------------------------------
#
# Recorded against the roster, because the game's result mail ranks both
# alliances together and only our own seats matter. The sheet is therefore the
# battle's own roster with a column to fill in, and cannot have rows added.

@router.get("/events/{event_id}/results/template.xlsx",
            summary="This battle's seats, with a column for what each scored")
async def result_template(event_id: int, session: DbSession, _: AdminUser):
    event = await _event(session, event_id)
    registrations = await _registrations(session, event_id)
    if not registrations:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nobody is registered for that battle")
    stamp = event.battle_date.strftime("%Y%m%d")
    return Response(
        content=sheet.build_result_template(registrations, event.battle_date),
        media_type=XLSX,
        headers={"Content-Disposition": f'attachment; filename="pou-bgb-result-{stamp}.xlsx"'},
    )


@router.post("/events/{event_id}/results/preview", response_model=BgbResultPreviewOut,
             summary="What an uploaded result would record; writes nothing")
async def preview_result(
    event_id: int,
    session: DbSession,
    _: AdminUser,
    file: Annotated[UploadFile, File()],
):
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(status.HTTP_409_CONFLICT, "That file is larger than 4 MB.")
    event = await _event(session, event_id)
    registrations = await _registrations(session, event_id)
    rows, problems = sheet.read_result_workbook(data)
    plan = sheet.plan_result(rows, registrations)
    plan.problems = problems + plan.problems
    return _result_preview(plan, rows, event, registrations)


@router.post("/events/{event_id}/results/apply", response_model=BgbResultPreviewOut,
             summary="Record a result the person has looked at and agreed to")
async def apply_result(
    event_id: int, payload: BgbResultApplyIn, session: DbSession, user: AdminUser,
):
    event = await _event(session, event_id)
    registrations = await _registrations(session, event_id)
    if sheet.result_fingerprint(registrations) != payload.fingerprint:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The roster changed while you were looking at this. Upload the file again.")
    rows = [sheet.ResultRow(**row.model_dump()) for row in payload.rows]
    plan = sheet.plan_result(rows, registrations)
    if plan.problems:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, " ".join(plan.problems))

    by_id = {r.id: r for r in registrations}
    for outcome in plan.outcomes:
        seat = by_id[outcome.registration_id]
        seat.score = outcome.score
        seat.participated = outcome.participated
    event.results_at = dt.datetime.now(dt.UTC)

    fought = sum(1 for o in plan.outcomes if o.participated)
    summary = (f"BGB {event.battle_date}: {fought} of {len(plan.outcomes)} fought, "
               f"{len(plan.no_shows)} starter no-show(s)")
    await write_audit(session, user, "bgb.result", "bgb_event", str(event.id), {
        "name": summary,
        "battle_date": event.battle_date.isoformat(),
        "uploaded_at": event.results_at.isoformat(timespec="seconds"),
        "file": payload.file_name,
        "counts": {t: {"fought": sum(1 for o in plan.of(t) if o.participated),
                       "absent": sum(1 for o in plan.of(t) if not o.listed),
                       "seats": len(plan.of(t))} for t in sheet.TEAMS},
        "no_shows": [o.name for o in plan.no_shows],
    })
    await session.commit()
    return _result_preview(plan, rows, event, registrations, recorded=True)


def _outcome(o) -> BgbOutcomeOut:
    return BgbOutcomeOut(
        registration_id=o.registration_id, name=o.name, team=o.team, role=o.role,
        bgb_cp=o.bgb_cp, score=o.score, participated=o.participated, listed=o.listed,
        no_show=o.no_show)


def _result_preview(plan: sheet.ResultPlan, rows: list, event: BgbEvent,
                    registrations: list, recorded: bool = False) -> BgbResultPreviewOut:
    teams = []
    for team in sheet.TEAMS:
        seats = plan.of(team)
        if not seats:
            continue
        # Strongest first, so the sheet reads like the ranking it came from.
        seats = sorted(seats, key=lambda o: (-(o.score or 0), o.name))
        teams.append(BgbResultTeamOut(
            team=team, outcomes=[_outcome(o) for o in seats],
            fought=sum(1 for o in seats if o.participated),
            listed_zero=sum(1 for o in seats if o.listed and not o.participated),
            absent=sum(1 for o in seats if not o.listed),
            total_score=sum(o.score or 0 for o in seats)))
    return BgbResultPreviewOut(
        event_id=event.id, battle_date=event.battle_date,
        fingerprint=sheet.result_fingerprint(registrations),
        rows=[BgbResultRowIn(**vars(r)) for r in rows], teams=teams,
        no_shows=[_outcome(o) for o in plan.no_shows],
        problems=plan.problems, recorded=recorded)


@router.post("/events/{event_id}/publish", response_model=BgbPublishOut,
             summary="Post this battle's cards to Discord, as a thread")
async def publish_cards(
    event_id: int, payload: BgbPublishIn, session: DbSession, user: AdminUser,
):
    """Create the thread and post every card, Team A and then Team B.

    Synchronous on purpose: thirty cards take a few seconds to draw and a few
    more to upload, and the admin would rather wait than press a button that
    says nothing and find out later that Discord refused halfway.
    """
    from ...discord_bot.bot import bot

    event = await _event(session, event_id)
    registrations = await _registrations(session, event_id)
    if not registrations:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nobody is registered for that battle")
    if event.thread_id and not payload.again:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "These cards are already posted. Posting again makes a second thread, which the "
            "alliance will see — confirm if that is what you want.")
    if not bot.is_ready():
        raise HTTPException(
            status.HTTP_409_CONFLICT, "The bot is not connected to Discord yet — try again")

    try:
        thread_id, messages, images = await publish.publish(
            bot, int(payload.channel_id), event, registrations)
    except Exception as exc:
        # 409 and not 502: Cloudflare replaces a 5xx body with its own error
        # page and drops the CORS headers, so the real reason never arrives.
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Discord refused the post: {exc}") from exc

    event.thread_id = thread_id
    event.published_at = dt.datetime.now(dt.UTC)
    url = publish.thread_url(get_settings().guild_id, thread_id)
    await write_audit(session, user, "bgb.publish", "bgb_event", str(event.id), {
        "name": f"BGB {event.battle_date}: posted {images} cards in {messages} messages",
        "battle_date": event.battle_date.isoformat(),
        "channel_id": str(payload.channel_id),
        "thread_id": str(thread_id),
        "thread_url": url,
    })
    await session.commit()
    return BgbPublishOut(thread_id=thread_id, thread_url=url, messages=messages,
                         images=images, published_at=event.published_at)

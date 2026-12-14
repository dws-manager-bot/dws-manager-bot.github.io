"""Pydantic request/response models for the backoffice API."""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from croniter import croniter
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
    field_validator,
    model_validator,
)

from .models import ScheduleKind

# A Discord snowflake is ~1.5e18, while JavaScript's Number.MAX_SAFE_INTEGER is
# only ~9.0e15. Sent as a JSON number it silently loses precision in the
# browser -- both on JSON.parse and on the way back -- which yields a valid
# looking but nonexistent channel id and an "Unknown Channel" from Discord.
# Kept as int server-side, always rendered as a string in JSON.
Snowflake = Annotated[
    int,
    PlainSerializer(str, return_type=str, when_used="json-unless-none"),
]

# A wall-clock time of day, "19:00".
HHMM = Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ------------------------------------------------------------- announcements

class AnnouncementBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    enabled: bool = True
    channel_id: Snowflake
    kind: ScheduleKind = ScheduleKind.CRON
    cron_expr: str | None = None
    interval_minutes: int | None = Field(None, ge=1)
    run_at: datetime | None = None
    timezone: str = "Asia/Seoul"
    title: str | None = Field(None, max_length=256)
    body: str = Field(..., min_length=1)
    use_embed: bool = True
    embed_color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    mention: str | None = None
    event_id: int | None = None
    lead_minutes: int = Field(0, ge=0, le=10080)

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, v: str) -> str:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown timezone: {v}") from exc
        return v


class AnnouncementCreate(AnnouncementBase):
    """Incoming payload. All the business rules live here, not on the base.

    They must not sit on AnnouncementBase, because AnnouncementOut inherits it:
    a rule like "run_at must be in the future" is true of new input but false
    of a row stored last week, and enforcing it on the way out turns every
    read of that row into a 500.
    """

    @model_validator(mode="after")
    def _schedule_is_complete(self):
        """Reject a schedule the scheduler would silently refuse to register."""
        if self.kind == ScheduleKind.CRON:
            if not self.cron_expr:
                raise ValueError("cron_expr is required when kind is 'cron'")
            if not croniter.is_valid(self.cron_expr):
                raise ValueError(f"invalid cron expression: {self.cron_expr}")
        elif self.kind == ScheduleKind.INTERVAL and not self.interval_minutes:
            raise ValueError("interval_minutes is required when kind is 'interval'")
        elif self.kind == ScheduleKind.ROTATION:
            if not self.interval_minutes:
                raise ValueError("interval_minutes is required when kind is 'rotation'")
            # Stored as minutes, but a rotation repeats in whole days: anything
            # else would be an interval wearing the wrong name.
            if self.interval_minutes % 1440:
                raise ValueError("a rotation must be a whole number of days")
            if not self.run_at:
                raise ValueError("run_at is required when kind is 'rotation': it is the first post")
        elif self.kind == ScheduleKind.ONCE:
            if not self.run_at:
                raise ValueError("run_at is required when kind is 'once'")
            # The scheduler will not register a one-shot whose moment has
            # passed, which looked like a silent no-op in the UI.
            if self.run_at <= datetime.now(UTC):
                raise ValueError("run_at must be in the future")
        elif self.kind == ScheduleKind.EVENT and not self.event_id:
            raise ValueError("event_id is required when kind is 'event'")
        return self


class AnnouncementUpdate(AnnouncementCreate):
    pass


class AnnouncementOut(ORMModel, AnnouncementBase):
    """Outgoing representation: field shapes only, no business rules."""

    id: int
    last_fired_at: datetime | None = None
    last_error: str | None = None
    fire_count: int = 0
    created_by_name: str | None = None
    updated_by_name: str | None = None
    # When the bot will post. Filled from the live scheduler, or derived from
    # the linked event for kind="event".
    next_run_at: datetime | None = None
    # For kind="event" only: when the event itself begins. next_run_at is this
    # minus lead_minutes, and showing both is what makes the offset legible —
    # a lone "21:30" reads as the event's own start time.
    event_starts_at: datetime | None = None


# -------------------------------------------------------------------- events

# The alliance pages' languages other than English (frontend/src/i18n/languages.js):
# an event name can be given in each. English is the event's own `name`.
EVENT_NAME_LANGUAGES = frozenset({
    "ko", "ja", "zh-Hans", "zh-Hant", "de", "fr", "it", "es", "pt", "ru", "tr", "ar",
    "th", "vi", "id",
})
EVENT_NAME_MAX = 120


class EventBase(BaseModel):
    key: str = Field(..., min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9\-_]*$")
    name: str = Field(..., min_length=1, max_length=EVENT_NAME_MAX)
    description: str | None = None
    enabled: bool = True
    schedule_type: str = Field("weekly", pattern=r"^(weekly|rotation|fixed)$")
    weekdays: list[int] | None = None
    rotation_days: int | None = Field(None, ge=1, le=365)
    reference_date: datetime | None = None
    fixed_dates: list[str] | None = None
    start_time: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    # Rotation only: runs take turns at start_time, then these. See the model.
    alternate_times: list[HHMM] | None = Field(None, max_length=6)
    # A different start on given weekdays: {6: "19:00"} for Sundays (0=Mon).
    weekday_times: dict[int, HHMM] | None = None
    duration_minutes: int = Field(60, ge=1)
    timezone: str = "Asia/Seoul"
    signup_enabled: bool = False

    @field_validator("weekdays")
    @classmethod
    def _valid_weekdays(cls, v):
        if v and any(d < 0 or d > 6 for d in v):
            raise ValueError("weekdays must be 0 (Monday) through 6 (Sunday)")
        return v

    @field_validator("alternate_times", "weekday_times")
    @classmethod
    def _empty_is_none(cls, v):
        return v or None

    @field_validator("weekday_times")
    @classmethod
    def _valid_weekday_times(cls, v):
        if v and any(d < 0 or d > 6 for d in v):
            raise ValueError("weekday_times days must be 0 (Monday) through 6 (Sunday)")
        return v

    # Structural, like the rules above: what a definition must look like, true of
    # a stored row as much as of new input, so EventOut can inherit them.
    @model_validator(mode="after")
    def _schedule_is_complete(self):
        if self.schedule_type == "weekly" and not self.weekdays:
            raise ValueError("weekdays is required when schedule_type is 'weekly'")
        if self.schedule_type == "rotation" and not (self.rotation_days and self.reference_date):
            raise ValueError("rotation_days and reference_date are required for 'rotation'")
        if self.schedule_type == "fixed" and not self.fixed_dates:
            raise ValueError("fixed_dates is required when schedule_type is 'fixed'")
        if self.alternate_times:
            if self.schedule_type != "rotation":
                raise ValueError(
                    "alternating times need a rotation: they count from its reference date"
                )
            if not self.start_time:
                raise ValueError("alternating times need a start time to alternate with")
            turns = [self.start_time, *self.alternate_times]
            if len(set(turns)) != len(turns):
                raise ValueError(
                    "each alternating time must differ from the start time and the others"
                )
        return self


class SchedulePreviewIn(BaseModel):
    """Just the scheduling half of an announcement, for the 'when' preview."""

    kind: ScheduleKind = ScheduleKind.CRON
    cron_expr: str | None = None
    interval_minutes: int | None = Field(None, ge=1)
    run_at: datetime | None = None
    timezone: str = "Asia/Seoul"


class SchedulePreviewOut(BaseModel):
    description: str
    next_runs: list[datetime] = []
    error: str | None = None


class OccurrenceOut(BaseModel):
    """One upcoming occurrence, after moves and skips are applied."""

    starts_at: datetime
    original_starts_at: datetime
    moved: bool = False
    note: str | None = None
    instance_id: int | None = None


class UpcomingOut(BaseModel):
    """One occurrence on the members' Events page, moves and skips applied."""

    event_id: int
    key: str
    name: str
    starts_at: datetime
    duration_minutes: int
    moved: bool = False
    note: str | None = None
    # Which of the page's colors the event takes: its place among the enabled
    # events in id order, so every member sees the same color for it whatever
    # dates they are looking at.
    color: int = 0
    # The name in the reader's language where the admins gave one; else `name`.
    name_i18n: dict[str, str] | None = None


class OccurrenceOverrideIn(BaseModel):
    """Move or skip one date without touching the recurrence rule.

    `starts_at` of None means skip this occurrence entirely.
    """

    original_starts_at: datetime
    starts_at: datetime | None = None
    note: str | None = Field(None, max_length=200)


class EventCreate(EventBase):
    # Input rules only, so here and not on EventBase: a stored row is read back
    # through EventOut whatever the language list says by then.
    name_i18n: dict[str, str | None] | None = None

    @field_validator("name_i18n")
    @classmethod
    def _valid_translations(cls, v):
        """Known languages only; blanks dropped, since a blank means "use English"."""
        if not v:
            return None
        unknown = sorted(set(v) - EVENT_NAME_LANGUAGES)
        if unknown:
            raise ValueError(
                f"name_i18n has no language {', '.join(unknown)}; use one of "
                f"{', '.join(sorted(EVENT_NAME_LANGUAGES))} (English is `name`)"
            )
        names = {lang: (text or "").strip() for lang, text in v.items()}
        too_long = sorted(lang for lang, text in names.items() if len(text) > EVENT_NAME_MAX)
        if too_long:
            raise ValueError(
                f"name_i18n {', '.join(too_long)} is longer than {EVENT_NAME_MAX} characters"
            )
        return {lang: text for lang, text in names.items() if text} or None


class AuditOut(BaseModel):
    """One line of the change history."""

    id: int
    at: datetime
    actor_name: str | None = None
    action: str
    entity: str | None = None
    entity_id: str | None = None
    detail: dict | None = None


class EventOut(ORMModel, EventBase):
    # EventBase's structural rules are safe to inherit here: they describe the
    # shape of a definition rather than a moment in time, so a stored row that
    # satisfied them at write time still satisfies them at read time.
    id: int
    name_i18n: dict[str, str] | None = None
    upcoming: list[datetime] = []
    created_by_name: str | None = None
    updated_by_name: str | None = None


# ------------------------------------------------------------------- members

class MemberOut(ORMModel):
    id: int
    discord_id: Snowflake
    discord_name: str | None = None
    game_name: str | None = None
    rank: int | None = None
    power: int | None = None
    timezone: str | None = None
    active: bool
    notes: str | None = None


class MemberUpdate(BaseModel):
    game_name: str | None = None
    rank: int | None = Field(None, ge=1, le=5)
    power: int | None = Field(None, ge=0)
    timezone: str | None = None
    active: bool | None = None
    notes: str | None = None


# ------------------------------------------------------------------- players

# Stripped, so a name pasted with a stray trailing space cannot become a second
# spelling of the same person.
PlayerName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


HiveGroup = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]

class PlayerNameOut(ORMModel):
    name: str
    first_seen: date | None = None
    last_seen: date | None = None


class PlayerOut(ORMModel):
    """No range checks here: a stored row is shown as it is, never rejected."""

    id: uuid.UUID
    name: str
    rank: int | None = None
    industry_level: int | None = None
    bgb_cp: int | None = None
    total_cp: int | None = None
    game_uid: str | None = None
    structure_cp: int | None = None
    tech_cp: int | None = None
    troop_cp: int | None = None
    hero_cp: int | None = None
    mod_vehicle_cp: int | None = None
    pet_agent_cp: int | None = None
    armor_cp: int | None = None
    arena_cp: int | None = None
    faction: str | None = None
    read_on: dict[str, date] = Field(default_factory=dict)
    peak_cp: int | None = None
    cp_read_on: date | None = None
    hive_outermost: bool = False
    hive_group: str | None = None
    active: bool
    notes: str | None = None
    updated_at: datetime
    names: list[PlayerNameOut] = Field(default_factory=list)


class PlayerCreate(BaseModel):
    name: PlayerName
    rank: int | None = Field(None, ge=1, le=5)
    industry_level: int | None = Field(None, ge=1)
    bgb_cp: int | None = Field(None, ge=0)
    total_cp: int | None = Field(None, ge=0)
    notes: str | None = Field(None, max_length=2000)
    hive_outermost: bool = False
    hive_group: HiveGroup | None = None


class SheetRowIn(BaseModel):
    """One row of an uploaded roster sheet, as the preview returned it."""

    line: int = 0
    id: uuid.UUID | None = None
    name: PlayerName
    rank: int | None = None
    industry_level: int | None = None
    bgb_cp: int | None = None
    total_cp: int | None = None


class ImportChangeOut(BaseModel):
    player_id: str | None = None
    name: str
    was: str | None = None
    fields: dict[str, tuple] = Field(default_factory=dict)
    line: int = 0


class ImportPreviewOut(BaseModel):
    """What an upload would do, before anything is written."""

    as_of: date
    fingerprint: str
    rows: list[SheetRowIn] = Field(default_factory=list)
    updated: list[ImportChangeOut] = Field(default_factory=list)
    renamed: list[ImportChangeOut] = Field(default_factory=list)
    added: list[ImportChangeOut] = Field(default_factory=list)
    left: list[ImportChangeOut] = Field(default_factory=list)
    returning: list[ImportChangeOut] = Field(default_factory=list)
    unchanged: int = 0
    problems: list[str] = Field(default_factory=list)


class ImportApplyIn(BaseModel):
    """The confirmed upload: the rows the preview showed, and what to leave out."""

    as_of: date
    fingerprint: str
    file_name: str | None = Field(default=None, max_length=200)
    rows: list[SheetRowIn]
    keep: list[str] = Field(default_factory=list)  # ids not to mark as having left


class PlayerUpdate(BaseModel):
    """A partial edit: only the fields sent change.

    A new name has to say what it is. A rename keeps the old name in the
    player's history; a correction replaces a name that was misread and never
    really theirs.
    """

    name: PlayerName | None = None
    name_change: Literal["rename", "correct"] | None = None
    rank: int | None = Field(None, ge=1, le=5)
    industry_level: int | None = Field(None, ge=1)
    bgb_cp: int | None = Field(None, ge=0)
    total_cp: int | None = Field(None, ge=0)
    notes: str | None = Field(None, max_length=2000)
    hive_outermost: bool | None = None
    hive_group: HiveGroup | None = None
    active: bool | None = None


class HiveMapOut(ORMModel):
    """The applied hive map's caption. The picture itself is its own request."""

    id: int
    applied_at: datetime
    applied_by_name: str | None = None
    shelters: int
    options: dict


# ---------------------------------------------------------------------- meta

class ChannelOut(BaseModel):
    id: Snowflake
    name: str
    category: str | None = None


class RoleOut(BaseModel):
    id: Snowflake
    name: str
    color: str | None = None


class MeOut(BaseModel):
    discord_id: Snowflake
    username: str
    is_admin: bool


class MercIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    bgb: int = Field(default=0, ge=0)


class LineupIn(BaseModel):
    order: list[str] = Field(default_factory=list)
    mercs: list[MercIn] = Field(default_factory=list)
    opts: dict = Field(default_factory=dict)
    title: str | None = Field(default=None, max_length=80)


class LineupOut(ORMModel):
    slug: str
    order: list[str]
    mercs: list[MercIn]
    opts: dict
    title: str | None = None
    owner_id: int | None = None
    owner_name: str | None = None
    updated_by_name: str | None = None
    updated_at: datetime | None = None


class LineupSummary(ORMModel):
    slug: str
    title: str | None = None
    owner_id: int | None = None
    owner_name: str | None = None
    updated_by_name: str | None = None
    updated_at: datetime | None = None
    members: int = 0
    mercs: int = 0


class TemplePlanIn(BaseModel):
    plan: dict = Field(default_factory=dict)
    title: str | None = Field(default=None, max_length=80)


class TemplePlanOut(ORMModel):
    slug: str
    plan: dict
    title: str | None = None
    owner_id: int | None = None
    owner_name: str | None = None
    updated_by_name: str | None = None
    updated_at: datetime | None = None


class TemplePlanSummary(ORMModel):
    slug: str
    title: str | None = None
    owner_id: int | None = None
    owner_name: str | None = None
    updated_by_name: str | None = None
    updated_at: datetime | None = None
    shelters: int = 0


class HealthOut(BaseModel):
    status: str
    database: bool
    discord: bool
    scheduled_jobs: int
    bot_user: str | None = None


# --- Black Gold Battlefield -------------------------------------------------

class BgbSheetRowIn(BaseModel):
    """One row of an uploaded registration sheet, as the preview returned it."""

    team: Literal["A", "B"]
    line: int = 0
    id: uuid.UUID | None = None          # absent only for a mercenary
    name: str = Field(default="", max_length=100)
    bgb_cp: int | None = Field(default=None, ge=0)
    role: Literal["starter", "substitute"] | None = None
    mercenary: bool = False


class BgbSeatOut(BaseModel):
    registration_id: int | None = None   # absent until the seat has been recorded
    player_id: str | None = None         # absent for a mercenary
    name: str
    team: Literal["A", "B"]
    role: Literal["starter", "substitute"]
    bgb_cp: int | None = None
    mercenary: bool = False
    # Filled in once the result has been read. `participated` is null until then.
    score: int | None = None
    participated: bool | None = None


class BgbCpChangeOut(BaseModel):
    player_id: str
    name: str
    before: int | None = None
    after: int


class BgbTeamOut(BaseModel):
    """One team's recorded roster, strongest first."""

    team: Literal["A", "B"]
    starters: list[BgbSeatOut] = Field(default_factory=list)
    substitutes: list[BgbSeatOut] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class BgbRosterPreviewOut(BaseModel):
    """What an upload would record, before anything is written."""

    battle_date: date
    fingerprint: str
    rows: list[BgbSheetRowIn] = Field(default_factory=list)
    teams: list[BgbTeamOut] = Field(default_factory=list)
    cp_changes: list[BgbCpChangeOut] = Field(default_factory=list)
    problems: list[str] = Field(default_factory=list)
    replaces: int = 0          # seats already recorded for this date, to be replaced
    event_id: int | None = None   # set once it has been recorded, never on a preview


class BgbRosterApplyIn(BaseModel):
    """The confirmed upload: the rows the preview showed."""

    battle_date: date
    fingerprint: str
    file_name: str | None = Field(default=None, max_length=200)
    rows: list[BgbSheetRowIn]


class BgbEventOut(BaseModel):
    """A battle whose roster has been recorded."""

    id: int
    battle_date: date
    starters: dict[str, int] = Field(default_factory=dict)
    substitutes: dict[str, int] = Field(default_factory=dict)
    recorded_at: datetime | None = None
    results_at: datetime | None = None   # null until the result has been read
    published_at: datetime | None = None
    thread_url: str | None = None        # the Discord thread the cards went to


class BgbLanguageOut(BaseModel):
    code: str
    native: str
    english: str


class BgbResultRowIn(BaseModel):
    """One seat's result, as the preview returned it."""

    line: int = 0
    id: int
    score: int | None = Field(default=None, ge=0)
    participated: bool | None = None     # null = take the score's word


class BgbOutcomeOut(BaseModel):
    registration_id: int
    name: str
    team: Literal["A", "B"]
    role: Literal["starter", "substitute"]
    bgb_cp: int | None = None
    score: int | None = None
    participated: bool
    listed: bool                         # in the game's ranking at all
    no_show: bool = False


class BgbResultTeamOut(BaseModel):
    team: Literal["A", "B"]
    outcomes: list[BgbOutcomeOut] = Field(default_factory=list)
    fought: int = 0
    listed_zero: int = 0                 # in the ranking with nothing scored
    absent: int = 0                      # not in the ranking at all
    total_score: int = 0


class BgbResultPreviewOut(BaseModel):
    """What a result upload would record, before anything is written."""

    event_id: int
    battle_date: date
    fingerprint: str
    rows: list[BgbResultRowIn] = Field(default_factory=list)
    teams: list[BgbResultTeamOut] = Field(default_factory=list)
    no_shows: list[BgbOutcomeOut] = Field(default_factory=list)
    problems: list[str] = Field(default_factory=list)
    recorded: bool = False               # true once it has been applied


class BgbResultApplyIn(BaseModel):
    """The confirmed upload: the rows the preview showed."""

    fingerprint: str
    file_name: str | None = Field(default=None, max_length=200)
    rows: list[BgbResultRowIn]


class BgbPublishIn(BaseModel):
    """Post a battle's cards to Discord. `again` is the second-thread guard."""

    channel_id: Snowflake
    again: bool = False


class BgbPublishOut(BaseModel):
    thread_id: Snowflake
    thread_url: str
    messages: int
    images: int
    published_at: datetime


# --- the season's standing --------------------------------------------------

class SeasonEventOut(BaseModel):
    id: int
    held_on: date
    title: str | None = None
    present: int = 0
    recorded: int = 0
    has_merits: bool = False     # false where the ranking was never captured
    has_minutes: bool = False    # false where online time was never worked out


class SeasonDayOut(BaseModel):
    event_id: int
    held_on: date
    present: bool = False
    recorded: bool = False       # false if they were not on that day's sheet at all
    merits: int | None = None
    online_minutes: int | None = None  # of the 120-minute war window; null if not worked out


class SeasonMemberOut(BaseModel):
    player_id: str
    name: str
    rank: int | None = None
    bgb_cp: int | None = None
    total_cp: int | None = None
    attended: int = 0
    of: int = 0
    days: list[SeasonDayOut] = Field(default_factory=list)
    # Averaged over the days a ranking was captured, 1.0 best. Null when none were.
    merit_standing: float | None = None
    merit_days: int = 0
    # Minutes online over the season, out of `online_of`: 120 for every conquest
    # whose online time was worked out. Null when none was.
    online_minutes: int | None = None
    online_of: int = 0
    first_seen: date | None = None


class SeasonOut(BaseModel):
    season: int = 5
    kind: str | None = None      # null when every kind of war in the season counts
    events: list[SeasonEventOut] = Field(default_factory=list)
    members: list[SeasonMemberOut] = Field(default_factory=list)


class SeasonAwardIn(BaseModel):
    player_id: uuid.UUID
    tier: Literal["leader", "backbone", "key"]


class SeasonAwardsIn(BaseModel):
    """The whole board at once.

    A full replacement rather than one move at a time: the page holds the entire
    arrangement, and saving it whole is what makes two admins dragging at the
    same time resolve to one of their boards rather than a mixture of both.
    """

    season: str = Field(default="5", max_length=16)
    awards: list[SeasonAwardIn] = Field(default_factory=list)


class SeasonAwardsOut(BaseModel):
    season: str
    # player id -> leader | backbone | key. A contributor is simply absent.
    awards: dict[str, str] = Field(default_factory=dict)
    caps: dict[str, int] = Field(default_factory=dict)


# ------------------------------------------------------------- war planner

HexColor = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]


def _blank_to_none(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    return v or None


class WarAllianceIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    tag: str | None = Field(default=None, max_length=16)
    # Camp Base 1-8 in season 6.
    camp: int = Field(ge=1, le=8)
    color: HexColor
    server: str | None = Field(default=None, max_length=16)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("An alliance needs a name")
        return v

    @field_validator("tag", "server", "notes")
    @classmethod
    def _optional(cls, v: str | None) -> str | None:
        return _blank_to_none(v)

    @field_validator("color")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class WarAlliancePatch(BaseModel):
    """Only the fields sent change."""

    name: str | None = Field(default=None, min_length=1, max_length=64)
    tag: str | None = Field(default=None, max_length=16)
    camp: int | None = Field(default=None, ge=1, le=8)
    color: HexColor | None = None
    server: str | None = Field(default=None, max_length=16)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        if v is not None and not v.strip():
            raise ValueError("An alliance needs a name")
        return v.strip() if v else v

    @field_validator("tag", "server", "notes")
    @classmethod
    def _optional(cls, v: str | None) -> str | None:
        return _blank_to_none(v)

    @field_validator("color")
    @classmethod
    def _lower(cls, v: str | None) -> str | None:
        return v.lower() if v else v


class WarAllianceOut(ORMModel):
    id: int
    season: int
    name: str
    tag: str | None = None
    camp: int
    color: str
    server: str | None = None
    notes: str | None = None
    updated_by_name: str | None = None
    updated_at: datetime | None = None


class WarHoldingOut(ORMModel):
    city_id: int
    alliance_id: int
    destroyed: bool = False
    updated_by_name: str | None = None
    updated_at: datetime | None = None


class WarBoardChange(BaseModel):
    city_id: int
    # None hands the territory back to neutral.
    alliance_id: int | None = None
    # A Fortress this alliance destroyed rather than took (season 6).
    destroyed: bool = False


class WarBoardIn(BaseModel):
    changes: list[WarBoardChange] = Field(min_length=1, max_length=400)


class WarBoardEventOut(BaseModel):
    """One edit to the board: when, by whom, and each territory it moved."""

    at: datetime
    by: str | None = None
    # [{"city": 219, "from": 3, "to": 1}, ...]; None is neutral. A Fortress
    # destroyed carries "destroyed": true, and one rebuilt or corrected back
    # "was_destroyed": true.
    changes: list[dict] = Field(default_factory=list)


class WarTempleResultIn(BaseModel):
    day: date
    city_id: int
    camp: int = Field(ge=1, le=8)
    rank: int | None = Field(default=None, ge=1, le=8)
    mithril: int = Field(ge=0, le=100_000)
    notes: str | None = Field(default=None, max_length=200)

    @field_validator("notes")
    @classmethod
    def _optional(cls, v: str | None) -> str | None:
        return _blank_to_none(v)


class WarTempleResultOut(ORMModel):
    id: int
    day: date
    city_id: int
    camp: int
    rank: int | None = None
    mithril: int
    notes: str | None = None
    created_by_name: str | None = None
    created_at: datetime | None = None


class WarDayIn(BaseModel):
    day: date
    title: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=4000)

    @field_validator("title", "notes")
    @classmethod
    def _optional(cls, v: str | None) -> str | None:
        return _blank_to_none(v)


class WarDayPatch(BaseModel):
    title: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=4000)

    @field_validator("title", "notes")
    @classmethod
    def _optional(cls, v: str | None) -> str | None:
        return _blank_to_none(v)


class WarDayOut(ORMModel):
    id: int
    season: int
    day: date
    title: str | None = None
    notes: str | None = None
    created_by_name: str | None = None
    plans: int = 0
    official: bool = False


class WarItem(BaseModel):
    """One drawing. Only the id and kind are checked; the geometry is the
    client's business, and the plan's overall size is capped instead."""

    model_config = ConfigDict(extra="allow")

    id: str = Field(min_length=1, max_length=40)
    type: Literal["arrow", "line", "pencil", "pin", "route", "sticker", "note", "stamp"]


class WarScenario(BaseModel):
    id: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=40)
    # Territory id -> the alliance planned to hold it, or None for "goes
    # neutral". Only differences from the board are stored, so a plan still
    # reads right after the board moves on.
    changes: dict[str, int | None] = Field(default_factory=dict)
    items: list[WarItem] = Field(default_factory=list, max_length=1500)
    notes: str | None = Field(default=None, max_length=4000)

    @field_validator("changes")
    @classmethod
    def _territory_keys(cls, v: dict[str, int | None]) -> dict[str, int | None]:
        if len(v) > 400:
            raise ValueError("A scenario can change at most 400 territories")
        if any(not k.isdigit() for k in v):
            raise ValueError("Territory ids must be numbers")
        return v


class WarDoc(BaseModel):
    scenarios: list[WarScenario] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def _unique_ids(self) -> WarDoc:
        ids = [s.id for s in self.scenarios]
        if len(ids) != len(set(ids)):
            raise ValueError("Two scenarios share an id")
        return self


class WarPlanIn(BaseModel):
    doc: WarDoc
    # The version this edit was made over; None when starting a new draft.
    version: int | None = None


class WarPlanSummary(ORMModel):
    id: int
    day_id: int
    owner_id: Snowflake | None = None
    owner_name: str | None = None
    official: bool = False
    scenarios: int = 0
    version: int = 1
    source_name: str | None = None
    updated_by_name: str | None = None
    updated_at: datetime | None = None
    # A draft its owner has opened to every admin, to edit together live.
    shared: bool = False
    # How many admins have it open right now.
    here: int = 0
    posted_at: datetime | None = None
    posted_url: str | None = None


class WarPlanShareIn(BaseModel):
    shared: bool


class WarPostOut(BaseModel):
    url: str
    images: int
    posted_at: datetime


class WarPlanOut(WarPlanSummary):
    doc: dict = Field(default_factory=dict)


# ----------------------------------------------------------------- gift codes

# Codes seen so far are 6-9 letters and digits. The pattern is on the input
# only: a code stored last week is shown as it is, never rejected.
GiftCodeText = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9]{3,40}$")
]


class GiftCodeCreate(BaseModel):
    code: GiftCodeText
    note: str | None = Field(None, max_length=500)


class RedemptionOut(BaseModel):
    account_id: int
    # The game account's in-game name (or id), and the Discord account that owns it.
    name: str | None = None
    owner: str | None = None
    state: str
    attempts: int
    response: str | None = None
    last_attempt_at: datetime | None = None


class GiftCodeOut(ORMModel):
    id: int
    code: str
    status: str
    source: str
    note: str | None = None
    closed_response: str | None = None
    closed_at: datetime | None = None
    created_by_name: str | None = None
    created_at: datetime
    # Accounts that are done with it, whether we redeemed it or they already had.
    redeemed: int = 0
    # Accounts that still have a call coming. Zero once the code is closed.
    waiting: int = 0
    results: list[RedemptionOut] = Field(default_factory=list)


class GiftAccountOut(BaseModel):
    """A game account and its owner. Never carries the login token, only whether there is one."""

    id: int
    discord_id: Snowflake
    username: str | None = None
    game_uid: str
    name: str | None = None
    auto_redeem: bool
    has_login: bool
    login_failed_at: datetime | None = None


class GiftAccountUpdate(BaseModel):
    """Pause or resume one game account. Logins come only from /giftcode login."""

    auto_redeem: bool


class GiftRunOut(BaseModel):
    running: bool
    started_at: datetime | None = None
    finished_at: datetime | None = None
    summary: dict[str, int] = Field(default_factory=dict)
    error: str | None = None

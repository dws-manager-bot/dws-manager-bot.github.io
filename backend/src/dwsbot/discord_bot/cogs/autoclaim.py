"""`/autoclaim`: the store's free daily rewards, claimed for members who opt in.

Separate from `/giftcode` on purpose. It uses the same login (`/giftcode
login`), but a member who logged in for gift codes did not agree to anything
else, so daily claims start off and each person turns them on here.

Once a day, a few minutes after the store's 00:00 server-time reset, every
opted-in account gets its 7-day check-in, the special pass's "Claim all", its
ready point tasks and its Member Center packs claimed (see `storeclaims`), and
its owner a DM saying what came in. Turning it on claims right away, so nobody
waits for tomorrow.
"""
from __future__ import annotations

import logging
from datetime import UTC, time

import discord
from discord import app_commands
from discord.ext import commands, tasks

from ... import gamelogin, storeclaims
from ...db import SessionLocal
from .giftcodes import GREEN, login_lost_embed, may_log_in

log = logging.getLogger(__name__)

# 00:05 server time (Etc/GMT+2): just after the store's daily reset.
DAILY_AT = time(2, 5, tzinfo=UTC)

WHAT = (
    "Every day just after the reset (00:00 server time, 11:00 KST) I claim, on the "
    "official store:\n"
    "• **7-day check-in**: today's free check-in (never a paid make-up)\n"
    "• **Special pass**: \"Claim all\" (the free track, or the ones you bought)\n"
    "• **Point tasks**: daily, weekly and achievement rewards that are ready\n"
    "• **Member Center**: the weekly pack of your membership level, and the one-time "
    "pack of each level you reach\n"
    "I never buy anything and never spend your points. You get a DM whenever "
    "something is claimed."
)


class AutoClaim(commands.Cog):
    group = app_commands.Group(
        name="autoclaim", description="Claim the store's free daily rewards for you"
    )

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def cog_load(self) -> None:
        storeclaims.login_lost = self.tell_login_lost
        storeclaims.results_ready = self.tell_results
        self.daily.start()

    async def cog_unload(self) -> None:
        self.daily.cancel()
        storeclaims.login_lost = None
        storeclaims.results_ready = None

    # --------------------------------------------------------------- commands

    @group.command(name="on", description="Start claiming the store's daily rewards for you")
    @app_commands.describe(account="One game account (default: all of yours)")
    async def on(self, interaction: discord.Interaction, account: str | None = None) -> None:
        await self._toggle(interaction, True, account)

    @group.command(name="off", description="Stop claiming the store's daily rewards for you")
    @app_commands.describe(account="One game account (default: all of yours)")
    async def off(self, interaction: discord.Interaction, account: str | None = None) -> None:
        await self._toggle(interaction, False, account)

    async def _toggle(
        self, interaction: discord.Interaction, on: bool, account: str | None
    ) -> None:
        if not may_log_in(interaction.user):
            await interaction.response.send_message(
                "Auto-claim is for PoU alliance members.", ephemeral=True
            )
            return
        async with SessionLocal() as session:
            mine = await gamelogin.accounts_of(session, interaction.user.id)
            if not mine:
                await interaction.response.send_message(
                    "You have no game account logged in yet. Run `/giftcode login` first "
                    "and scan the QR with the game, then `/autoclaim on`.",
                    ephemeral=True,
                )
                return
            if account is not None and account not in {a.game_uid for a in mine}:
                await interaction.response.send_message(
                    "That isn't one of your game accounts. `/autoclaim status` lists them.",
                    ephemeral=True,
                )
                return
            changed = await storeclaims.set_auto_claim(
                session, discord_id=interaction.user.id, username=interaction.user.name,
                on=on, game_uid=account,
            )
            names = ", ".join(f"**{a.label}**" for a in changed)
            ids = {a.id for a in changed}

        if on and not changed:
            text = ("None of those accounts has a working login. "
                    "Run `/giftcode login` and scan the QR again first.")
        elif on:
            storeclaims.request_run(ids=ids)
            text = (f"✅ Auto-claim is **on** for {names}. Claiming today's rewards now.\n\n"
                    f"{WHAT}\n\nTurn it off any time with `/autoclaim off`.")
        else:
            text = (f"Auto-claim is **off** for {names}. Gift codes are not affected.")
        await interaction.response.send_message(text, ephemeral=True)

    @group.command(name="status", description="Which of your accounts get daily rewards claimed")
    async def status(self, interaction: discord.Interaction) -> None:
        async with SessionLocal() as session:
            mine = await gamelogin.accounts_of(session, interaction.user.id)
        if not mine:
            await interaction.response.send_message(
                "You have no game account logged in yet. Run `/giftcode login` first.",
                ephemeral=True,
            )
            return
        lines = [status_line(a, storeclaims.state.last.get(a.id)) for a in mine]
        await interaction.response.send_message(
            "**Auto-claim**\n" + "\n".join(lines)
            + "\n\n`/autoclaim on` or `/autoclaim off` changes it.",
            ephemeral=True,
        )

    @on.autocomplete("account")
    @off.autocomplete("account")
    async def _yours(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        async with SessionLocal() as session:
            mine = await gamelogin.accounts_of(session, interaction.user.id)
        typed = current.lower()
        return [
            app_commands.Choice(name=f"{a.label} ({a.game_uid})"[:100], value=a.game_uid)
            for a in mine
            if typed in a.label.lower() or typed in a.game_uid
        ][:25]

    # ------------------------------------------------------------------ daily

    @tasks.loop(time=DAILY_AT)
    async def daily(self) -> None:
        storeclaims.request_run()

    @daily.before_loop
    async def _wait_until_ready(self) -> None:
        await self.bot.wait_until_ready()

    # ------------------------------------------------------------------- DMs

    async def tell_login_lost(self, account) -> None:
        discord_id = account.owner.discord_id
        person = self.bot.get_user(discord_id) or await self.bot.fetch_user(discord_id)
        await person.send(embed=login_lost_embed(account))

    async def tell_results(self, by_owner: dict[int, list[storeclaims.Claimed]]) -> None:
        for discord_id, claimed in by_owner.items():
            try:
                person = self.bot.get_user(discord_id) or await self.bot.fetch_user(discord_id)
                await person.send(embed=claimed_embed(claimed))
            except discord.HTTPException:
                log.warning("could not DM store claims to %s", discord_id)


def _points(n: int | None) -> str:
    return f" (+{n:,} points)" if n else ""


def claimed_lines(got: storeclaims.Claimed) -> list[str]:
    """One account's block of the DM."""
    lines = [f"**{got.account}**"]
    for day, points in got.checkin:
        lines.append(f"✅ 7-day check-in: Day {day}{_points(points)}")
    if got.passes:
        by_tier: dict[str, list[int]] = {}
        for tier, day in got.passes:
            by_tier.setdefault(tier, []).append(day)
        for tier, days in by_tier.items():
            track = {"free": "free track", "adv": "paid track", "sup": "premium track"}.get(
                tier, tier)
            lines.append(f"✅ Special pass ({track}): day{'s' if len(days) > 1 else ''} "
                         + ", ".join(str(d) for d in sorted(days)))
    for task, points in got.tasks:
        lines.append(f"✅ {storeclaims.TASK_NAMES.get(task, task)}{_points(points)}")
    for kind, level in got.packs:
        name = {"week": "Weekly Privilege Pack", "forever": "Membership Level Pack"}.get(kind, kind)
        lines.append(f"✅ Member Center: {name} (level {level})")
    if got.points_after is not None:
        before = (f"{got.points_before:,} → " if got.points_before is not None
                  and got.points_before != got.points_after else "")
        lines.append(f"Points: {before}**{got.points_after:,}**")
    return lines


def claimed_embed(claimed: list[storeclaims.Claimed]) -> discord.Embed:
    blocks = ["\n".join(claimed_lines(got)) for got in claimed]
    embed = discord.Embed(
        title="🗓️ Daily store rewards claimed",
        description="\n\n".join(blocks)[:3800],
        colour=GREEN,
    )
    embed.set_footer(text="Items arrive in your in-game mail · /autoclaim off to stop")
    return embed


def status_line(account, last) -> str:
    """One line of /autoclaim status: on or off, and what the last run did."""
    if not account.game_uuid:
        state = "no login — scan with `/giftcode login`"
    elif account.login_failed_at is not None:
        state = "⚠️ login ran out — scan again with `/giftcode login`"
    elif account.auto_claim:
        state = "✅ on"
    else:
        state = "off"
    line = f"• **{account.label}** (`{account.game_uid}`) — {state}"
    if last is not None and account.auto_claim:
        when, got = last
        stamp = f"<t:{int(when.timestamp())}:R>"
        if got.login_refused:
            line += f" · last run {stamp}: login refused"
        elif got.anything:
            n = len(got.checkin) + len(got.passes) + len(got.tasks) + len(got.packs)
            line += f" · last run {stamp}: {n} claimed"
        else:
            line += f" · last run {stamp}: nothing ready"
    return line


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AutoClaim(bot))

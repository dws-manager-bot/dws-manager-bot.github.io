"""Gift codes: logging in by QR, reading the code channels, and the expiry notice.

`/giftcode login` shows a QR that only the person who asked can see; scanning
it with the game adds that game account (or renews its login), and from then on
every code is redeemed for it. One Discord account may hold several game
accounts, a main and its alts; `/giftcode accounts` lists them and
`/giftcode remove` drops one. Codes come from the followed channels in GIFT_CODE_CHANNEL_IDS,
as Discord pushes each post to the bot, with a short catch-up after any
reconnect for posts made while it was away; from the game's own website news,
which is polled (see `sitecodes`); and from two fan sites that list codes those
miss (see `fancodes`). Whatever is still owed is retried
every few hours, which is also when an expired login is found and its owner is
told, once, to scan again.

Who may log in: the Discord accounts in GIFT_LOGIN_DISCORD_IDS, and, with
GIFT_LOGIN_OPEN on, every alliance member, by the same roles the site uses.
"""
from __future__ import annotations

import io
import logging
import time
from datetime import UTC, datetime

import discord
import httpx
from discord import app_commands
from discord.ext import commands, tasks

from ... import fancodes, gamelogin, giftcodes, sitecodes
from ...config import get_settings
from ...db import SessionLocal, get_sessionmaker
from ...gamelogin import AccountTaken, LoginError, TooMany
from ...giftwatch import CATCH_UP_MESSAGES, extract_codes, ingest, is_recent
from ...models import GameAccount
from ...permissions import access_level

log = logging.getLogger(__name__)

RETRY_HOURS = 6


def post_text(message: discord.Message) -> str:
    """A post's words, its embeds included: one official post carried its code in one."""
    parts = [message.content or ""]
    for embed in message.embeds:
        parts += [embed.title or "", embed.description or ""]
        parts += [field.value or "" for field in embed.fields]
    return "\n".join(parts)


class GiftCodes(commands.Cog):
    group = app_commands.Group(name="giftcode", description="Gift codes, redeemed for you")

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.settings = get_settings()
        self.site_watch = sitecodes.SiteWatch()
        self.fan_watch = fancodes.FanWatch()

    async def cog_load(self) -> None:
        giftcodes.login_lost = self.tell_login_lost
        giftcodes.results_ready = self.tell_results
        if self.settings.gift_code_announce_channel_id:
            giftcodes.announce = self.post_code
            giftcodes.announce_closed = self.mark_closed
        self.retry.start()
        self.site.start()
        self.fans.start()

    async def cog_unload(self) -> None:
        self.retry.cancel()
        self.site.cancel()
        self.fans.cancel()
        giftcodes.login_lost = None
        giftcodes.results_ready = None
        giftcodes.announce = None
        giftcodes.announce_closed = None

    # ------------------------------------------------------------------ login

    @group.command(
        name="login", description="Scan a QR with the game so your gift codes are redeemed for you"
    )
    async def login(self, interaction: discord.Interaction) -> None:
        if not may_log_in(interaction.user):
            await interaction.response.send_message(
                "Gift-code login is for PoU alliance members.", ephemeral=True
            )
            return
        await interaction.response.defer(ephemeral=True, thinking=True)

        async with httpx.AsyncClient(timeout=15) as client:
            try:
                token = await gamelogin.new_token(client)
            except LoginError:
                log.warning("gift-code login: the store handed out no token")
                await interaction.followup.send(
                    "The game's store didn't hand out a login just now. "
                    "Try again in a minute.",
                    ephemeral=True,
                )
                return

            until = int(time.time()) + gamelogin.LOGIN_SECONDS
            view = discord.ui.View()
            view.add_item(discord.ui.Button(
                label="Log in on this phone",
                url=gamelogin.phone_link(self.settings.frontend_url, token),
            ))
            message = await interaction.followup.send(
                content=(
                    "**Scan this QR with Dark War Survival** to add that game account "
                    "for gift codes (or renew its login).\n"
                    "Scanning on this phone? Tap **Log in on this phone** instead: "
                    "it opens the game.\n"
                    f"It works until <t:{until}:t> (<t:{until}:R>). Only you can see this message."
                ),
                file=discord.File(io.BytesIO(gamelogin.qr_png(token)), filename="gift-login.png"),
                view=view,
                ephemeral=True,
                wait=True,
            )

            try:
                account = await gamelogin.wait_for_scan(client, token)
            except LoginError as exc:
                log.warning("gift-code login refused: %s", exc)
                await self._replace(
                    message, "The game refused that login. Run `/giftcode login` again."
                )
                return

        if account is None:
            await self._replace(
                message,
                "That QR ran out before it was scanned. Run `/giftcode login` for a new one.",
            )
            return

        try:
            async with SessionLocal() as session:
                _, added = await gamelogin.link_account(
                    session, discord_id=interaction.user.id, username=interaction.user.name,
                    account=account, token=token,
                )
        except AccountTaken as exc:
            await self._replace(
                message,
                f"**{account.name}** is already set up under another Discord account "
                f"({exc.holder}). They can drop it with `/giftcode remove`, or an admin can "
                "on the Gift codes page.",
            )
            return
        except TooMany:
            await self._replace(
                message,
                f"You already have {gamelogin.MAX_ACCOUNTS} game accounts. "
                "Drop one with `/giftcode remove` first.",
            )
            return

        log.info("gift-code login for discord %s (%s)", interaction.user.id,
                 "added" if added else "renewed")
        giftcodes.request_run()
        head = "Added" if added else "Logged in again as"
        await self._replace(
            message,
            f"✅ {head} **{account.name}** (`{account.uid}`). Auto-redeem is on for it: "
            "I'm redeeming the live codes now, and every new one as it's posted. "
            "If the game ever stops accepting this login, I'll DM you to scan again.\n"
            "Another account? Run `/giftcode login` again and scan with that one.\n"
            "Want the store's free daily rewards claimed too? `/autoclaim on` (optional).",
        )

    @group.command(name="accounts", description="Your game accounts that get gift codes")
    async def accounts(self, interaction: discord.Interaction) -> None:
        async with SessionLocal() as session:
            mine = await gamelogin.accounts_of(session, interaction.user.id)
        if not mine:
            await interaction.response.send_message(
                "You have no game accounts set up. Run `/giftcode login` to add one.",
                ephemeral=True,
            )
            return
        lines = [account_line(a) for a in mine]
        await interaction.response.send_message(
            "**Your game accounts**\n" + "\n".join(lines), ephemeral=True
        )

    @group.command(name="remove", description="Stop redeeming gift codes for one of your accounts")
    @app_commands.describe(account="The game account to drop")
    async def remove(self, interaction: discord.Interaction, account: str) -> None:
        async with SessionLocal() as session:
            label = await gamelogin.remove_account(
                session, discord_id=interaction.user.id, game_uid=account
            )
        text = (
            f"Removed **{label}**. Its login is deleted and no more codes will be redeemed for it."
            if label else "That isn't one of your game accounts. `/giftcode accounts` lists them."
        )
        await interaction.response.send_message(text, ephemeral=True)

    @remove.autocomplete("account")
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

    @staticmethod
    async def _replace(message: discord.WebhookMessage, text: str) -> None:
        """Swap the QR message for a result: the QR goes, since it carries the login."""
        try:
            await message.edit(content=text, attachments=[], view=None)
        except discord.HTTPException:
            log.warning("could not update the gift-code login message")

    # ---------------------------------------------------------------- watching

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.channel.id not in self.settings.gift_code_channel_ids:
            return
        if await self._take([message]):
            giftcodes.request_run()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Catch up on posts made while the bot was away. Fires after every reconnect."""
        now = datetime.now(UTC)
        added: list[str] = []
        for channel_id in self.settings.gift_code_channel_ids:
            try:
                channel = (
                    self.bot.get_channel(channel_id) or await self.bot.fetch_channel(channel_id)
                )
                recent = [
                    m async for m in channel.history(limit=CATCH_UP_MESSAGES)
                    if is_recent(m.created_at, now)
                ]
            except (discord.HTTPException, AttributeError):
                log.warning("cannot read gift-code channel %s", channel_id)
                continue
            # Oldest first, so the table lists them in the order they were posted.
            added += await self._take(list(reversed(recent)))
        if added:
            giftcodes.request_run()
        if giftcodes.announce is not None:
            await giftcodes.announce_backlog(get_sessionmaker(), giftcodes.announce)

    async def _take(self, messages: list[discord.Message]) -> list[str]:
        added: list[str] = []
        for message in messages:
            codes = extract_codes(post_text(message))
            if codes:
                name = getattr(message.channel, "name", str(message.channel.id))
                new = await ingest(get_sessionmaker(), codes, f"#{name}")
                if new:
                    log.info("gift codes from #%s: %s", name, ", ".join(new))
                added += new
        return added

    # ------------------------------------------------------------------ retry

    @tasks.loop(hours=RETRY_HOURS)
    async def retry(self) -> None:
        giftcodes.request_run()

    @tasks.loop(minutes=sitecodes.BUSY_MINUTES)
    async def site(self) -> None:
        """Look at the official site's news for a new code."""
        now = datetime.now(UTC)
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                added = await self.site_watch.poll(client, get_sessionmaker(), now)
        except Exception:
            # A tasks.loop outlives only the network errors it knows; anything
            # else, a database error say, would end it for good.
            log.exception("reading gift codes from the official site failed")
            added = []
        if added:
            log.info("gift codes from the official site: %s", ", ".join(added))
            giftcodes.request_run()
        # Every 15 minutes on the code's days, hourly otherwise. Changed from
        # inside the body, it times the next poll from this one.
        self.site.change_interval(minutes=sitecodes.poll_minutes(now))

    @tasks.loop(minutes=fancodes.POLL_MINUTES)
    async def fans(self) -> None:
        """Look at the two fan sites for a code the official places did not post."""
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                added = await self.fan_watch.poll(client, get_sessionmaker(), datetime.now(UTC))
        except Exception:
            # As in `site`: an error the loop does not know would end it for good.
            log.exception("reading gift codes from the fan sites failed")
            return
        if added:
            log.info("gift codes from the fan sites: %s", ", ".join(added))
            giftcodes.request_run()

    @fans.before_loop
    @site.before_loop
    @retry.before_loop
    async def _wait_until_ready(self) -> None:
        await self.bot.wait_until_ready()

    # ----------------------------------------------------------------- expiry

    async def tell_login_lost(self, account: GameAccount) -> None:
        discord_id = account.owner.discord_id
        person = self.bot.get_user(discord_id) or await self.bot.fetch_user(discord_id)
        await person.send(embed=login_lost_embed(account))

    async def tell_results(self, by_owner: dict[int, list[giftcodes.Result]]) -> None:
        """One DM per person (split if long) with how each of their codes went."""
        for discord_id, results in by_owner.items():
            try:
                person = self.bot.get_user(discord_id) or await self.bot.fetch_user(discord_id)
                for embed in results_embeds(results):
                    await person.send(embed=embed)
            except discord.HTTPException:
                # DMs closed, or not reachable: their results are on the Gift codes page.
                log.warning("could not DM gift-code results to %s", discord_id)

    # ----------------------------------------------------------------- posting

    async def _channel(self) -> discord.abc.Messageable:
        channel_id = self.settings.gift_code_announce_channel_id
        return self.bot.get_channel(channel_id) or await self.bot.fetch_channel(channel_id)

    async def post_code(self, code) -> int:
        channel = await self._channel()
        message = await channel.send(
            embed=code_embed(code.code, code.note),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        log.info("posted gift code %s", code.code)
        return message.id

    async def mark_closed(self, code) -> None:
        channel = await self._channel()
        message = await channel.fetch_message(code.announce_message_id)
        await message.edit(embed=closed_embed(code.code, code.status, code.closed_at))


# What each answer means, said the way a member reads it.
_MEANING = {
    giftcodes.Outcome.OK: ("✅", "redeemed, check your in-game mail"),
    giftcodes.Outcome.ALREADY: ("☑️", "already redeemed on this account"),
    giftcodes.Outcome.EXPIRED: ("❌", "expired"),
    giftcodes.Outcome.EXHAUSTED: ("❌", "used up: it had a limit and it's been reached"),
    giftcodes.Outcome.NOT_FOUND: ("❌", "the game doesn't know this code (yet?)"),
}
GOLD = discord.Colour(0xEAB308)
GREEN = discord.Colour(0x22C55E)
GREY = discord.Colour(0x71717A)
RED = discord.Colour(0xEF4444)
STORE = "https://darkwar-survival.com/#/en/order"
# An embed description holds 4096 characters; stay clear of it.
_DESCRIPTION = 3800


def results_embeds(results: list[giftcodes.Result]) -> list[discord.Embed]:
    """The report as embeds: one block per game account, a line per code."""
    blocks = []
    by_account: dict[str, list[giftcodes.Result]] = {}
    for result in results:
        by_account.setdefault(result.account, []).append(result)
    for account, rows in by_account.items():
        lines = [f"**{account}**"]
        for r in rows:
            mark, meaning = _MEANING.get(
                r.outcome, ("⚠️", f"the game's site answered with an error: {r.message}")
            )
            lines.append(f"{mark} `{r.code}` · {meaning}")
        blocks.append(lines)

    pages: list[list[str]] = [[]]
    size = 0
    for lines in blocks:
        for line in lines:
            if size + len(line) + 1 > _DESCRIPTION and pages[-1]:
                pages.append([])
                size = 0
            pages[-1].append(line)
            size += len(line) + 1
        if pages[-1]:
            pages[-1].append("")
            size += 1

    won = sum(r.outcome is giftcodes.Outcome.OK for r in results)
    embeds = []
    for n, page in enumerate(pages, 1):
        embed = discord.Embed(
            title="🎁 Gift code results" + (f" ({n}/{len(pages)})" if len(pages) > 1 else ""),
            description="\n".join(page).strip(),
            colour=GREEN if won else GREY,
        )
        if n == len(pages):
            embed.set_footer(text=(
                f"{won} new reward{'s' if won != 1 else ''} in your in-game mail"
                if won else "Nothing new this time"
            ))
        embeds.append(embed)
    return embeds


def login_lost_embed(account: GameAccount) -> discord.Embed:
    embed = discord.Embed(
        title="⚠️ Gift-code login ran out",
        description=(
            f"I can't redeem codes for **{account.label}** (`{account.game_uid}`) any more: "
            "the game stopped accepting its login."
        ),
        colour=RED,
    )
    embed.add_field(
        name="To fix it",
        value="Run `/giftcode login` in the PoU server and scan the new QR with that account. "
              "I'll pick up every code it missed.",
        inline=False,
    )
    return embed


def code_embed(code: str, source: str | None) -> discord.Embed:
    """The alliance post for a code that works: easy to copy, and how to use it."""
    embed = discord.Embed(
        title="🎁 New gift code",
        description=f"```\n{code}\n```\nConfirmed working: it has already redeemed for a member.",
        colour=GOLD,
        timestamp=datetime.now(UTC),
    )
    embed.add_field(
        name="Redeem it yourself",
        value=f"[Official store]({STORE}) → log in at the top right → ☰ menu → "
              "**Official Mall** → **Gift Center** → enter the code",
        inline=False,
    )
    embed.add_field(
        name="Or never miss one",
        value="Run `/giftcode login` and scan the QR once: every new code is redeemed for you "
              "and lands in your in-game mail.",
        inline=False,
    )
    if source:
        embed.set_footer(text=f"Seen in {source}")
    return embed


def closed_embed(code: str, status: str, closed_at: datetime | None) -> discord.Embed:
    """The same post once the game says the code is over."""
    why = "has expired" if status == "expired" else "has been used up (its limit was reached)"
    embed = discord.Embed(
        title=f"~~{code}~~ · no longer works",
        description=f"This code {why}. New codes are posted here as soon as they work.",
        colour=GREY,
        timestamp=closed_at or datetime.now(UTC),
    )
    return embed


def may_log_in(user: discord.abc.User) -> bool:
    """Listed accounts always; with GIFT_LOGIN_OPEN, anyone the site would let in too."""
    settings = get_settings()
    if user.id in settings.gift_login_discord_ids:
        return True
    if not settings.gift_login_open:
        return False
    roles = getattr(user, "roles", None)
    guild = getattr(user, "guild", None)
    if roles is None or guild is None:       # not in the server, e.g. a DM
        return False
    is_owner = user.id == guild.owner_id
    return access_level((r.name for r in roles), is_owner=is_owner) is not None


def account_line(account: GameAccount) -> str:
    """One line of /giftcode accounts: who, and whether its login still works."""
    if account.login_failed_at is not None:
        when = int(account.login_failed_at.timestamp())
        state = f"⚠️ login ran out <t:{when}:R> — scan again with `/giftcode login`"
    elif not account.game_uuid:
        state = "no login — scan with `/giftcode login`"
    elif not account.auto_redeem:
        state = "paused"
    else:
        state = "✅ redeeming"
    claims = "on" if account.auto_claim else "off (`/autoclaim on`)"
    return f"• **{account.label}** (`{account.game_uid}`) — {state} · daily auto-claim {claims}"


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(GiftCodes(bot))

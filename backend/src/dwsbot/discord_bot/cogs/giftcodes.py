"""Gift codes: logging in by QR, reading the code channels, and the expiry notice.

`/giftcode login` shows a QR that only the person who asked can see; scanning
it with the game adds that game account (or renews its login), and from then on
every code is redeemed for it. One Discord account may hold several game
accounts, a main and its alts; `/giftcode accounts` lists them and
`/giftcode remove` drops one. Codes come from the followed channels in GIFT_CODE_CHANNEL_IDS,
as Discord pushes each post to the bot, with a short catch-up after any
reconnect for posts made while it was away. Whatever is still owed is retried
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

from ... import gamelogin, giftcodes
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

    async def cog_load(self) -> None:
        giftcodes.login_lost = self.tell_login_lost
        giftcodes.results_ready = self.tell_results
        self.retry.start()

    async def cog_unload(self) -> None:
        self.retry.cancel()
        giftcodes.login_lost = None
        giftcodes.results_ready = None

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
            "Another account? Run `/giftcode login` again and scan with that one.",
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

    async def _take(self, messages: list[discord.Message]) -> list[str]:
        added: list[str] = []
        for message in messages:
            codes = extract_codes(post_text(message))
            if codes:
                name = getattr(message.channel, "name", str(message.channel.id))
                new = await ingest(get_sessionmaker(), codes, name)
                if new:
                    log.info("gift codes from #%s: %s", name, ", ".join(new))
                added += new
        return added

    # ------------------------------------------------------------------ retry

    @tasks.loop(hours=RETRY_HOURS)
    async def retry(self) -> None:
        giftcodes.request_run()

    @retry.before_loop
    async def _wait_until_ready(self) -> None:
        await self.bot.wait_until_ready()

    # ----------------------------------------------------------------- expiry

    async def tell_login_lost(self, account: GameAccount) -> None:
        discord_id = account.owner.discord_id
        person = self.bot.get_user(discord_id) or await self.bot.fetch_user(discord_id)
        await person.send(
            f"The gift-code login for **{account.label}** (`{account.game_uid}`) has run out, "
            "so I can't redeem codes for it any more. Run `/giftcode login` in the PoU server "
            "and scan the new QR with that account, and I'll pick up every code it missed."
        )

    async def tell_results(self, by_owner: dict[int, list[giftcodes.Result]]) -> None:
        """One DM per person (split if long) with how each of their codes went."""
        for discord_id, results in by_owner.items():
            try:
                person = self.bot.get_user(discord_id) or await self.bot.fetch_user(discord_id)
                for text in results_messages(results):
                    await person.send(text)
            except discord.HTTPException:
                # DMs closed, or not reachable: their results are on the Gift codes page.
                log.warning("could not DM gift-code results to %s", discord_id)


# What each answer means, said the way a member reads it.
_MEANING = {
    giftcodes.Outcome.OK: ("✅", "redeemed, check your in-game mail"),
    giftcodes.Outcome.ALREADY: ("☑️", "already redeemed on this account"),
    giftcodes.Outcome.EXPIRED: ("❌", "expired"),
    giftcodes.Outcome.EXHAUSTED: ("❌", "used up: it had a limit and it's been reached"),
    giftcodes.Outcome.NOT_FOUND: ("❌", "the game doesn't know this code (yet?)"),
}
_LIMIT = 2000


def results_messages(results: list[giftcodes.Result]) -> list[str]:
    """The report as Discord messages: by game account, one line per code, under 2000 chars."""
    lines = ["🎁 **Gift code results**"]
    by_account: dict[str, list[giftcodes.Result]] = {}
    for result in results:
        by_account.setdefault(result.account, []).append(result)
    for account, rows in by_account.items():
        lines.append(f"**{account}**")
        for r in rows:
            mark, meaning = _MEANING.get(
                r.outcome, ("⚠️", f"the game's site answered with an error: {r.message}")
            )
            lines.append(f"{mark} `{r.code}`: {meaning}")

    messages, current = [], ""
    for line in lines:
        if current and len(current) + 1 + len(line) > _LIMIT:
            messages.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    if current:
        messages.append(current)
    return messages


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
    return f"• **{account.label}** (`{account.game_uid}`) — {state}"


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(GiftCodes(bot))

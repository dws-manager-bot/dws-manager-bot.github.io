"""Gift codes: logging in by QR, reading the code channels, and the expiry notice.

`/giftcode login` shows a QR that only the person who asked can see; scanning
it with the game logs their account in, and from then on every code is
redeemed for them. Codes come from the followed channels in GIFT_CODE_CHANNEL_IDS,
as Discord pushes each post to the bot, with a short catch-up after any
reconnect for posts made while it was away. Whatever is still owed is retried
every few hours, which is also when an expired login is found and its owner is
told, once, to scan again.

Only the Discord accounts in GIFT_LOGIN_DISCORD_IDS may log in, while the
feature is tried out.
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
from ...gamelogin import AccountTaken, LoginError
from ...giftwatch import CATCH_UP_MESSAGES, extract_codes, ingest, is_recent
from ...models import AppUser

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
        self.retry.start()

    async def cog_unload(self) -> None:
        self.retry.cancel()
        giftcodes.login_lost = None

    # ------------------------------------------------------------------ login

    @group.command(
        name="login", description="Scan a QR with the game so your gift codes are redeemed for you"
    )
    async def login(self, interaction: discord.Interaction) -> None:
        if interaction.user.id not in self.settings.gift_login_discord_ids:
            await interaction.response.send_message(
                "Gift-code login isn't open to everyone yet.", ephemeral=True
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
                    "**Scan this QR with Dark War Survival** to log your account in "
                    "for gift codes.\n"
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
                await link_and_log(session, interaction.user, account, token)
        except AccountTaken as exc:
            await self._replace(
                message,
                f"**{account.name}** is already set up under another Discord account "
                f"({exc.holder}). Ask an admin to clear it on the Gift codes page first.",
            )
            return

        giftcodes.request_run()
        await self._replace(
            message,
            f"✅ Logged in as **{account.name}** (`{account.uid}`). Auto-redeem is on: "
            "I'm redeeming the live codes now, and every new one as it's posted. "
            "If the game ever stops accepting this login, I'll DM you to scan again.",
        )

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

    async def tell_login_lost(self, user: AppUser) -> None:
        person = self.bot.get_user(user.discord_id) or await self.bot.fetch_user(user.discord_id)
        await person.send(
            f"Your Dark War gift-code login has run out, so I can't redeem codes for "
            f"`{user.game_uid}` any more. Run `/giftcode login` in the PoU server and scan the "
            "new QR, and I'll pick up every code you missed."
        )


async def link_and_log(session, who: discord.abc.User, account, token: str) -> None:
    await gamelogin.link_account(
        session, discord_id=who.id, username=who.name, account=account, token=token
    )
    log.info("gift-code login linked for discord %s", who.id)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(GiftCodes(bot))

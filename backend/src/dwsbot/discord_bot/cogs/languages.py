"""Language roles from flag reactions in #language-support.

A member reacts with a flag on the bot's picker message and gets that
language's role (which shows them #announcements-<code>); removing the
reaction removes the role. The channel is visible to Members and above only,
so that is who can pick. `tools/discord-language/setup.py` creates the roles,
the channels and the picker message.
"""
from __future__ import annotations

import logging

import discord
from discord.ext import commands

from ..languages import BY_FLAG, Action, decide, language_for

log = logging.getLogger(__name__)

# How far back to look for the picker on start-up. There is one picker message;
# this only has to reach past whatever else the bot might post there.
PICKER_HISTORY = 50
REASON = "Language picker in #language-support"


class Languages(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.channel_id: int | None = bot.settings.language_channel_id
        # Messages known to be the bot's own in the picker channel. Removal
        # events do not carry the message author, so this answers for them.
        self._picker_ids: set[int] = set()
        self._not_picker_ids: set[int] = set()

    # ---------------------------------------------------------------- helpers

    async def _channel(self) -> discord.TextChannel | None:
        if self.channel_id is None:
            return None
        channel = self.bot.get_channel(self.channel_id)
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(self.channel_id)
            except discord.HTTPException:
                log.warning("language channel %s cannot be read", self.channel_id)
                return None
        return channel if isinstance(channel, discord.TextChannel) else None

    async def _is_picker(self, channel: discord.TextChannel, message_id: int,
                         author_id: int | None) -> bool:
        if author_id is not None:
            mine = self.bot.user is not None and author_id == self.bot.user.id
        elif message_id in self._picker_ids:
            return True
        elif message_id in self._not_picker_ids:
            return False
        else:
            try:
                message = await channel.fetch_message(message_id)
            except discord.HTTPException:
                return False
            mine = self.bot.user is not None and message.author.id == self.bot.user.id
        (self._picker_ids if mine else self._not_picker_ids).add(message_id)
        return mine

    @staticmethod
    def _role(guild: discord.Guild, emoji: str, *, removed: bool = False) -> discord.Role | None:
        lang = language_for(emoji, removed=removed)
        if lang is None:
            return None
        role = discord.utils.get(guild.roles, name=lang.role_name)
        if role is None:
            log.warning("language role %r does not exist; run the setup tool", lang.role_name)
        return role

    # ---------------------------------------------------------------- events

    async def _handle(self, payload: discord.RawReactionActionEvent, *, added: bool) -> None:
        if self.channel_id is None or payload.channel_id != self.channel_id:
            return
        emoji = str(payload.emoji)
        # A retired flag (LEGACY_FLAGS) counts only when it is taken away.
        if language_for(emoji, removed=not added) is None or payload.guild_id is None:
            return
        guild = self.bot.get_guild(payload.guild_id)
        channel = await self._channel()
        if guild is None or channel is None:
            return
        member = payload.member or guild.get_member(payload.user_id)
        if member is None:
            try:
                member = await guild.fetch_member(payload.user_id)
            except discord.HTTPException:
                return
        author_id = getattr(payload, "message_author_id", None) if added else None
        role = self._role(guild, emoji, removed=not added)
        if role is None:
            return

        action = decide(
            added=added,
            in_picker_channel=True,
            on_bot_message=await self._is_picker(channel, payload.message_id, author_id),
            reactor_is_bot=member.bot,
            emoji=emoji,
            can_view_channel=channel.permissions_for(member).view_channel,
            has_role=role in member.roles,
        )
        await self._apply(member, role, action)

    async def _apply(self, member: discord.Member, role: discord.Role, action: Action) -> None:
        try:
            if action is Action.GRANT:
                await member.add_roles(role, reason=REASON)
                log.info("gave %s the role %s", member, role.name)
            elif action is Action.REVOKE:
                await member.remove_roles(role, reason=REASON)
                log.info("took the role %s from %s", role.name, member)
        except discord.HTTPException:
            log.warning("could not change %s's role %s", member, role.name, exc_info=True)

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent) -> None:
        try:
            await self._handle(payload, added=True)
        except Exception:
            log.exception("language picker failed on a reaction")

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload: discord.RawReactionActionEvent) -> None:
        try:
            await self._handle(payload, added=False)
        except Exception:
            log.exception("language picker failed on a removed reaction")

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Give roles for flags clicked while the bot was away. Add-only.

        A reaction removed during a restart is not undone here: stripping
        roles from a start-up scan is where a misread channel would hurt.
        """
        try:
            await self._reconcile()
        except Exception:
            log.exception("language picker catch-up failed")

    async def _reconcile(self) -> None:
        channel = await self._channel()
        if channel is None or self.bot.user is None:
            return
        guild = channel.guild
        granted = 0
        async for message in channel.history(limit=PICKER_HISTORY):
            if message.author.id != self.bot.user.id:
                self._not_picker_ids.add(message.id)
                continue
            self._picker_ids.add(message.id)
            for reaction in message.reactions:
                emoji = str(reaction.emoji)
                if emoji not in BY_FLAG:
                    continue
                role = self._role(guild, emoji)
                if role is None:
                    continue
                async for user in reaction.users():
                    member = guild.get_member(user.id)
                    if member is None:
                        continue
                    action = decide(
                        added=True, in_picker_channel=True, on_bot_message=True,
                        reactor_is_bot=member.bot, emoji=emoji,
                        can_view_channel=channel.permissions_for(member).view_channel,
                        has_role=role in member.roles,
                    )
                    if action is Action.GRANT:
                        await self._apply(member, role, action)
                        granted += 1
        log.info("language picker caught up: %d role(s) given", granted)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Languages(bot))

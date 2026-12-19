"""Gift codes read from the Discord channels that announce them.

The dws-gift-code server follows two announcement channels: the official
server's #all-gift-code (into #official-gift-code) and ATLANTIS's #gift-codes
(into #atlantis-gift-code). Discord pushes every post in them to the bot over
the connection it already holds, so watching costs nothing between posts.

Both write the code marked up: the official posts as `CODE` after "Gift
Code:", ATLANTIS as a `CODE` heading, and before November in **bold**. A
marked-up run of capitals and digits is a code; the headings and instructions
around it ("**Gift Code:**", "**Claim your rewards…**") have spaces or lower
case, so they are not. Each code is stored once, whoever posts it first.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .models import GiftCode

_MARKED = re.compile(r"`([A-Z0-9]{4,40})`|\*\*([A-Z0-9]{4,40})\*\*")
# How far back a catch-up after a restart reads: codes older than this have
# almost always expired, and asking the site about each would only close them.
CATCH_UP = timedelta(days=14)
CATCH_UP_MESSAGES = 20


def extract_codes(text: str) -> list[str]:
    """The codes in a post, each once, in the order they appear."""
    seen: list[str] = []
    for backticked, bold in _MARKED.findall(text or ""):
        code = backticked or bold
        if code not in seen:
            seen.append(code)
    return seen


def is_recent(posted: datetime, now: datetime) -> bool:
    return now - posted <= CATCH_UP


async def ingest(
    maker: async_sessionmaker[AsyncSession], codes: list[str], note: str,
    source: str = "discord",
) -> list[str]:
    """Store the codes not already listed. Returns the ones that were new.

    `note` says where the code was seen ("#official-gift-code"); the
    #gift-codes post shows it.
    """
    added: list[str] = []
    async with maker() as session:
        for code in codes:
            # Whether the site ignores case is unknown, so two spellings count as one.
            clash = await session.scalar(
                select(GiftCode.id).where(func.lower(GiftCode.code) == code.lower())
            )
            if clash is not None or code.lower() in (a.lower() for a in added):
                continue
            session.add(GiftCode(
                code=code, source=source, note=note, created_by_name="PoU Bot",
            ))
            added.append(code)
        await session.commit()
    return added

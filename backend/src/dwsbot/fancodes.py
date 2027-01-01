"""Gift codes from the two fan sites that list a new one within minutes.

Some codes are never posted in the followed Discord channels or the official
website's news: HAPPYNY2027 (2027-01-01) reached only these two, a minute apart.

- Dark War Rewards posts each code in its public Telegram channel. Telegram
  serves the channel's latest 20 posts as a plain web page, no account needed.
- ATLANTIS lists every code it redeems on its gift-codes page, with when it was
  added and whether it still works. Its Discord channel, which the bot follows,
  repeats most of them but not all.

Neither is the game's publisher, so a code from here is a tip, not a fact. It
goes through `giftwatch.ingest` like any other, and #gift-codes only shows a
code once it has redeemed for a member, so a wrong one is never announced.
"""
from __future__ import annotations

import html
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .giftwatch import ingest, is_recent

log = logging.getLogger(__name__)

# gift_codes.source is a VARCHAR(16).
SOURCE = "fan site"
# Both pages are under 20 kB, and a code can run out within the day.
POLL_MINUTES = 5


@dataclass(frozen=True)
class Listed:
    code: str
    added: datetime


_TAG = re.compile(r"<[^>]*>")
_TG_POST = re.compile(r'(?=<div class="tgme_widget_message_wrap)')
_TG_TEXT = re.compile(r'tgme_widget_message_text[^>]*>(.*?)</div>', re.S)
_TG_TIME = re.compile(r'<time[^>]*\bdatetime="([^"]+)"')
# "✅ New Gift Code / Code: HAPPYNY2027 / Status: VALID". Posts that say anything
# but VALID are left alone.
_TG_CODE = re.compile(r"\bCode:\s*([A-Z0-9]{4,40})\s+Status:\s*VALID\b")

# One entry of the data the ATLANTIS page is drawn from:
# {id:"…",code:"HAPPYNY2027",label:null,active:!0,created_at:"…",…}
_AT_ENTRY = re.compile(
    r'\bcode:"([A-Z0-9]{4,40})"[^{}]*?\bactive:(!0|!1|true|false)\b'
    r'[^{}]*?\bcreated_at:"([^"]+)"'
)


def _when(value: str) -> datetime | None:
    try:
        when = datetime.fromisoformat(value)
    except ValueError:
        return None
    return when if when.tzinfo else None


def parse_telegram(page: str) -> list[Listed]:
    found: list[Listed] = []
    for post in _TG_POST.split(page)[1:]:
        text, time = _TG_TEXT.search(post), _TG_TIME.search(post)
        if not text or not time:
            continue
        code = _TG_CODE.search(html.unescape(_TAG.sub(" ", text.group(1))))
        when = _when(time.group(1))
        if code and when:
            found.append(Listed(code.group(1), when))
    return found


def parse_atlantis(page: str) -> list[Listed]:
    """The codes the page still counts as working."""
    found: list[Listed] = []
    for code, active, added in _AT_ENTRY.findall(page):
        when = _when(added)
        if when and active in ("!0", "true"):
            found.append(Listed(code, when))
    return found


@dataclass(frozen=True)
class Site:
    url: str
    # Where the code was seen, as the #gift-codes post's footer shows it.
    note: str
    parse: Callable[[str], list[Listed]]


SITES = (
    Site("https://t.me/s/darkwarrewards", "the Dark War Rewards Telegram", parse_telegram),
    Site("https://atlantisdws.com/gift-codes", "ATLANTIS's gift-codes page", parse_atlantis),
)


class FanWatch:
    """Remembers what it has handed over, for as long as the process lives.

    So a code an admin deletes does not come straight back at the next poll.
    """

    def __init__(self, sites: tuple[Site, ...] = SITES) -> None:
        self.sites = sites
        self.seen: set[str] = set()
        self.failing: set[str] = set()

    async def _read(self, client: httpx.AsyncClient, site: Site) -> list[Listed]:
        try:
            resp = await client.get(site.url)
            resp.raise_for_status()
            listed = site.parse(resp.text)
            problem = None if listed else "no codes on the page; has its layout changed?"
        except httpx.HTTPError as exc:
            listed, problem = [], repr(exc)
        # Said once when it breaks and once when it is back, not every 5 minutes.
        if problem and site.url not in self.failing:
            self.failing.add(site.url)
            log.warning("cannot read gift codes from %s: %s", site.url, problem)
        elif not problem and site.url in self.failing:
            self.failing.discard(site.url)
            log.info("reading gift codes from %s again", site.url)
        return listed

    async def poll(
        self, client: httpx.AsyncClient, maker: async_sessionmaker[AsyncSession],
        now: datetime,
    ) -> list[str]:
        """Read both sites and store any new code. Returns the codes that were new."""
        added: list[str] = []
        for site in self.sites:
            fresh: list[str] = []
            # Oldest first, so the table lists them in the order they came out.
            for item in sorted(await self._read(client, site), key=lambda i: i.added):
                if (
                    item.code not in self.seen and item.code not in fresh
                    and is_recent(item.added, now)
                ):
                    fresh.append(item.code)
            if fresh:
                added += await ingest(maker, fresh, site.note, source=SOURCE)
                self.seen.update(fresh)     # only once they are safely stored
        return added

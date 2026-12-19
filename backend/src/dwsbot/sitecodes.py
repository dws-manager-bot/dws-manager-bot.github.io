"""Gift codes from the news on the game's own website.

Every Friday or Saturday darkwar-survival.com posts "Official Website Exclusive
Redemption Code" (KO: 공식 홈페이지 전용 교환 코드) with a line such as
`Redemption Code: WEBADVENTCALENDAR`. The Discord channels repeat it late or
not at all, so the bot reads the site itself.

The site is a single-page app over a JSON API on pay.darkwar-survival.com, the
host behind its store: `getsite_new.php` lists the latest ~57 posts (id, title,
time) and `getsite.php` returns one post's text. Neither needs a login. A poll
is one request for the list; a post is opened only when it is new, recent and
titled like a code post, so a week of polling opens about one post.

A code found here goes through `giftwatch.ingest` like a channel's code, so the
redeemer and the #gift-codes post treat it the same, and a code already posted
on Discord is not added twice.
"""
from __future__ import annotations

import html
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .giftwatch import ingest, is_recent
from .servertime import to_server

log = logging.getLogger(__name__)

API = "https://pay.darkwar-survival.com/"
LIST_URL = API + "getsite_new.php"
POST_URL = API + "getsite.php"
LANG = "en"

# gift_codes.source is a VARCHAR(16); the note is what the #gift-codes post's
# footer and the Gift codes page show ("Seen in the official website news").
SOURCE = "official site"
NOTE = "the official website news"

# The code goes up on Friday or Saturday (server time); any other day an hour is
# soon enough to catch a stray one.
BUSY_DAYS = {4, 5}  # weekday(): Monday is 0
BUSY_MINUTES = 15
QUIET_MINUTES = 60

_TAG = re.compile(r"<[^>]*>")
# The label in any case, with an ASCII or full-width colon; the code itself is
# in capitals and digits, which is how the redeemer and the channels write it.
# "Redemption Code QTY: 30,000" sits a few lines below and must not match.
_CODE = re.compile(
    r"(?i:redemption\s+code|교환\s*코드)\s*[:：]\s*([A-Z0-9]{4,40})(?![A-Za-z0-9])"
)


@dataclass(frozen=True)
class Post:
    id: str
    title: str
    posted: datetime


def plain(text: str | None) -> str:
    """Text without markup. Titles carry the game's own `<color=…>` tags."""
    # A tag becomes a space, so "WEBCODE<br>Valid" does not run into one word.
    return html.unescape(_TAG.sub(" ", text or ""))


def extract_code(content: str | None) -> str | None:
    match = _CODE.search(plain(content))
    return match.group(1) if match else None


def is_code_post(title: str) -> bool:
    text = plain(title).lower()
    return "code" in text or "코드" in text


def poll_minutes(now: datetime) -> int:
    """Minutes until the next look at the list."""
    return BUSY_MINUTES if to_server(now).weekday() in BUSY_DAYS else QUIET_MINUTES


def _posted(value: str) -> datetime:
    # The site gives no zone. Taken as UTC: hours either way do not matter
    # against a 14-day window.
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)


def parse_list(body: object) -> list[Post]:
    """The posts in a list response, newest first as the site sends them."""
    rows = body.get("latest_content") if isinstance(body, dict) else None
    posts: list[Post] = []
    for row in rows if isinstance(rows, list) else []:
        try:
            posts.append(Post(str(row["id"]), plain(row.get("title")).strip(),
                              _posted(row["createTime"])))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return posts


async def _fetch(client: httpx.AsyncClient, url: str, payload: dict) -> object:
    resp = await client.post(url, json=payload)
    resp.raise_for_status()
    # Served as text/html, but the body is JSON.
    return resp.json()


class SiteWatch:
    """Remembers the posts already read, for as long as the process lives.

    After a restart the first poll reads the recent code posts again; their
    codes are already stored, so `ingest` passes over them.
    """

    def __init__(self) -> None:
        self.read: set[str] = set()

    async def new_codes(self, client: httpx.AsyncClient, now: datetime) -> list[str]:
        try:
            posts = parse_list(await _fetch(client, LIST_URL, {"lang": LANG}))
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("could not read the official site's news list: %s", exc)
            return []
        if not posts:
            log.warning("the official site's news list had no posts in it")
            return []

        codes: list[str] = []
        # Oldest first, so the table lists them in the order they were posted.
        for post in reversed(posts):
            if post.id in self.read:
                continue
            if not is_code_post(post.title) or not is_recent(post.posted, now):
                self.read.add(post.id)
                continue
            try:
                body = await _fetch(client, POST_URL, {"lang": LANG, "id": post.id})
            except (httpx.HTTPError, ValueError) as exc:
                # Left unread, so the next poll tries it again.
                log.warning("could not read official site post %s: %s", post.id, exc)
                continue
            self.read.add(post.id)
            code = extract_code(body.get("content") if isinstance(body, dict) else None)
            if code is None:
                # Said once per post: most likely the site has changed its wording.
                log.warning("official site post %s (%r) looks like a code post, "
                            "but no code was found in it", post.id, post.title)
            elif code not in codes:
                codes.append(code)
        return codes

    async def poll(
        self, client: httpx.AsyncClient, maker: async_sessionmaker[AsyncSession],
        now: datetime,
    ) -> list[str]:
        """Read the news and store any new code. Returns the codes that were new."""
        codes = await self.new_codes(client, now)
        return await ingest(maker, codes, NOTE, source=SOURCE) if codes else []

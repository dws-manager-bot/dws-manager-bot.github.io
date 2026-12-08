"""Application settings, loaded from environment (12-factor) with .env fallback."""
from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # --- Discord bot ---
    discord_token: str = Field(..., description="Bot token from the Discord developer portal")
    guild_id: int = Field(..., description="Alliance Discord server ID")

    # --- Discord OAuth2 (backoffice login) ---
    discord_client_id: str = ""
    discord_client_secret: str = ""
    # Where Discord sends the user back to. Must exactly match a redirect URI
    # registered on the application, and points at THIS api, not the SPA.
    oauth_redirect_uri: str = "https://dws-api.xronocore.qzz.io/auth/callback"
    # Where the API bounces the browser once a session is minted.
    frontend_url: str = "https://pou.migrate413.com"

    # Discord role names that may use the admin pages and admin bot commands.
    admin_roles: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["Beasts", "R5"]
    )
    # Role names that may sign in to the site's alliance pages. Admin roles
    # count as well, so this lists only the roles that are not admin roles.
    member_roles: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["Members"]
    )

    # --- Gift codes ---
    # Whether every alliance member (a member or admin role, as for the site)
    # may use /giftcode login. Off, only the accounts listed below may.
    gift_login_open: bool = False
    # Discord accounts that may use /giftcode login whatever their roles.
    gift_login_discord_ids: Annotated[list[int], NoDecode] = Field(default_factory=list)
    # Channels whose posts are read for gift codes: the followed announcement
    # channels in the dws-gift-code server. Empty means none are watched.
    gift_code_channel_ids: Annotated[list[int], NoDecode] = Field(default_factory=list)
    # The alliance channel where a code is posted once it has worked for
    # someone (PoU's #gift-codes). None: codes are not posted.
    gift_code_announce_channel_id: int | None = None

    # --- Language channels ---
    # PoU's #language-support: a member reacts with a flag on the bot's picker
    # message there and gets that language's role, which shows them the
    # matching #announcements-<code> channel. None: the picker is switched off.
    language_channel_id: int | None = None

    # --- Database ---
    database_url: str = Field(
        default="postgresql+asyncpg://dws_manager@192.168.1.136:5432/dws_manager"
    )

    # --- Security ---
    jwt_secret: str = Field(..., description="HMAC key for backoffice session tokens")
    jwt_ttl_hours: int = 12

    # Origins allowed to call this API from a browser. The custom domain is the
    # production one; localhost entries make `npm run dev` work. The site moved
    # to pou.migrate413.com on 2026-12-04, when actuallyplaying.com stopped
    # resolving for some members; the old addresses stay for anyone still on them.
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "https://pou.migrate413.com",
            "https://pou.actuallyplaying.com",
            "https://pou.actuallygaming.com",
            # The Pages address. Login returns to whichever of these the
            # browser started from, so each must be listed.
            "https://dws-manager-bot.github.io",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8742",
        ]
    )

    # --- Runtime ---
    timezone: str = "Asia/Seoul"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    log_level: str = "INFO"

    @field_validator(
        "admin_roles", "member_roles", "cors_origins",
        "gift_login_discord_ids", "gift_code_channel_ids", mode="before",
    )
    @classmethod
    def _split_csv(cls, v):
        """Accept both a JSON list and a plain comma-separated env string."""
        if isinstance(v, str) and not v.strip().startswith("["):
            return [item.strip() for item in v.split(",") if item.strip()]
        return v

    @property
    def oauth_enabled(self) -> bool:
        return bool(self.discord_client_id and self.discord_client_secret)


@lru_cache
def get_settings() -> Settings:
    return Settings()

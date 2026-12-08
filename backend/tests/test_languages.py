"""The language picker: its table and the grant/revoke decision."""
from __future__ import annotations

import pytest

from dwsbot.discord_bot.languages import (
    BY_CODE,
    HOW_TO,
    LANGUAGES,
    LEGACY_FLAGS,
    Action,
    decide,
    language_for,
    picker_description,
    role_name_for,
)


def test_fourteen_languages_without_english():
    assert len(LANGUAGES) == 14
    assert "en" not in BY_CODE
    assert {lang.code for lang in LANGUAGES} == {
        "ko", "ja", "zh-Hant", "fr", "de", "th", "pt", "es", "tr", "it", "ar", "vi", "id",
        "zh-Hans",
    }


def test_flags_roles_and_channels_are_unique():
    for attr in ("flag", "role_name", "channel_name"):
        values = [getattr(lang, attr) for lang in LANGUAGES]
        assert len(set(values)) == len(values), attr


def test_names():
    ko = BY_CODE["ko"]
    assert ko.role_name == "🇰🇷 Korean"
    assert ko.channel_name == "announcements-ko"
    # Discord channel names are lower case; the game's code is not.
    assert BY_CODE["zh-Hant"].channel_name == "announcements-zh-hant"


def test_arabic_flag_is_the_games():
    """The game's CountryCodeToLanguage maps AE to Arabic and has no SA."""
    assert BY_CODE["ar"].flag == "🇦🇪"
    assert BY_CODE["ar"].role_name == "🇦🇪 Arabic"
    assert language_for("🇸🇦") is None


def test_every_language_has_a_how_to():
    assert set(HOW_TO) == set(BY_CODE)
    for code, text in HOW_TO.items():
        assert "{flag}" in text and "{channel}" in text, code


def test_picker_description():
    channels = {lang.code: f"<#{10**18 + i}>" for i, lang in enumerate(LANGUAGES)}
    text = picker_description(LANGUAGES, channels, "<#1234567890123456789>")
    assert text.startswith("We will try to serve translated announcements")
    assert "<#1234567890123456789>" in text
    lines = text.split("\n\n")[-1].split("\n")
    assert len(lines) == 14
    for lang, line in zip(LANGUAGES, lines, strict=True):
        assert line.startswith(f"{lang.flag} **{lang.native}** — ")
        assert channels[lang.code] in line
        assert line.count(lang.flag) == 2
    assert len(text) <= 4096                       # embed description limit


def test_simplified_chinese():
    """China's flag, as the game's CountryCodeToLanguage maps CN to Chinese."""
    zh = BY_CODE["zh-Hans"]
    assert zh.flag == "🇨🇳"
    assert zh.native == "简体中文"
    assert zh.role_name == "🇨🇳 Simplified Chinese"
    assert zh.channel_name == "announcements-zh-hans"
    assert language_for("🇨🇳") is zh
    assert role_name_for("🇨🇳") == "🇨🇳 Simplified Chinese"


def test_traditional_chinese_is_hong_kongs_flag():
    """HK, which the game's CountryCodeToLanguage also maps to Traditional."""
    zh = BY_CODE["zh-Hant"]
    assert zh.flag == "🇭🇰"
    assert zh.role_name == "🇭🇰 Traditional Chinese"
    assert zh.channel_name == "announcements-zh-hant"
    assert language_for("🇭🇰") is zh


def test_the_chinese_are_last():
    """Both flags were added to the live picker after the other 12, and setup.py
    appends a missing reaction at the end: listed last, Traditional then
    Simplified, the text and the reactions keep one order."""
    assert [lang.code for lang in LANGUAGES] == [
        "ko", "ja", "th", "vi", "id", "tr", "de", "it", "fr", "es", "pt", "ar",
        "zh-Hant", "zh-Hans",
    ]


def test_old_taiwan_flag_counts_only_when_removed():
    assert LEGACY_FLAGS == {"🇹🇼": "zh-Hant"}
    assert "🇹🇼" not in {lang.flag for lang in LANGUAGES}
    assert language_for("🇹🇼") is None
    assert role_name_for("🇹🇼") is None
    assert language_for("🇹🇼", removed=True) is BY_CODE["zh-Hant"]
    # Removal does not widen the table beyond the legacy flags.
    assert language_for("🇺🇸", removed=True) is None
    for flag, code in LEGACY_FLAGS.items():
        assert code in BY_CODE and flag not in {lang.flag for lang in LANGUAGES}


def test_lookup_by_flag():
    assert language_for("🇯🇵") is BY_CODE["ja"]
    assert role_name_for("🇭🇰") == "🇭🇰 Traditional Chinese"
    assert language_for("👍") is None
    assert role_name_for("🇺🇸") is None


BASE = dict(
    added=True, in_picker_channel=True, on_bot_message=True, reactor_is_bot=False,
    emoji="🇰🇷", can_view_channel=True, has_role=False,
)


def test_grant_on_a_flag():
    assert decide(**BASE) is Action.GRANT


def test_no_grant_twice():
    assert decide(**{**BASE, "has_role": True}) is Action.NONE


def test_guests_get_nothing():
    """The channel is Members-only; anyone who cannot see it gets no role."""
    assert decide(**{**BASE, "can_view_channel": False}) is Action.NONE


@pytest.mark.parametrize("override", [
    {"in_picker_channel": False},
    {"on_bot_message": False},
    {"reactor_is_bot": True},
    {"emoji": "👍"},
])
def test_ignored(override):
    assert decide(**{**BASE, **override}) is Action.NONE
    assert decide(**{**BASE, **override, "added": False, "has_role": True}) is Action.NONE


def test_removing_the_flag_removes_the_role():
    assert decide(**{**BASE, "added": False, "has_role": True}) is Action.REVOKE
    # Even for a member who can no longer see the channel.
    assert decide(**{**BASE, "added": False, "has_role": True,
                     "can_view_channel": False}) is Action.REVOKE


def test_removing_the_old_taiwan_flag_removes_the_role():
    """Members who clicked 🇹🇼 before it became 🇭🇰 keep the (renamed) role;
    taking the old reaction away still takes the role away."""
    old = {**BASE, "emoji": "🇹🇼"}
    assert decide(**{**old, "added": False, "has_role": True}) is Action.REVOKE
    assert decide(**{**old, "added": False}) is Action.NONE


def test_clicking_the_old_taiwan_flag_gives_nothing():
    assert decide(**{**BASE, "emoji": "🇹🇼"}) is Action.NONE


def test_removing_without_the_role_does_nothing():
    assert decide(**{**BASE, "added": False}) is Action.NONE


def test_cog_imports_and_bot_lists_it():
    from dwsbot.discord_bot.bot import COGS
    from dwsbot.discord_bot.cogs import languages  # noqa: F401

    assert "dwsbot.discord_bot.cogs.languages" in COGS

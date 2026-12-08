"""The language picker's table, and the decisions it makes.

A member of PoU reacts with a flag in #language-support and gets that
language's role; the role is what shows them #announcements-<code>. English
has no entry: #announcements itself is English and everyone sees it.

Everything here is pure so it can be tested without a gateway. The cog
(`cogs/languages.py`) does the Discord side, and `tools/discord-language/setup.py`
creates the roles and channels from the same names.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


@dataclass(frozen=True)
class Language:
    code: str      # the game's language code, as in the image folders
    flag: str      # the reaction members click
    english: str
    native: str

    @property
    def role_name(self) -> str:
        return f"{self.flag} {self.english}"

    @property
    def channel_name(self) -> str:
        return f"announcements-{self.code.lower()}"


# The 14 non-English languages the game ships. The first 12 are in the order
# the Temple Strife posts list them; the two Chinese come last, Traditional then
# Simplified, because their flags were added to the live picker after the rest
# and setup.py appends a missing reaction at the end. Listed anywhere else, the
# text and the reactions would disagree on order.
# The flag is the one most of our members would look for, and for Arabic and
# Chinese it is one the game's own CountryCodeToLanguage maps to that language:
# AE to Arabic (it has no SA), HK to Traditional and CN to Simplified Chinese.
# Traditional was 🇹🇼 until 12-08; see LEGACY_FLAGS.
LANGUAGES: tuple[Language, ...] = (
    Language("ko", "🇰🇷", "Korean", "한국어"),
    Language("ja", "🇯🇵", "Japanese", "日本語"),
    Language("th", "🇹🇭", "Thai", "ไทย"),
    Language("vi", "🇻🇳", "Vietnamese", "Tiếng Việt"),
    Language("id", "🇮🇩", "Indonesian", "Bahasa Indonesia"),
    Language("tr", "🇹🇷", "Turkish", "Türkçe"),
    Language("de", "🇩🇪", "German", "Deutsch"),
    Language("it", "🇮🇹", "Italian", "Italiano"),
    Language("fr", "🇫🇷", "French", "Français"),
    Language("es", "🇪🇸", "Spanish", "Español"),
    Language("pt", "🇧🇷", "Portuguese", "Português"),
    Language("ar", "🇦🇪", "Arabic", "اللغة العربية"),
    Language("zh-Hant", "🇭🇰", "Traditional Chinese", "繁體中文"),
    Language("zh-Hans", "🇨🇳", "Simplified Chinese", "简体中文"),
)

# Flags a language used to have. A member who clicked one before the change
# still holds the role (setup.py renames it in place), so taking that old
# reaction away must still take the role away. Removals only: clicking an old
# flag gives nothing.
LEGACY_FLAGS: dict[str, str] = {"🇹🇼": "zh-Hant"}

# The picker's how-to, one line per language, written in that language.
# {flag} is the reaction, {channel} the language's channel (a mention).
HOW_TO: dict[str, str] = {
    "ko": "{flag} 반응을 누르면 {channel} 채널이 보이고, 반응을 취소하면 다시 숨겨집니다.",
    "ja": "{flag} のリアクションを押すと {channel} が表示され、外すと再び非表示になります。",
    "zh-Hant": "按下 {flag} 反應即可看到 {channel}，取消反應就會再次隱藏。",
    "th": "กดรีแอคชัน {flag} เพื่อแสดงช่อง {channel} และยกเลิกรีแอคชันเพื่อซ่อนอีกครั้ง",
    "vi": "Thả biểu cảm {flag} để hiện kênh {channel}; gỡ biểu cảm để ẩn lại.",
    "id": ("Beri reaksi {flag} untuk menampilkan {channel}; "
           "hapus reaksinya untuk menyembunyikannya lagi."),
    "tr": ("{channel} kanalını görmek için {flag} tepkisini ekle; "
           "tepkiyi kaldırınca kanal yeniden gizlenir."),
    "de": ("Reagiere mit {flag}, um {channel} zu sehen; "
           "entferne die Reaktion, um den Kanal wieder auszublenden."),
    "it": "Reagisci con {flag} per vedere {channel}; togli la reazione per nasconderlo di nuovo.",
    "fr": ("Réagis avec {flag} pour afficher {channel} ; "
           "retire la réaction pour le masquer à nouveau."),
    "es": "Reacciona con {flag} para ver {channel}; quita la reacción para ocultarlo de nuevo.",
    "pt": "Reaja com {flag} para ver {channel}; remova a reação para ocultá-lo de novo.",
    "ar": "تفاعل بـ {flag} لإظهار قناة {channel}، وأزل التفاعل لإخفائها مرة أخرى.",
    "zh-Hans": "点击 {flag} 反应即可看到 {channel}，取消反应后会再次隐藏。",
}

PICKER_INTRO = (
    "We will try to serve translated announcements in each language, but "
    "sometimes we may not have enough time to translate them all. In that "
    "case, please refer to our default announcement in English in {english}. "
    "Thank you.\n\n"
    "PoU announcements in your own language. English stays in {english} for "
    "everyone; each language below has its own channel, and you can pick as "
    "many as you like. React with a flag below to show that channel, and "
    "remove the reaction to hide it again."
)


def picker_description(langs, channels: dict[str, str], english: str) -> str:
    """The picker embed's text: the English intro, then one line per language.

    `channels` maps a language code to how its channel is written (a `<#id>`
    mention, or `#name` before it exists); `english` is #announcements the same way.
    """
    lines = [
        f"{lang.flag} **{lang.native}** — "
        + HOW_TO[lang.code].format(flag=lang.flag, channel=channels[lang.code])
        for lang in langs
    ]
    return PICKER_INTRO.format(english=english) + "\n\n" + "\n".join(lines)


BY_FLAG: dict[str, Language] = {lang.flag: lang for lang in LANGUAGES}
BY_CODE: dict[str, Language] = {lang.code: lang for lang in LANGUAGES}


def language_for(emoji: str, *, removed: bool = False) -> Language | None:
    """The language a reaction stands for; None for any other emoji.

    With `removed`, a retired flag in LEGACY_FLAGS also counts.
    """
    lang = BY_FLAG.get(emoji)
    if lang is None and removed and emoji in LEGACY_FLAGS:
        return BY_CODE[LEGACY_FLAGS[emoji]]
    return lang


def role_name_for(emoji: str) -> str | None:
    lang = language_for(emoji)
    return lang.role_name if lang else None


class Action(Enum):
    GRANT = "grant"
    REVOKE = "revoke"
    NONE = "none"


def decide(
    *,
    added: bool,
    in_picker_channel: bool,
    on_bot_message: bool,
    reactor_is_bot: bool,
    emoji: str,
    can_view_channel: bool,
    has_role: bool,
) -> Action:
    """What one reaction event should do to the reacting member's roles.

    `can_view_channel` is the Members-only gate: the picker channel is hidden
    from Guests, so a member who cannot see it (demoted since, say) gets no
    language role. Taking a reaction away always removes the role, whatever
    the member can see now.
    """
    if not (in_picker_channel and on_bot_message) or reactor_is_bot:
        return Action.NONE
    if language_for(emoji, removed=not added) is None:
        return Action.NONE
    if added:
        return Action.GRANT if can_view_channel and not has_role else Action.NONE
    return Action.REVOKE if has_role else Action.NONE

"""Uzbek for the instant commands (instant.py): the few requests that run
without a model, said in Uzbek.

`english` turns one of them into the English phrase instant.match already
knows ("Kalkulyatorni och" -> "open Calculator", "pastga aylantir" -> "scroll
down"), or returns None and the request goes on as it is. Exact phrasings
only, like the English ones: anything longer or with a second step ("Yandexni
och va YouTube'ga kir") stays with the model.

Why: without this every Uzbek request went to the planner, a second or more
for what English does at once, and a planner can talk itself out of a plain
"open the calculator" (one answered that Drive mode was needed, with Drive on,
after reading those words on the screen).

Both Latin alphabets are read (o', sh, ch and ö, ş, ç); app names stay as
they are said, except the ones Uzbek has its own word for (APPS).
"""

from __future__ import annotations

import re

# Uzbek words for apps whose name is not what an Uzbek speaker calls them.
APPS = {
    "kalkulyator": "Calculator",
    "hisoblagich": "Calculator",
    "eslatmalar": "Reminders",
    "qaydlar": "Notes",
    "xabarlar": "Messages",
    "rasmlar": "Photos",
    "fotolar": "Photos",
    "soat": "Clock",
    "ob-havo": "Weather",
    "kitoblar": "Books",
    "kontaktlar": "Contacts",
}
# Uzbek words for a kind of app, not one app: the English kind word that
# default_apps.kind_of reads, so the computer's default for it opens
# ("brauzerni och" opens the default browser, not every browser).
KINDS = {
    "brauzer": "browser",
    "veb brauzer": "browser",
    "veb-brauzer": "browser",
    "internet": "browser",
    "pochta": "email client",
    "elektron pochta": "email client",
    "email": "email client",
    "taqvim": "default calendar",
    "kalendar": "default calendar",
    "xarita": "default maps",
    "xaritalar": "default maps",
    "musiqa": "music player",
    "musiqa pleyer": "music player",
    "musiqa pleyeri": "music player",
    "pleyer": "music player",
    "video": "video player",
    "video pleyer": "video player",
    "video pleyeri": "video player",
    "rasm ko'ruvchi": "image viewer",
    "pdf": "pdf reader",
    "pdf o'quvchi": "pdf reader",
    "matn muharriri": "text editor",
    "hujjat muharriri": "word processor",
    "jadval": "spreadsheet editor",
    "jadval dasturi": "spreadsheet editor",
}
SETTINGS = {"sozlamalar", "sozlamalarni", "tizim sozlamalari", "tizim sozlamalarini"}
_FOLD = str.maketrans({"ö": "o'", "Ö": "O'", "ğ": "g'", "Ğ": "G'", "’": "'", "ʻ": "'", "‘": "'", "ʼ": "'", "`": "'"})
_POLITE = re.compile(r"^(?:iltimos[,\s]+|freefall[,\s]+)+|[,\s]+iltimos$", re.I)
# "och", "oching", "ochgin", "ochib ber", "ochib bering", "ishga tushir".
_OPEN = re.compile(
    r"^(?P<name>.+?)\s+(?:och(?:ing|gin)?|ochib\s+ber(?:ing)?|ishga\s+tushir(?:ing)?)$",
    re.I,
)
# "Telegram ilovasini", "Firefox brauzerini": the word after a name says what it is.
_KIND = re.compile(r"\s+(?:ilova|dastur|programma|brauzer)(?:s?i)?(?:ni)?$", re.I)
_CASE = re.compile(r"'?ni$", re.I)
# A name that points at something on screen, or a second step, is not an app.
_NOT_A_NAME = re.compile(r"^(?:shu|bu|o'sha|mana|uni|buni|shuni|hammasi)\b|\b(?:va|keyin|so'ng)\b|[,;]", re.I)
_SEARCH = re.compile(
    r"^(?P<site>youtube|google|github|wikipedia)'?(?:dan|da|ga)\s+(?P<query>.+?)(?:'?ni)?\s+(?:qidir|top|izla)(?:ing|gin)?$",
    re.I,
)
_TAB_WORD = r"(?:tab|varaq|vkladka|ichki\s+oyna)"
_PHRASES = [
    (rf"^yangi\s+{_TAB_WORD}(?:ni)?(?:\s+och(?:ing)?)?$", "new tab"),
    (rf"^keyingi\s+{_TAB_WORD}(?:ga)?(?:\s+o't(?:ing)?)?$", "next tab"),
    (rf"^oldingi\s+{_TAB_WORD}(?:ga)?(?:\s+(?:o't|qayt)(?:ing)?)?$", "previous tab"),
    (r"^(?:biroz|ozgina|sal)\s+pastga(?:\s+(?:aylantir|tush|sur)(?:ing)?)?$", "scroll down a little"),
    (r"^(?:biroz|ozgina|sal)\s+(?:yuqoriga|tepaga)(?:\s+(?:aylantir|chiq|sur)(?:ing)?)?$", "scroll up a little"),
    (r"^(?:ko'p(?:roq)?)\s+pastga(?:\s+(?:aylantir|tush|sur)(?:ing)?)?$", "scroll down a lot"),
    (r"^(?:ko'p(?:roq)?)\s+(?:yuqoriga|tepaga)(?:\s+(?:aylantir|chiq|sur)(?:ing)?)?$", "scroll up a lot"),
    (r"^pastga(?:\s+(?:aylantir|tush|sur|skroll\s+qil)(?:ing)?)?$", "scroll down"),
    (r"^(?:yuqoriga|tepaga)(?:\s+(?:aylantir|chiq|sur|skroll\s+qil)(?:ing)?)?$", "scroll up"),
    (r"^orqaga(?:\s+qayt(?:ing)?)?$", "go back"),
    (r"^oldinga(?:\s+o't(?:ing)?)?$", "go forward"),
    (r"^(?:sahifani\s+)?(?:yangila|qayta\s+yukla)(?:ng)?$", "reload"),
    (r"^kattalashtir(?:ing)?$", "zoom in"),
    (r"^(?:kichraytir|kichiklashtir)(?:ing)?$", "zoom out"),
    (r"^ikki\s+marta\s+bos(?:ing)?$", "double click"),
    (r"^(?:shu\s+yerni\s+|shu\s+yerga\s+|buni\s+|shuni\s+)?bos(?:ing)?$", "click"),
]
_PHRASES = [(re.compile(rx, re.I), phrase) for rx, phrase in _PHRASES]


def fold(text: str) -> str:
    """One spelling for matching: the common Latin letters, plain apostrophes,
    single spaces, no final full stop."""
    text = text.translate(_FOLD)
    for new, old in (("ş", "sh"), ("Ş", "Sh"), ("ç", "ch"), ("Ç", "Ch")):
        text = text.replace(new, old)
    return " ".join(text.split()).rstrip(".!").strip()


def _app(name: str, platform: str | None) -> str | None:
    """The app an Uzbek `open` names, or None when it is not a plain name."""
    name = _KIND.sub("", name).strip()
    if not name or len(name.split()) > 4 or _NOT_A_NAME.search(name):
        return None
    low = name.lower()
    bare = _CASE.sub("", low)
    if low in SETTINGS or bare in SETTINGS:
        return "System Settings" if (platform or "macos").lower().startswith("mac") else "Settings"
    for spoken in (bare, low):
        if spoken in KINDS:
            return KINDS[spoken]
        if spoken in APPS:
            return APPS[spoken]
    # "Safarini", "Telegram'ni": the name without its case ending, kept as
    # said. A name that would be left too short keeps it ("Mini").
    kept = _CASE.sub("", name)
    return kept if len(kept) >= 3 else name


def english(text: str, platform: str | None = None) -> str | None:
    """The English instant phrase for an Uzbek request, or None."""
    if not isinstance(text, str) or "\n" in text.strip() or len(text) > 200:
        return None
    request = _POLITE.sub("", fold(text)).strip()
    if not request:
        return None
    for rx, phrase in _PHRASES:
        if rx.match(request):
            return phrase
    if m := _SEARCH.match(request):
        query = m["query"].strip()
        return None if _NOT_A_NAME.search(query) else f"search {m['site'].lower()} for {query}"
    if m := _OPEN.match(request):
        app = _app(m["name"], platform)
        return f"open {app}" if app else None
    return None

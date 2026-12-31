"""Uzbek phrasings of the instant commands (instant_uz.py): matched as the
English phrase instant.py already knows, so they run without a model."""

import pytest

from freefall import instant, instant_uz


def match(text, app="Yandex"):
    return instant.match(text, last_scroll=None, now=0.0, platform="macos", app=app)


@pytest.mark.parametrize(
    "said, phrase",
    [
        ("Kalkulyatorni och.", "open Calculator"),
        ("Kalkulyatorni oç.", "open Calculator"),  # the 2026 alphabet
        ("Safari'ni och", "open Safari"),
        ("Telegram ilovasini oching", "open Telegram"),
        ("Yandex Musicni och", "open Yandex Music"),
        ("Sozlamalarni och", "open System Settings"),
        ("Iltimos, eslatmalarni och", "open Reminders"),
        ("Terminalni ishga tushir", "open Terminal"),
        ("pastga aylantir", "scroll down"),
        ("Biroz pastga tush", "scroll down a little"),
        ("ko'proq pastga", "scroll down a lot"),
        ("yuqoriga", "scroll up"),
        ("tepaga chiq", "scroll up"),
        ("keyingi tab", "next tab"),
        ("oldingi varaqqa qayt", None),  # not an exact phrasing: the model takes it
        ("oldingi tabga qayt", "previous tab"),
        ("Yangi tabni och", "new tab"),
        ("orqaga qayt", "go back"),
        ("oldinga o't", "go forward"),
        ("sahifani yangila", "reload"),
        ("kattalashtir", "zoom in"),
        ("kichraytir", "zoom out"),
        ("bos", "click"),
        ("shu yerni bos", "click"),
        ("ikki marta bos", "double click"),
        ("YouTube'dan o'zbek musiqa qidir", "search youtube for o'zbek musiqa"),
        ("Googledan ob-havoni qidir", "search google for ob-havo"),
    ],
)
def test_an_uzbek_command_is_its_english_phrase(said, phrase):
    assert instant_uz.english(said, "macos") == phrase
    if phrase is not None:
        assert match(said) is not None and match(said) == match(phrase)


@pytest.mark.parametrize(
    "said",
    [
        "Yandex brauzerni och va Youtube'ga kir.",  # a second step
        "Safari'ni och, keyin pochtani tekshir",
        "Shu faylni och",  # something on screen, not an app
        "Buni och",
        "och",
        "O'yinni o'yna",
        "Xatni yubor",
        "Kalkulyatorda ikki qo'shuv ikkini hisobla",
        "YouTube'dan musiqa qidir va birinchisini och",
        "open Calculator",  # English goes on as it is
        "",
    ],
)
def test_anything_else_goes_on_as_it_was_said(said):
    assert instant_uz.english(said, "macos") is None


def test_a_multi_step_uzbek_request_stays_with_the_model():
    assert match("Yandex brauzerni och va Youtube'ga kir.") is None
    assert match("O'yinni o'yna") is None


def test_settings_is_named_for_the_platform():
    assert instant_uz.english("sozlamalarni och", "macos") == "open System Settings"
    assert instant_uz.english("sozlamalarni och", "windows") == "open Settings"


def test_browser_shortcuts_still_need_a_browser_in_front():
    assert match("orqaga qayt", app="Yandex") is not None
    assert match("orqaga qayt", app="Mail") is None  # cmd+[ means something else there


def test_a_short_name_keeps_its_ending():
    assert instant_uz.english("Mini och") == "open Mini"
    assert instant_uz.english("Safarini och") == "open Safari"


# ------------------------------------------------------------------ kinds of app

DEFAULTS = {
    "browser": "Yandex",
    "mail": "Spark",
    "music": "Music",
    "video": "IINA",
    "pdf": "Preview",
    "calendar": "Fantastical",
}


def opened(text, resolver=DEFAULTS.get):
    i = instant.match(text, last_scroll=None, now=0.0, platform="macos", app="Yandex", default_app=resolver)
    return i.text if i is not None and i.kind == "open" else None


@pytest.mark.parametrize(
    "said, app",
    [
        ("Brauzerni och.", "Yandex"),
        ("open the browser", "Yandex"),
        ("open my web browser", "Yandex"),
        ("Pochtani och", "Spark"),
        ("open the email client", "Spark"),
        ("Musiqani och", "Music"),
        ("Video pleyerni och", "IINA"),
        ("PDF o'quvchini och", "Preview"),
        ("Taqvimni och", "Fantastical"),
    ],
)
def test_a_kind_of_app_opens_the_default_one(said, app):
    assert opened(said) == app


@pytest.mark.parametrize(
    "said, app",
    [
        ("Safari'ni och", "Safari"),
        ("Yandex'ni och", "Yandex"),
        ("Google Chrome'ni och", "Google Chrome"),
        ("Firefox brauzerini och", "Firefox"),
        ("Yandex brauzerni och", "Yandex"),
        ("open Safari", "Safari"),
        ("open Mail", "Mail"),  # an app's own name, even when the default mail app is another
        ("open Music", "Music"),
        ("open Calendar", "Calendar"),
        ("Kalkulyatorni och", "Calculator"),
    ],
)
def test_a_named_app_is_the_one_that_opens(said, app):
    assert opened(said) == app


def test_without_a_default_the_words_go_on_as_before():
    # A brain on another machine, or a system that names no default: the kind
    # word is opened as a name, finds no app, and the planner takes it.
    assert opened("open the browser", None) == "browser"
    assert opened("open the browser", lambda kind: None) == "browser"
    assert opened("Brauzerni och", None) == "browser"


def test_every_uzbek_kind_is_a_kind_the_system_can_be_asked_for():
    from freefall import default_apps

    assert {default_apps.kind_of(v) for v in instant_uz.KINDS.values()} <= set(default_apps.KINDS)
    assert default_apps.kind_of("Mail") is None and default_apps.kind_of("the Browser") == "browser"
    assert default_apps.default_app("no such kind") is None


def test_the_session_asks_this_computer_only_for_its_own_app(monkeypatch):
    import asyncio

    from freefall.config import Config
    from freefall.server.session import Session

    seen = []

    def match(text, **kw):
        seen.append(kw.get("default_app"))
        return None

    async def run(owner, local):
        s = Session(Config())
        s.owner = owner
        s.local = local
        monkeypatch.setattr(instant, "match", match)
        try:
            await s.start("open the browser", user=True)
        except Exception:  # noqa: BLE001  no key for the planner here
            pass
        await s.close()

    asyncio.run(run(True, False))
    asyncio.run(run(False, False))
    assert seen[0] is not None and seen[-1] is None

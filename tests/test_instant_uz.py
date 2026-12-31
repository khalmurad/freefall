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

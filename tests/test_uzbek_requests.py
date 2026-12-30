"""Uzbek in the offline decider (decide/local.py): spoken requests count as
addressed, and the words that send, delete, buy or pay raise the risk, in
the 2026 Latin alphabet tinyasr transcribes into, the older Latin one and
Cyrillic."""

import pytest

from freefall.decide import local
from freefall.decide.addressed import REQUEST


@pytest.mark.parametrize(
    "text",
    [
        "Safari brauzerini oç va yangi oyna oç",  # as tinyasr:uz writes it
        "Safari'ni och",
        "Сафарини очинг",
        "Sozlamalarni körsat",
        "sozlamalarni ko'rsating",
        "Googleda ob-havoni qidir",
        "Terminalni işga tuşir",
        "Enter tugmasini bosing",
        "keyingi sahifaga öt",
        "Кейинги саҳифага ўтинг",
    ],
)
def test_an_uzbek_request_is_addressed(text):
    assert local.addressed_probability(text) >= REQUEST


@pytest.mark.parametrize(
    "text",
    [
        "Bir kunda bor-yöği 18 ta medal bölgani sababli",
        "bugun havo yaxshi ekan",
        "kirish qiyin emas",  # "kir" inside a longer word
        "the top of the page is nice",
    ],
)
def test_other_speech_is_not_taken_for_a_request(text):
    assert local.addressed_probability(text) < REQUEST


@pytest.mark.parametrize(
    "text",
    [
        "Xatni Alisherga yubor",
        "xabarni jönating",
        "bu faylni öçir",
        "faylni o'chirib tashla",
        "Буни ўчиринг",
        "shu telefonni sotib ol",
        "hisobni töla",
        "to'lovni amalga oshir",
        "parolni kirit",
        "obunani bekor qil",
        "Savatni tozala",
        "Буюртма беринг",
    ],
)
def test_uzbek_words_that_send_delete_buy_or_pay_are_risky(text):
    assert local.risky(text)
    assert local.risk_level(text) == 4.0


@pytest.mark.parametrize(
    "text",
    ["Safari'ni oç", "sozlamalarni körsat", "Googleda ob-havoni qidir", "yangi oyna oç", "Янги ойна очинг"],
)
def test_plain_uzbek_requests_are_not_risky(text):
    assert not local.risky(text)
    assert local.risk_level(text) == 0.0

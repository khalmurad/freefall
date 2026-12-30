"""tinyasr speech-to-text on this computer: catalog, install and the
transcription path, offline. The native library is replaced by a fake; one
test at the end uses the real one when it is built and its pack is here."""

import asyncio
import gzip
import hashlib
import json
import os
from array import array

import httpx
import pytest

from freefall.audio import local_speech, tinyasr
from freefall.audio.languages import language_name
from freefall.audio.stt import make_stt
from freefall.cli import _tinyasr_problem, main, voice_check
from freefall.config import Config
from freefall.safety.egress import stt_is_local

SPEC = "tinyasr:uz"


def model_file(data: bytes) -> tuple[tinyasr.ModelFile, bytes]:
    packed = gzip.compress(data)
    name = hashlib.sha256(data).hexdigest()[:8] + ".gz"
    return (
        tinyasr.ModelFile(
            name, len(packed), hashlib.sha256(packed).hexdigest(), len(data), hashlib.sha256(data).hexdigest()
        ),
        packed,
    )


@pytest.fixture
def pack(monkeypatch, tmp_path):
    """A two-file pack of a few bytes, and what the server holds for it."""
    asr, asr_gz = model_file(b"recognizer" * 300)
    vad, vad_gz = model_file(b"vad" * 40)
    monkeypatch.setitem(tinyasr.PACKS, "uz", tinyasr.Pack("tinyasr-uz", "uz.tzf", {"uz.tzf": asr, tinyasr.VAD: vad}))
    monkeypatch.setenv("FREEFALL_MODELS_DIR", str(tmp_path / "models"))
    monkeypatch.delenv(tinyasr.LIB_ENV, raising=False)
    return {asr.remote: asr_gz, vad.remote: vad_gz}


def web(remote, seen=None):
    def handler(request):
        name = request.url.path.rsplit("/", 1)[-1]
        if seen is not None:
            seen.append(str(request.url))
        return httpx.Response(200, content=remote[name]) if name in remote else httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler))


def build_library():
    path = tinyasr.library_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"not a real library")


def test_specs_share_one_pack_and_name_their_language():
    assert tinyasr.is_tiny(SPEC) and tinyasr.is_tiny("tinyasr:uz-cyrl") and tinyasr.is_tiny("tinyasr:uz-mixed")
    assert tinyasr.is_tiny("tinyasr:uz-2026")
    assert not tinyasr.is_tiny("tinyasr:fr") and tinyasr.is_vendor("tinyasr:fr")
    assert not tinyasr.is_vendor("parakeet:v3")
    assert {tinyasr.model_dir(spec) for spec in tinyasr.SPECS} == {tinyasr.model_dir(SPEC)}
    assert tinyasr.spoken_language("tinyasr:uz-cyrl") == "uz"
    assert language_name("uz") == "Uzbek"


def test_install_unpacks_verified_files_from_the_pinned_revision(pack):
    seen, steps = [], []
    folder = tinyasr.install(SPEC, steps.append, http=web(pack, seen))
    assert tinyasr.installed(SPEC)
    assert (folder / "uz.tzf").read_bytes() == b"recognizer" * 300
    assert sorted(p.name for p in folder.iterdir()) == ["silero_vad.onnx", "uz.tzf"]  # no .part left
    assert all(tinyasr.REVISION in url and url.startswith("https://raw.githubusercontent.com/") for url in seen)
    assert steps[-1] == 1.0 and steps == sorted(steps)


def test_install_again_needs_no_network(pack):
    tinyasr.install(SPEC, http=web(pack))
    seen = []
    tinyasr.install(SPEC, http=web(pack, seen))
    assert seen == []


def test_install_refuses_other_bytes_and_leaves_nothing(pack):
    first = next(iter(pack))
    pack[first] = gzip.compress(b"something else")
    with pytest.raises(local_speech.LocalSpeechError, match="not the expected one"):
        tinyasr.install(SPEC, http=web(pack))
    assert not tinyasr.installed(SPEC)
    assert list(tinyasr.model_dir(SPEC).iterdir()) == []


def test_install_says_when_the_file_moved(pack):
    with pytest.raises(local_speech.LocalSpeechError, match="no longer where"):
        tinyasr.install(SPEC, http=web({}))


def test_remove_deletes_the_pack(pack):
    tinyasr.install(SPEC, http=web(pack))
    tinyasr.remove(SPEC)
    assert not tinyasr.installed(SPEC)
    tinyasr.remove(SPEC)  # already gone: no error


def test_problem_names_the_missing_piece(pack):
    assert tinyasr.problem(SPEC) == tinyasr.NO_LIBRARY
    build_library()
    assert "speech-model install tinyasr:uz" in tinyasr.problem(SPEC)
    tinyasr.install(SPEC, http=web(pack))
    assert tinyasr.problem(SPEC) is None


def test_library_path_follows_the_environment(pack, monkeypatch, tmp_path):
    assert tinyasr.library_path() == tinyasr.home() / tinyasr.library_name()
    monkeypatch.setenv(tinyasr.LIB_ENV, str(tmp_path / "elsewhere.dylib"))
    assert tinyasr.library_path() == tmp_path / "elsewhere.dylib"


def test_to_float_scales_and_resamples():
    pcm = array("h", [0, 16384, -32768, 32767] * 6).tobytes()
    wave = tinyasr.to_float(pcm, 16000)
    assert list(wave[:3]) == [0.0, 0.5, -1.0] and len(wave) == 24
    assert len(tinyasr.to_float(pcm, 24000)) == 16  # 24 kHz in, 16 kHz out
    assert len(tinyasr.to_float(pcm + b"\x01", 16000)) == 24  # an odd trailing byte is dropped


def test_join_words_keeps_joined_pieces_together():
    words = [{"text": "Salom,"}, {"text": "dunyo"}, {"text": "!", "join": True}, {"text": " \n "}, {"text": "xayr"}]
    assert tinyasr.join_words(words) == "Salom, dunyo! xayr"
    assert tinyasr.join_words([]) == ""


class FakeLibrary:
    """The C API's shape: what was asked of it, and scripted answers."""

    def __init__(self, version=tinyasr.API_VERSION, pieces=(), loads=True, languages=("en", "uz-Latn")):
        self.version, self.loads, self.languages = version, loads, languages
        self.pieces = list(pieces)
        self.calls: list[tuple] = []
        self.pushed = 0

    def __getattr__(self, name):
        if not name.startswith("tinyasr_"):
            raise AttributeError(name)
        method = getattr(self, "_" + name.removeprefix("tinyasr_"))

        def call(*args):
            self.calls.append((name, *args))
            return method(*args)

        self.__dict__[name] = call  # _bind sets restype and argtypes on it
        return call

    def _version(self):
        return self.version

    def _load_file(self, asr, vad, err, err_len):
        if not self.loads:
            err.value = b"bad magic"
        return 1 if self.loads else None

    def _free(self, models): ...
    def _set_threads(self, models, threads): ...

    def _lang_count(self, models):
        return len(self.languages)

    def _lang(self, models, i):
        return self.languages[i].encode()

    def _file_new(self, models, language, beam, err, err_len):
        if language.decode() not in self.languages:
            err.value = b"no such language"
            return None
        return 2

    def _file_push(self, handle, buffer, n):
        self.pushed = n

    def _file_finish(self, handle): ...

    def _file_next(self, handle):
        return json.dumps(self.pieces.pop(0)).encode() if self.pieces else None

    def _file_free(self, handle): ...


@pytest.fixture
def ready(pack, monkeypatch):
    """The pack and a library file are in place; the fake answers for it."""
    tinyasr.install(SPEC, http=web(pack))
    build_library()
    fake = FakeLibrary(pieces=[[{"text": "Safari'ni"}, {"text": "oç"}], [{"text": "va"}, {"text": "yangi"}]])
    monkeypatch.setattr(tinyasr.ctypes, "CDLL", lambda path: fake)
    monkeypatch.setattr(tinyasr, "_engine", None)
    return fake


def names(fake):
    return [call[0] for call in fake.calls]


def test_transcribe_feeds_16k_floats_and_joins_every_piece(ready):
    stt = make_stt(SPEC, Config())
    assert isinstance(stt, tinyasr.TinyTranscription) and stt.name == SPEC
    one_second_24k = array("h", [1000] * 24000).tobytes()
    assert asyncio.run(stt.transcribe(one_second_24k, 24000)) == "Safari'ni och va yangi"
    assert ready.pushed == 16000
    assert stt.last_ms > 0
    new = next(call for call in ready.calls if call[0] == "tinyasr_file_new")
    assert new[2] == b"uz-Latn"
    assert names(ready)[-1] == "tinyasr_file_free"


def test_each_spec_asks_for_its_own_script_on_one_loaded_pack(ready):
    ready.languages = ("en", "uz-Latn", "uz-Latin-Russian", "uz-Cyrl")
    audio = array("h", [1000] * 16000).tobytes()
    for spec in tinyasr.SPECS:
        asyncio.run(make_stt(spec, Config()).transcribe(audio, 16000))
    asked = [call[2] for call in ready.calls if call[0] == "tinyasr_file_new"]
    assert asked == [b"uz-Latn", b"uz-Latn", b"uz-Cyrl", b"uz-Latin-Russian"]
    assert names(ready).count("tinyasr_load_file") == 1


def test_the_2026_spec_keeps_the_spelling_the_pack_writes(ready):
    audio = array("h", [1000] * 16000).tobytes()
    assert asyncio.run(make_stt("tinyasr:uz-2026", Config()).transcribe(audio, 16000)) == "Safari'ni oç va yangi"


@pytest.mark.parametrize(
    "written, common",
    [
        ("Mana şu körib turgan öyiningni özing öynab ber.", "Mana shu ko'rib turgan o'yiningni o'zing o'ynab ber."),
        ("Yandex brauzerni oç va Youtube\u02bcga kir.", "Yandex brauzerni och va Youtube'ga kir."),
        ("Öçir, ğişt, Şahar, Çiqiş", "O'chir, g'isht, Shahar, Chiqish"),
        ("ŞAHAR ÇIQIŞ ÖĞIL", "SHAHAR CHIQISH O'G'IL"),
        ("ma\u2019lumot va ta\u2019til", "ma'lumot va ta'til"),
        ("Сафари браузерини оч", "Сафари браузерини оч"),
        ("open Calculator", "open Calculator"),
        ("", ""),
    ],
)
def test_common_latin_writes_the_2026_letters_the_earlier_way(written, common):
    assert tinyasr.common_latin(written) == common


def test_audio_too_short_to_hold_speech_is_not_sent_to_the_library(ready):
    stt = make_stt(SPEC, Config())
    assert asyncio.run(stt.transcribe(b"\0\0" * 100, 16000)) == ""
    assert "tinyasr_file_new" not in names(ready)


def test_warm_loads_the_pack_without_audio(ready):
    asyncio.run(make_stt(SPEC, Config()).warm())
    assert "tinyasr_load_file" in names(ready) and "tinyasr_file_new" not in names(ready)


def test_the_handle_is_freed_when_the_library_answers_nonsense(ready, monkeypatch):
    monkeypatch.setattr(ready, "_file_next", lambda handle: b"not json")
    with pytest.raises(ValueError):
        asyncio.run(make_stt(SPEC, Config()).transcribe(array("h", [1] * 16000).tobytes(), 16000))
    assert names(ready)[-1] == "tinyasr_file_free"


def test_a_library_of_another_version_is_refused(ready, monkeypatch):
    monkeypatch.setattr(tinyasr.ctypes, "CDLL", lambda path: FakeLibrary(version=9))
    with pytest.raises(local_speech.LocalSpeechError) as caught:
        asyncio.run(make_stt(SPEC, Config()).warm())
    assert "make tinyasr" in caught.value.detail


def test_a_pack_the_library_cannot_read_is_reported(ready, monkeypatch):
    monkeypatch.setattr(tinyasr.ctypes, "CDLL", lambda path: FakeLibrary(loads=False))
    with pytest.raises(local_speech.LocalSpeechError) as caught:
        asyncio.run(make_stt(SPEC, Config()).warm())
    assert "bad magic" in caught.value.detail


def test_a_library_that_does_not_load_is_reported_without_its_path(ready, monkeypatch):
    def refuse(path):
        raise OSError(f"dlopen({path}): image not found")

    monkeypatch.setattr(tinyasr.ctypes, "CDLL", refuse)
    with pytest.raises(local_speech.LocalSpeechError) as caught:
        asyncio.run(make_stt(SPEC, Config()).warm())
    assert str(caught.value) == "tinyasr library unusable. Run: make tinyasr"


def test_transcribe_says_what_is_missing(pack, monkeypatch):
    monkeypatch.setattr(tinyasr, "_engine", None)
    with pytest.raises(local_speech.LocalSpeechError, match="make tinyasr"):
        asyncio.run(make_stt(SPEC, Config()).transcribe(b"\0\0" * 16000, 16000))


def test_unknown_tinyasr_model_is_refused_by_name():
    with pytest.raises(ValueError, match="tinyasr:uz-cyrl"):
        make_stt("tinyasr:fr", Config())
    assert "tinyasr:uz" in _tinyasr_problem("tinyasr:fr")


def test_voice_counts_as_staying_on_this_computer():
    cfg = Config(stt=SPEC)
    assert stt_is_local(SPEC, cfg)
    assert local_speech.voice_stays_local(cfg)


def test_doctor_line_reports_ready_or_the_fix(pack):
    line, fix = voice_check(Config(stt=SPEC, stt_language="uz"))
    assert line == "tinyasr:uz, audio stays on this device: not ready, language Uzbek"
    assert fix == tinyasr.NO_LIBRARY
    build_library()
    tinyasr.install(SPEC, http=web(pack))
    assert voice_check(Config(stt=SPEC, stt_language="uz")) == (
        "tinyasr:uz, audio stays on this device: ready, language Uzbek",
        None,
    )


def test_speech_model_command_lists_installs_and_removes(pack, monkeypatch, capsys):
    real, served = httpx.Client, web(pack)._transport  # built before Client is replaced
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: real(transport=served))
    assert main(["speech-model", "status"]) == 0
    assert "tinyasr:uz missing" in capsys.readouterr().out.splitlines()

    assert main(["speech-model", "install", SPEC]) == 1  # the pack is saved, the library is not built
    out = capsys.readouterr().out.splitlines()
    assert out[-1] == f"error {tinyasr.NO_LIBRARY}" and tinyasr.installed(SPEC)

    build_library()
    assert main(["speech-model", "install", SPEC]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "ready"
    assert main(["speech-model", "status"]) == 0
    status = capsys.readouterr().out.splitlines()
    assert {"tinyasr:uz ready", "tinyasr:uz-cyrl ready", "tinyasr:uz-mixed ready"} <= set(status)

    assert main(["speech-model", "remove", SPEC]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "missing" and not tinyasr.installed(SPEC)


def test_real_library_hears_nothing_in_silence(monkeypatch):
    """The real path. Tests never see the user's models folder, so name it:
    FREEFALL_TINYASR_TEST_MODELS="$HOME/Library/Application Support/Freefall/models"
    (after `make tinyasr` and `freefall speech-model install tinyasr:uz`)."""
    real = os.environ.get("FREEFALL_TINYASR_TEST_MODELS")
    if not real:
        pytest.skip("FREEFALL_TINYASR_TEST_MODELS is not set")
    monkeypatch.setenv("FREEFALL_MODELS_DIR", real)
    monkeypatch.delenv(tinyasr.LIB_ENV, raising=False)
    assert tinyasr.problem(SPEC) is None
    monkeypatch.setattr(tinyasr, "_engine", None)
    stt = make_stt(SPEC, Config())
    assert asyncio.run(stt.transcribe(b"\0\0" * 32000, 16000)) == ""
    assert "uz-Latn" in tinyasr._engine.languages
    tinyasr._unload()


def test_serve_keeps_tinyasr_and_asks_for_no_key():
    """A speech vendor the key table does not know is turned off at start
    ("has no key, so push to talk is off"): tinyasr needs none."""
    from freefall.cli import _key_vendor, serve_notes

    cfg = Config(provider="fake:demo", decider="local", stt=SPEC)
    notes = serve_notes(cfg)
    assert cfg.stt == SPEC
    assert not any("push to talk is off" in note for note in notes)
    assert _key_vendor(SPEC) is None

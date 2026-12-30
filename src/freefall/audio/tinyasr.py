"""Speech-to-text on this computer with tinyasr (https://github.com/dkaraush/tinyasr):
small int4 Zipformer models (about 35 MB per language pack), run on the CPU by
a dependency-free Rust library that this module loads through ctypes.

Specs: `tinyasr:uz` (Uzbek, Latin script as most text is written: o', g', sh,
ch), `tinyasr:uz-2026` (Latin in the 2026 alphabet, as the pack writes it: ö,
ğ, ş, ç), `tinyasr:uz-cyrl` (Cyrillic) and `tinyasr:uz-mixed` (Latin with
Russian words kept in Cyrillic). One pack holds them all, so they share one
download.

Two things must be on this computer, and nothing here builds or installs
code at runtime:

  the library   `make tinyasr` builds it from the pinned revision
                (scripts/build_tinyasr.py) into <models>/tinyasr/
  the model     `freefall speech-model install tinyasr:uz` downloads the pack
                pinned to the same revision; every file is checked against the
                SHA-256 below before and after it is unpacked

After that nothing leaves the machine to transcribe. A 3 s utterance takes
about 60 to 100 ms on an Apple M1, and the model loads in under 200 ms, so it
runs in the brain's own process: ctypes releases the interpreter lock for
every call into the library.
"""

from __future__ import annotations

import asyncio
import ctypes
import gzip
import hashlib
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from array import array
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from .local_speech import LocalSpeechError, _replace_file, ca_problem, models_root

if TYPE_CHECKING:
    import httpx

VENDOR = "tinyasr"
RATE = 16_000
THREADS = 4  # the fast cores of an Apple M1; more mixes in the slow ones
CHUNK = 1 << 20
# The library version (its C API and the model files it reads) this module
# was written against: tinyasr_version().
API_VERSION = 10
# The tinyasr commit the library is built from and the models are fetched from.
REVISION = "c2e03f26442ab2e4b9e14c3919a85eede2f86d84"
SOURCE = f"https://raw.githubusercontent.com/dkaraush/tinyasr/{REVISION}/models"
LIB_ENV = "FREEFALL_TINYASR_LIB"


@dataclass(frozen=True)
class ModelFile:
    remote: str  # the gzip file's name upstream
    packed: int  # its bytes
    packed_sha: str
    size: int  # unpacked bytes
    sha: str


@dataclass(frozen=True)
class Pack:
    folder: str
    asr: str  # saved name of the recognizer
    files: dict[str, ModelFile]  # saved name: where it comes from


VAD = "silero_vad.onnx"
_VAD_FILE = ModelFile(
    "silero_vad.onnx.gz",
    1936861,
    "4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13",
    2204103,
    "f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31",
)

PACKS = {
    "uz": Pack(
        "tinyasr-uz",
        "uz.tzf",
        {
            "uz.tzf": ModelFile(
                "uz.tzf.gz",
                34192850,
                "525696fb30a35ca5adb5615faec55553f451b9c2aa5401b33fa15bec2ae833b6",
                39151265,
                "1d792a998e99f902e9fb5222efcbf9c0672bcd933f7b547f796dc5e29586058a",
            ),
            VAD: _VAD_FILE,
        },
    ),
}

# spec: (pack, the pack's own language code, ISO 639-1 code for the planner)
SPECS = {
    "tinyasr:uz": ("uz", "uz-Latn", "uz"),
    "tinyasr:uz-2026": ("uz", "uz-Latn", "uz"),
    "tinyasr:uz-cyrl": ("uz", "uz-Cyrl", "uz"),
    "tinyasr:uz-mixed": ("uz", "uz-Latin-Russian", "uz"),
}
DEFAULT = "tinyasr:uz"
# The pack writes Uzbek Latin in the 2026 alphabet. Nearly all Uzbek text a
# planner model has read, and what search boxes and file names hold, is in the
# alphabet before it, so these specs hand the text on in that one: a planner
# read "öyiningni" (your game) as "uyingizni" (your house). `tinyasr:uz-2026`
# keeps the pack's own spelling.
COMMON_LATIN = frozenset({"tinyasr:uz", "tinyasr:uz-mixed"})
_DIGRAPHS = {"ş": "sh", "ç": "ch"}
_APOSTROPHE = {"ö": "o'", "ğ": "g'", "\u02bc": "'", "\u2019": "'", "\u02bb": "'", "\u2018": "'"}

NO_LIBRARY = "The tinyasr library is not built on this computer. In the Freefall folder, run: make tinyasr"


def is_tiny(spec: str) -> bool:
    return spec in SPECS


def is_vendor(spec: str) -> bool:
    """A spec that names tinyasr, known or not (`tinyasr:fr`)."""
    return spec.partition(":")[0].strip().lower() == VENDOR


def spoken_language(spec: str) -> str:
    """The ISO 639-1 code of what this spec transcribes, for the planner."""
    return SPECS[spec][2]


def home() -> Path:
    """Where `make tinyasr` puts the library."""
    return models_root() / "tinyasr"


def library_name() -> str:
    if sys.platform == "darwin":
        return "libtinyasr.dylib"
    if sys.platform == "win32":
        return "tinyasr.dll"
    return "libtinyasr.so"


def library_path() -> Path:
    named = os.environ.get(LIB_ENV)
    return Path(named).expanduser() if named else home() / library_name()


def model_dir(spec: str) -> Path:
    return models_root() / PACKS[SPECS[spec][0]].folder


def installed(spec: str) -> bool:
    """Sizes only: the hashes were checked when the files were written."""
    folder = model_dir(spec)
    for name, file in PACKS[SPECS[spec][0]].files.items():
        try:
            if (folder / name).stat().st_size != file.size:
                return False
        except OSError:
            return False
    return True


def problem(spec: str) -> str | None:
    """Why this model cannot run now and what to do about it, or None."""
    if not library_path().is_file():
        return NO_LIBRARY
    if not installed(spec):
        return f"The speech model {spec} is not downloaded. Run: freefall speech-model install {spec}"
    return None


def _sha(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _verified(path: Path, file: ModelFile) -> bool:
    try:
        return path.is_file() and path.stat().st_size == file.size and _sha(path) == file.sha
    except OSError as exc:
        raise LocalSpeechError(f"Cannot read the speech model: {exc.strerror or exc}") from exc


def install(
    spec: str,
    progress: Callable[[float], None] = lambda _: None,
    *,
    http: httpx.Client | None = None,
) -> Path:
    """Download and unpack the pack. A file appears under its name only after
    both its packed and unpacked hashes matched, so a stopped download never
    looks installed."""
    import httpx  # only a download needs it

    pack = PACKS[SPECS[spec][0]]
    folder = model_dir(spec)
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise LocalSpeechError(f"Cannot create the speech model folder: {exc.strerror or exc}") from exc
    total = sum(f.packed for f in pack.files.values())
    done = 0
    client = http
    try:
        for name, file in pack.files.items():
            target = folder / name
            if _verified(target, file):
                done += file.packed
                progress(done / total)
                continue
            if client is None:
                if why := ca_problem():
                    raise LocalSpeechError(why)
                client = httpx.Client(follow_redirects=True, timeout=httpx.Timeout(30.0))
            fd, packed_path = tempfile.mkstemp(prefix=f"{name}.", suffix=".gz.part", dir=folder)
            packed = Path(packed_path)
            unpacked = packed.with_suffix(".raw")
            try:
                digest, got = hashlib.sha256(), 0
                with os.fdopen(fd, "wb") as out, client.stream("GET", f"{SOURCE}/{file.remote}") as resp:
                    if resp.status_code == 404:
                        raise LocalSpeechError(
                            f"The file {file.remote} of {spec} is no longer where this version of Freefall "
                            "downloads it from. Update Freefall."
                        )
                    resp.raise_for_status()
                    for chunk in resp.iter_bytes(CHUNK):
                        got += len(chunk)
                        if got > file.packed:
                            break
                        out.write(chunk)
                        digest.update(chunk)
                        progress(min(1.0, (done + got) / total))
                if got != file.packed or digest.hexdigest() != file.packed_sha:
                    raise LocalSpeechError(f"The downloaded file {file.remote} is not the expected one. Try again.")
                # The packed hash matched, so this is the pinned file; the
                # size cap still keeps a bad table above from filling the disk.
                with gzip.open(packed, "rb") as src, unpacked.open("wb") as out:
                    left = file.size + 1
                    while left > 0 and (chunk := src.read(min(CHUNK, left))):
                        out.write(chunk)
                        left -= len(chunk)
                if not _verified(unpacked, file):
                    raise LocalSpeechError(f"The unpacked file {name} is not the expected one. Try again.")
                _replace_file(unpacked, target)
            finally:
                packed.unlink(missing_ok=True)
                unpacked.unlink(missing_ok=True)
            done += file.packed
    except httpx.HTTPError as exc:
        raise LocalSpeechError(f"Download failed ({type(exc).__name__}). Check your connection and try again.") from exc
    except (OSError, EOFError, gzip.BadGzipFile) as exc:
        raise LocalSpeechError(f"Cannot save the speech model: {getattr(exc, 'strerror', None) or exc}") from exc
    finally:
        if http is None and client is not None:
            client.close()
    return folder


def remove(spec: str) -> None:
    folder = model_dir(spec)
    try:
        shutil.rmtree(folder)
    except OSError as exc:
        if isinstance(exc, FileNotFoundError) and not folder.exists():
            return
        raise LocalSpeechError(f"Cannot remove the speech model: {exc.strerror or exc}") from exc


def to_float(pcm: bytes, rate: int) -> array:
    """Mono PCM16 at any rate -> the 16 kHz floats in [-1, 1] tinyasr takes."""
    from .sources import resample

    ints = array("h")
    ints.frombytes(resample(pcm[: len(pcm) // 2 * 2], rate, RATE))
    if sys.byteorder == "big":
        ints.byteswap()
    return array("f", (s / 32768 for s in ints))


def join_words(words: list[dict]) -> str:
    """tinyasr's words as one line. A word with "join" continues the one
    before it without a space (scripts written without spaces)."""
    text = ""
    for word in words:
        piece = str(word.get("text", ""))
        text += piece if word.get("join") or not text else " " + piece
    return " ".join(text.split())


def common_latin(text: str) -> str:
    """Uzbek Latin of the 2026 alphabet in the one before it: ö, ğ, ş, ç become
    o', g', sh, ch, and every kind of apostrophe the plain one. A capital
    keeps its case (Ş -> Sh, or SH inside a word in capitals). Other letters,
    Cyrillic included, pass through."""
    out: list[str] = []
    for i, ch in enumerate(text):
        low = ch.lower()
        if low in _APOSTROPHE:
            piece = _APOSTROPHE[low]
            out.append(piece.upper() if ch != low else piece)
        elif low in _DIGRAPHS:
            piece = _DIGRAPHS[low]
            if ch == low:
                out.append(piece)
            else:
                after = text[i + 1 : i + 2]
                before = text[i - 1 : i] if i else ""
                shout = after.isupper() or (not after.isalpha() and before.isupper())
                out.append(piece.upper() if shout else piece.capitalize())
        else:
            out.append(ch)
    return "".join(out)


def _bind(lib: ctypes.CDLL) -> None:
    c = ctypes
    lib.tinyasr_version.restype = c.c_uint32
    lib.tinyasr_version.argtypes = []
    lib.tinyasr_load_file.restype = c.c_void_p
    lib.tinyasr_load_file.argtypes = [c.c_char_p, c.c_char_p, c.c_char_p, c.c_size_t]
    lib.tinyasr_free.restype = None
    lib.tinyasr_free.argtypes = [c.c_void_p]
    lib.tinyasr_set_threads.restype = None
    lib.tinyasr_set_threads.argtypes = [c.c_void_p, c.c_uint32]
    lib.tinyasr_lang_count.restype = c.c_uint32
    lib.tinyasr_lang_count.argtypes = [c.c_void_p]
    lib.tinyasr_lang.restype = c.c_char_p
    lib.tinyasr_lang.argtypes = [c.c_void_p, c.c_uint32]
    lib.tinyasr_file_new.restype = c.c_void_p
    lib.tinyasr_file_new.argtypes = [c.c_void_p, c.c_char_p, c.c_uint32, c.c_char_p, c.c_size_t]
    lib.tinyasr_file_push.restype = None
    lib.tinyasr_file_push.argtypes = [c.c_void_p, c.POINTER(c.c_float), c.c_size_t]
    lib.tinyasr_file_finish.restype = None
    lib.tinyasr_file_finish.argtypes = [c.c_void_p]
    lib.tinyasr_file_next.restype = c.c_char_p
    lib.tinyasr_file_next.argtypes = [c.c_void_p]
    lib.tinyasr_file_free.restype = None
    lib.tinyasr_file_free.argtypes = [c.c_void_p]


class Engine:
    """One loaded pack. Not thread-safe: `_lock` serializes its use."""

    def __init__(self, pack: str):
        self.pack = pack
        folder = models_root() / PACKS[pack].folder
        try:
            self.lib = ctypes.CDLL(str(library_path()))
            _bind(self.lib)
        except (OSError, AttributeError) as exc:
            # The loader's text can hold local paths; the detail is for brain.log.
            raise LocalSpeechError(
                "tinyasr library unusable. Run: make tinyasr",
                f"The tinyasr library could not be loaded ({type(exc).__name__}: {exc}). Rebuild it: make tinyasr",
            ) from exc
        if (found := self.lib.tinyasr_version()) != API_VERSION:
            raise LocalSpeechError(
                "tinyasr library is another version.",
                f"The tinyasr library is version {found}, this Freefall needs {API_VERSION}. Rebuild it: make tinyasr",
            )
        err = ctypes.create_string_buffer(512)
        self.models = self.lib.tinyasr_load_file(
            os.fsencode(folder / PACKS[pack].asr), os.fsencode(folder / VAD), err, len(err)
        )
        if not self.models:
            raise LocalSpeechError(
                "Speech model unreadable. Reinstall it.",
                f"tinyasr could not load the {pack} pack: {err.value.decode('utf-8', 'replace')}",
            )
        self.lib.tinyasr_set_threads(self.models, min(THREADS, os.cpu_count() or 1))
        count = self.lib.tinyasr_lang_count(self.models)
        self.languages = [self.lib.tinyasr_lang(self.models, i).decode() for i in range(count)]

    def close(self) -> None:
        models, self.models = self.models, None
        if models:
            self.lib.tinyasr_free(models)

    def transcribe(self, pcm: bytes, rate: int, language: str) -> str:
        wave = to_float(pcm, rate)
        if len(wave) < RATE // 10:
            return ""
        err = ctypes.create_string_buffer(512)
        # beam 0: the library's default full-context beam width (4).
        handle = self.lib.tinyasr_file_new(self.models, language.encode(), 0, err, len(err))
        if not handle:
            raise LocalSpeechError(
                "Speech model lacks this language.",
                f"tinyasr refused the language {language}: {err.value.decode('utf-8', 'replace')}",
            )
        try:
            buffer = (ctypes.c_float * len(wave)).from_buffer(wave)
            self.lib.tinyasr_file_push(handle, buffer, len(wave))
            self.lib.tinyasr_file_finish(handle)
            words: list[dict] = []
            # Each answer is a JSON array owned by the library until the next call.
            while (piece := self.lib.tinyasr_file_next(handle)) is not None:
                words += json.loads(piece)
        finally:
            self.lib.tinyasr_file_free(handle)
        return join_words(words)


_engine: Engine | None = None
_lock = threading.Lock()  # one load, and one utterance at a time


def _unload() -> None:
    global _engine
    old, _engine = _engine, None
    if old is not None:
        old.close()


def _run(spec: str, pcm: bytes | None, rate: int = RATE) -> str:
    global _engine
    pack, language, _ = SPECS[spec]
    with _lock:
        if _engine is None or _engine.pack != pack:
            if why := problem(spec):
                raise LocalSpeechError(why)
            _unload()
            _engine = Engine(pack)
        if pcm is None:
            return ""
        text = _engine.transcribe(pcm, rate, language)
    return common_latin(text) if spec in COMMON_LATIN else text


def preload(spec: str) -> None:
    """Load the pack in the background, so the first request does not wait."""
    if problem(spec) is None:
        threading.Thread(target=_run, args=(spec, None), name="tinyasr-model", daemon=True).start()


class TinyTranscription:
    def __init__(self, spec: str):
        if not is_tiny(spec):
            raise ValueError(f"unknown tinyasr model {spec!r}: use one of {', '.join(SPECS)}")
        self.name = spec
        self.last_ms = 0.0

    async def warm(self) -> None:
        await asyncio.to_thread(_run, self.name, None)

    async def transcribe(self, pcm: bytes, rate: int) -> str:
        t0 = time.perf_counter()
        text = await asyncio.to_thread(_run, self.name, pcm, rate)
        self.last_ms = (time.perf_counter() - t0) * 1000
        return text

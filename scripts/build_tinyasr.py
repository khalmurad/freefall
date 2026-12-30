#!/usr/bin/env python3
"""Build the tinyasr speech library for `--stt tinyasr:uz` (make tinyasr).

Fetches only the Rust source of https://github.com/dkaraush/tinyasr at the
revision pinned in freefall/audio/tinyasr.py (no model files: the repository
holds about 2 GB of them), builds it as a shared library with its C API, and
copies it to where the brain loads it from (<models>/tinyasr/). The crate has
no dependencies, so the build needs only git and cargo, and takes well under
a minute. Works the same on macOS, Windows and Linux.

    python scripts/build_tinyasr.py [--out DIR] [--work DIR]
"""

from __future__ import annotations

import argparse
import ctypes
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from freefall.audio import tinyasr  # noqa: E402

REPO = "https://github.com/dkaraush/tinyasr.git"
# The crate, its header and its licence. Everything else stays on the server.
SPARSE = ["/Cargo.toml", "/LICENSE", "/src/", "/include/"]


def run(*cmd: str, cwd: Path) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=cwd, check=True)


def fetch(work: Path) -> None:
    """The pinned revision's source in `work`, fetched once."""
    if not (work / ".git").is_dir():
        work.mkdir(parents=True, exist_ok=True)
        run("git", "init", "--quiet", cwd=work)
        run("git", "remote", "add", "origin", REPO, cwd=work)
        run("git", "sparse-checkout", "set", "--no-cone", *SPARSE, cwd=work)
    head = subprocess.run(["git", "rev-parse", "--verify", "--quiet", "HEAD"], cwd=work, capture_output=True, text=True)
    if head.stdout.strip() != tinyasr.REVISION:
        run("git", "fetch", "--quiet", "--depth", "1", "--filter=blob:none", "origin", tinyasr.REVISION, cwd=work)
        run("git", "checkout", "--quiet", "--detach", "FETCH_HEAD", cwd=work)
    got = subprocess.run(["git", "rev-parse", "HEAD"], cwd=work, capture_output=True, text=True, check=True)
    if got.stdout.strip() != tinyasr.REVISION:
        raise SystemExit(f"error: checked out {got.stdout.strip()}, expected {tinyasr.REVISION}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=None, help="folder for the library (default: <models>/tinyasr)")
    parser.add_argument("--work", type=Path, default=ROOT / ".scratch" / "tinyasr-src", help="source checkout")
    args = parser.parse_args()
    out = args.out or tinyasr.home()

    for tool in ("git", "cargo"):
        if shutil.which(tool) is None:
            hint = "https://rustup.rs" if tool == "cargo" else "https://git-scm.com"
            print(f"error: {tool} is not installed ({hint})", file=sys.stderr)
            return 1

    fetch(args.work)
    run("cargo", "rustc", "--release", "--lib", "--features", "c-api", "--crate-type", "cdylib", cwd=args.work)

    name = tinyasr.library_name()
    built = args.work / "target" / "release" / name
    if not built.is_file():
        print(f"error: the build did not produce {built}", file=sys.stderr)
        return 1
    out.mkdir(parents=True, exist_ok=True)
    # Copy next to the target, then rename: a brain that has the old library
    # loaded keeps it, and never sees half a file.
    part = out / (name + ".part")
    shutil.copyfile(built, part)
    os.replace(part, out / name)
    shutil.copyfile(args.work / "LICENSE", out / "LICENSE-tinyasr.txt")

    lib = ctypes.CDLL(str(out / name))
    lib.tinyasr_version.restype = ctypes.c_uint32
    version = lib.tinyasr_version()
    if version != tinyasr.API_VERSION:
        print(f"error: built library version {version}, this Freefall needs {tinyasr.API_VERSION}", file=sys.stderr)
        return 1
    print(f"tinyasr {tinyasr.REVISION[:12]} (library version {version}) -> {out / name}")
    print(f"next: freefall speech-model install {tinyasr.DEFAULT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

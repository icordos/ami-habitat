"""Stage pinned Windows packaging tools locally on macOS, with a private Wine prefix."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path, PureWindowsPath
import shutil
import subprocess
import tarfile
import tempfile
import zipfile

PYTHON_VERSION = "3.13.9"
WINE_VERSION = "11.0_1"
WINE_ARCHIVE = f"wine-stable-{WINE_VERSION}-macos-x64.tar.xz"
WINE_URL = f"https://github.com/Gcenx/macOS_Wine_builds/releases/download/{WINE_VERSION}/{WINE_ARCHIVE}"
WINE_HASH = "b50dc50ec7f41d58b115a6b685d4d1315ba3c797bd3aa0f49213f2703cb82388"
PYTHON_URL = ("https://github.com/astral-sh/python-build-standalone/releases/download/20251120/"
              f"cpython-{PYTHON_VERSION}%2B20251120-x86_64-pc-windows-msvc-install_only_stripped.tar.gz")
PYTHON_HASH = "f4c22b31ddbf8d7824cbcba2d8707621c2c8fab1fb6d2c1810c2bb0304d8e9a8"


@dataclass
class Tools:
    engine: Path
    wine: Path
    python: Path
    env: dict[str, str]


def windows_path(path):
    """Wine maps the host root to Z: by default."""
    return str(PureWindowsPath("Z:/", *Path(path).resolve().parts[1:]))


def unpack(cache, filename, url, expected, executable):
    archive = cache.parent / "downloads" / filename
    archive.parent.mkdir(parents=True, exist_ok=True)
    if not archive.exists():
        partial = archive.with_suffix(".part")
        subprocess.run(["curl", "-fLsS", "--retry", "2", "-o", str(partial), url], check=True)
    else:
        partial = archive
    with partial.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"Checksum mismatch: {partial}")
    if partial != archive:
        partial.replace(archive)
    if not executable.is_file():
        with tarfile.open(archive) as bundle:
            bundle.extractall(cache, filter="data")
    if not executable.is_file():
        raise ValueError(f"Missing tool after extraction: {executable}")


def install_packages(root, cache):
    # Keep Windows wheels separate from the host venv and refresh when the lock changes.
    packages = cache / ("packages-" + hashlib.sha256((root / "uv.lock").read_bytes()).hexdigest()[:16])
    if not packages.exists():
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            requirements = Path(tmp) / "requirements.txt"
            subprocess.run(["uv", "export", "--locked", "--group", "build", "--no-dev", "--no-emit-project",
                            "--quiet", "--output-file", str(requirements)], cwd=root, check=True)
            target = Path(tmp) / "packages"
            subprocess.run(["uv", "pip", "install", "--target", str(target), "--python-version", PYTHON_VERSION,
                            "--python-platform", "x86_64-pc-windows-msvc", "--only-binary", ":all:",
                            "--require-hashes", "--no-deps", "-r", str(requirements)], cwd=root, check=True)
            target.rename(packages)
    return packages


def prepare(root, templates):
    cache = root / ".build-cache/windows-cross"
    cache.mkdir(parents=True, exist_ok=True)
    wine = cache / "Wine Stable.app/Contents/Resources/wine/bin/wine"
    python = cache / "python/python.exe"
    unpack(cache, WINE_ARCHIVE, WINE_URL, WINE_HASH, wine)
    unpack(cache, f"python-windows-{PYTHON_VERSION}.tar.gz", PYTHON_URL, PYTHON_HASH, python)
    packages = install_packages(root, cache)
    engine = cache / "Godot.exe"
    with zipfile.ZipFile(templates) as bundle:
        with bundle.open("templates/windows_release_x86_64.exe") as source, engine.open("wb") as out:
            shutil.copyfileobj(source, out)
    env = dict(os.environ, WINEPREFIX=str(cache / "prefix"), WINEDEBUG="-all",
               WINEDLLOVERRIDES="mscoree,mshtml=", MVK_CONFIG_LOG_LEVEL="0",
               PYTHONPATH=windows_path(packages), PYTHONUTF8="1", PYTHONNOUSERSITE="1")
    return Tools(engine, wine, python, env)


def verify_core(runtime, *, fallback):
    # A bad Wine drive mapping would silently run the fallback twice.
    log = (runtime / "ami-habitat.log").read_text(encoding="utf-8")
    core = next((line.split("active core=", 1)[1] for line in log.splitlines() if "active core=" in line), "")
    if not core or core.endswith("simuhome.zip") != fallback:
        raise ValueError(f"Unexpected simulator core {core!r} in {runtime}")

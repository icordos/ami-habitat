#!/usr/bin/env python3
"""Native desktop releases and Windows x64 builds from macOS via Wine."""
from __future__ import annotations

import argparse
import ast
import contextlib
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ENGINE_VERSION = "4.3"
RELEASE_URL = "https://github.com/godotengine/godot-builds/releases/download/4.3-stable/"
TEMPLATES = "Godot_v4.3-stable_export_templates.tpz"
SHA512 = {
    TEMPLATES: "476366caf0fd45a8f24136cf9cf1dc0bc2b96f7c82d53e5f82200b55aefd07b286d283fd6f1ce29e0de70648c5a51d3b12f96c6d4fafd4e8c4878ecda6406d6a",
    "Godot_v4.3-stable_macos.universal.zip": "8a556637aa6b83a60473decdb43a448b214f31fd13318b6f7ba2ebc4cca4e40d1f7a933330ce40afa8d72273ef6a6f3a0e3b0f0abf8e1be3fe4f03119cae62c2",
    "Godot_v4.3-stable_linux.x86_64.zip": "fd52bb4ba8acc30ca5accd1c566d470ad7282f891ccc0995dfafabcf92bcf76280ce182bf9d80ebd885f3ed2165d01e1fc3f2928436b15498dfbd98656c2a45a",
    "Godot_v4.3-stable_linux.arm64.zip": "bf559c7d24f2a7c8980d021c9e8c54baa66c5f3a1a0c1fb6fe73586eca63417fd365adf2e6c8be0b5944ab80da800fe4aa3a9024f58363f5dc3962e6127c0dc6",
    "Godot_v4.3-stable_win64.exe.zip": "ad09b7e19949327700dfbe64e35880a2a08091c0751277f5cc21b915e5df9b4fe93fb43c50d6bdfb9d16b46168592491aa698e0d2dbe9f92132e163dd77b97e1",
}
VERSION_RE = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\Z")


class BuildError(RuntimeError):
    pass


def native_target(system=None, machine=None):
    system, machine = system or sys.platform, (machine or platform.machine()).lower()
    arch = {"aarch64": "arm64", "arm64": "arm64", "amd64": "x86_64", "x86_64": "x86_64"}.get(machine)
    os_name = {"darwin": "macOS", "linux": "Linux", "win32": "Windows"}.get(system)
    if arch is None or os_name is None or (system == "win32" and arch != "x86_64"):
        raise BuildError(f"Unsupported native build host: {system}/{machine}")
    return os_name, arch


def parse_version(value):
    if not VERSION_RE.fullmatch(value.strip()):
        raise BuildError("Version must be MAJOR.MINOR.PATCH")
    return tuple(map(int, value.strip().split(".")))


def next_version(root):
    values = [parse_version((root / "VERSION").read_text())]
    values += [parse_version(p.name[1:]) for p in (root / "build").glob("v*") if p.is_dir() and VERSION_RE.fullmatch(p.name[1:])]
    major, minor, patch = max(values)
    return f"{major}.{minor}.{patch + 1}"


def checksum(path, algorithm="sha256"):
    result = hashlib.new(algorithm)
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def atomic_text(path, content):
    path = Path(path)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(content)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


@contextlib.contextmanager
def build_lock(root):
    (root / "build").mkdir(exist_ok=True)
    with (root / "build/.build.lock").open("a+b") as handle:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            if handle.read(1) == b"":
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            lock = lambda: msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            unlock = lambda: (handle.seek(0), msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1))
        else:
            import fcntl
            lock = lambda: fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            unlock = lambda: fcntl.flock(handle, fcntl.LOCK_UN)
        try:
            lock()
        except OSError as exc:
            raise BuildError("Another build/setup is running in this checkout") from exc
        try:
            yield
        finally:
            unlock()


def safe_extract(archive, destination):
    destination = Path(destination).resolve()
    with zipfile.ZipFile(archive) as bundle:
        for member in bundle.infolist():
            target = (destination / member.filename).resolve()
            if not target.is_relative_to(destination) or "\\" in member.filename or stat.S_ISLNK(member.external_attr >> 16):
                raise BuildError(f"Unsafe archive entry: {member.filename}")
            bundle.extract(member, destination)
            mode = member.external_attr >> 16 & 0o777
            if mode:
                target.chmod(mode)


def download(root, name, downloads_dir=None):
    folder = root / ".build-cache/downloads"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    existing = Path(downloads_dir) / name if downloads_dir else target
    if existing.is_file():
        if checksum(existing, "sha512") != SHA512[name]:
            raise BuildError(f"Checksum mismatch: {existing}")
        return existing
    partial = folder / (name + ".part")
    print(f"Downloading {name} ...", flush=True)
    with urllib.request.urlopen(RELEASE_URL + name, timeout=60) as response, partial.open("wb") as output:
        shutil.copyfileobj(response, output)
    if checksum(partial, "sha512") != SHA512[name]:
        raise BuildError(f"Checksum mismatch: {partial}")
    partial.replace(target)
    return target


def tool_paths(root):
    system, arch = native_target()
    folder = root / ".build-cache" / f"{system}-{arch}"
    if system == "macOS":
        editor = folder / "editor/Godot.app/Contents/MacOS/Godot"
    elif system == "Windows":
        editor = folder / "editor/Godot_v4.3-stable_win64.exe"
    else:
        editor = folder / f"editor/Godot_v4.3-stable_linux.{arch}"
    return folder, editor, folder / ("Godot.exe" if system == "Windows" else "Godot")


def setup(root, downloads_dir=None):
    system, arch = native_target()
    folder, editor, engine = tool_paths(root)
    filename = {"macOS": "Godot_v4.3-stable_macos.universal.zip", "Windows": "Godot_v4.3-stable_win64.exe.zip",
                "Linux": f"Godot_v4.3-stable_linux.{arch}.zip"}[system]
    editor_zip = download(root, filename, downloads_dir)
    templates = download(root, TEMPLATES, downloads_dir)
    safe_extract(editor_zip, folder / "editor")
    with zipfile.ZipFile(templates) as bundle:
        if system == "macOS":
            template = folder / "macos.zip"
            with bundle.open("templates/macos.zip") as source, template.open("wb") as output:
                shutil.copyfileobj(source, output)
            with zipfile.ZipFile(template) as app:
                with app.open("macos_template.app/Contents/MacOS/godot_macos_release.universal") as source, engine.open("wb") as output:
                    shutil.copyfileobj(source, output)
        else:
            name = f"templates/linux_release.{arch}" if system == "Linux" else "templates/windows_release_x86_64.exe"
            with bundle.open(name) as source, engine.open("wb") as output:
                shutil.copyfileobj(source, output)
    editor.chmod(0o755)
    engine.chmod(0o755)
    (folder / "tools.json").write_text(json.dumps({"editor": checksum(editor), "engine": checksum(engine)}))
    print(f"Ready: {system} {arch}; Godot {ENGINE_VERSION}\n{editor}", flush=True)


def run_checked(command, log, cwd, timeout=600, env=None):
    print("Running " + Path(command[0]).name + " " + " ".join(command[1:3]), flush=True)
    with log.open("w", encoding="utf-8") as output:
        try:
            result = subprocess.run(command, cwd=cwd, stdout=output, stderr=subprocess.STDOUT, timeout=timeout, env=env)
        except subprocess.TimeoutExpired as exc:
            raise BuildError(f"Command timed out; see {log}") from exc
    text = log.read_text(encoding="utf-8", errors="replace")
    if result.returncode or fatal_output(text):
        raise BuildError(f"Command failed; see {log}\n{text[-4000:]}")
    return text


def fatal_output(text):
    lines = re.sub(r"\x1b\[[0-9;]*m", "", text).splitlines()
    for index, line in enumerate(lines):
        if "ERROR:" in line:
            # Godot 4.3's dummy renderer reports this during headless teardown.
            if 'Parameter "m" is null.' in line and "servers/rendering/dummy/" in "\n".join(lines[index:index + 3]):
                continue
            return True
    return False


def external_imports(simuhome):
    """Freeze dependencies of the selected simulator, never its `src` modules.

    Its actual source is still loaded from the JSON-configured checkout at run time.
    """
    directory = simuhome / "src/simulator"
    sources = [simuhome / "src/__init__.py", *directory.glob("domain/**/*.py"), *directory.glob("application/*.py")]
    modules = set()
    for path in sources:
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                modules.update(a.name for a in node.names if a.name.split(".")[0] != "src")
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module and node.module.split(".")[0] != "src":
                modules.add(node.module)
    # collections.abc is registered by collections as an alias, so modulegraph
    # cannot resolve it as an explicit hidden import. Freeze its real module.
    if "collections.abc" in modules:
        modules.remove("collections.abc")
        modules.update({"collections", "_collections_abc"})
    return sorted(modules)


def source_fingerprint(root):
    digest = hashlib.sha256()
    paths = [root / "pyproject.toml", root / "uv.lock", root / "ami-habitat.example.json", root / "THIRD_PARTY.md", root / "docs/DESKTOP.md"]
    for directory in ("godot", "backend", "tools"):
        paths.extend(p for p in (root / directory).rglob("*") if p.is_file()
                     and not any(part in {".godot", "__pycache__"} for part in p.parts)
                     and p.suffix not in {".pyc", ".import", ".zip", ".log"} and p.name != ".DS_Store")
    for path in sorted(paths):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def stage_sources(root, stage, version, target=None):
    project = stage / "godot"
    shutil.copytree(root / "godot", project, ignore=shutil.ignore_patterns(".godot", "*.import", "*_test.gd", "*.log"))
    shutil.copytree(root / "backend", stage / "backend", ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "simuhome.zip", ".DS_Store"))
    shutil.copy2(root / "tools/desktop_entry.py", stage / "desktop_entry.py")
    (stage / "VERSION").write_text(version + "\n")
    path = project / "project.godot"
    path.write_text(re.sub(r'^config/version=.*$', f'config/version="{version}"', path.read_text(), flags=re.MULTILINE))
    system, arch = target or native_target()
    preset_platform = {"macOS": "macOS", "Windows": "Windows Desktop", "Linux": "Linux/X11"}[system]
    (project / "export_presets.cfg").write_text(
        '[preset.0]\nname="Desktop"\nplatform=' + json.dumps(preset_platform) + '\nrunnable=true\n'
        'export_filter="all_resources"\ninclude_filter="*.json"\nexclude_filter="*_test.gd"\n'
        'script_export_mode=2\n[preset.0.options]\nbinary_format/architecture=' + json.dumps("universal" if system == "macOS" else arch) + '\n')
    return project


def publish(root, artifacts, version, target):
    release = root / "build" / ("v" + version) / target
    if release.exists():
        raise BuildError(f"Release already exists: {release}")
    release.parent.mkdir(exist_ok=True)
    previous = (root / "VERSION").read_text()
    artifacts.rename(release)
    try:
        if parse_version(version) > parse_version(previous):
            atomic_text(root / "VERSION", version + "\n")
    except Exception:
        release.rename(artifacts)
        raise
    try:
        atomic_text(root / "build/latest.json", json.dumps({"version": version, "target": target,
                    "directory": str(release.relative_to(root / "build"))}, indent=2) + "\n")
    except OSError as exc:
        print(f"Release is complete, but latest.json could not be updated: {exc}", file=sys.stderr)
    return release


def build(root, explicit_version=None, simuhome=None, *, windows_cross=False, downloads_dir=None):
    system, arch = ("Windows", "x86_64") if windows_cross else native_target()
    target = f"{system}-{arch}"
    simuhome = Path(simuhome or root.parent / "SimuHome").expanduser().resolve()
    if not (simuhome / "src/simulator/domain/home.py").is_file():
        raise BuildError("Use --simuhome-dir to select the SimuHome checkout needed for dependency analysis and smoke tests")
    folder, editor, engine = tool_paths(root)
    if not (folder / "tools.json").exists():
        raise BuildError("Run 'python tools/build.py setup' first")
    tool_hashes = json.loads((folder / "tools.json").read_text())
    if checksum(editor) != tool_hashes["editor"] or checksum(engine) != tool_hashes["engine"]:
        raise BuildError("Cached tools changed; rerun setup to restore verified tools")
    import PyInstaller
    if PyInstaller.__version__ != "6.16.0":
        raise BuildError("Run 'uv sync --locked --group build' to install the pinned build dependencies")
    version = explicit_version or next_version(root)
    parse_version(version)
    if (root / "build" / ("v" + version) / target).exists():
        raise BuildError("This version/target already exists; releases are never overwritten")
    source_hash = source_fingerprint(root)
    logs = root / "build/logs" / dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    logs.mkdir(parents=True)
    print(f"Building AmI-Habitat v{version} ({target})", flush=True)
    runner, python, env, path = [], sys.executable, None, str
    python_version = platform.python_version()
    if windows_cross:
        if __package__:
            from . import windows_cross as cross
        else:
            import windows_cross as cross
        tools = cross.prepare(root, download(root, TEMPLATES, downloads_dir))
        engine, runner, python, env = tools.engine, [str(tools.wine)], str(tools.python), tools.env
        path, python_version = cross.windows_path, cross.PYTHON_VERSION
    with tempfile.TemporaryDirectory(prefix=".staging-", dir=root / "build") as temporary:
        stage = Path(temporary)
        project = stage_sources(root, stage, version, (system, arch))
        # Refresh the fallback from the same checkout used for dependency analysis.
        if __package__:
            from .bundle_simulator import bundle_simulator
        else:
            from bundle_simulator import bundle_simulator
        bundle_simulator(simuhome, stage / "backend/resources/simuhome.zip")
        payload = stage / "payload"
        payload.mkdir()
        shutil.copy2(engine, payload / engine.name)
        if system == "macOS":
            run_checked(["/usr/bin/codesign", "--force", "--sign", "-", str(payload / engine.name)], logs / "engine-sign.log", stage)
        run_checked([str(editor), "--headless", "--path", str(project), "--editor", "--import", "--quit"], logs / "import.log", stage)
        pack = payload / "ami-habitat.pck"
        run_checked([str(editor), "--headless", "--path", str(project), "--export-pack", "Desktop", str(pack)], logs / "export.log", stage)
        if not pack.is_file():
            raise BuildError("Godot did not create a resource pack")
        # PyInstaller runs in the staging directory, including under Wine.
        command = [*runner, python, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--noupx", "--name", "AmI-Habitat",
                   "--distpath", "dist", "--workpath", "freeze", "--specpath", ".",
                   "--paths", ".", "--add-data", "payload:payload", "--add-data", "VERSION:.",
                   "--add-data", "backend/resources:backend/resources",
                   "--collect-submodules", "rdflib", "--exclude-module", "src",
                   "--hidden-import", "backend.virtual_devices", "--hidden-import", "backend.beia_lab"]
        for module in external_imports(simuhome) + ["uvicorn.loops.asyncio", "uvicorn.protocols.http.h11_impl", "uvicorn.lifespan.on"]:
            command += ["--hidden-import", module]
        command.append("desktop_entry.py")
        try:
            run_checked(command, logs / "freeze.log", stage, timeout=1200, env=env)
        finally:
            warnings = stage / "freeze/AmI-Habitat/warn-AmI-Habitat.txt"
            if warnings.exists():
                shutil.copy2(warnings, logs / "freeze-warnings.txt")
        artifacts = stage / "artifacts"
        artifacts.mkdir()
        package = artifacts / f"AmI-Habitat-v{version}-{target}"
        package.mkdir()
        frozen = stage / "dist" / ("AmI-Habitat.exe" if system == "Windows" else "AmI-Habitat")
        if system == "macOS":
            app = package / "AmI-Habitat.app"
            executable = app / "Contents/MacOS/AmI-Habitat"
            executable.parent.mkdir(parents=True)
            with (app / "Contents/Info.plist").open("wb") as handle:
                plistlib.dump({"CFBundleExecutable": "AmI-Habitat", "CFBundleName": "AmI-Habitat", "CFBundleDisplayName": "AmI-Habitat",
                              "CFBundleIdentifier": "com.github.icordos.ami-habitat", "CFBundlePackageType": "APPL",
                              "CFBundleShortVersionString": version, "CFBundleVersion": version,
                              "NSHighResolutionCapable": True}, handle)
        else:
            executable = package / frozen.name
        shutil.copy2(frozen, executable)
        executable.chmod(0o755)
        if system == "macOS":
            run_checked(["/usr/bin/codesign", "--force", "--sign", "-", "--timestamp=none", str(app)], logs / "sign.log", stage)
            run_checked(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app)], logs / "signature.log", stage)
        shutil.copy2(root / "ami-habitat.example.json", package / "ami-habitat.json")
        shutil.copy2(root / "THIRD_PARTY.md", package / "THIRD_PARTY.md")
        shutil.copy2(root / "docs/DESKTOP.md", package / "README.md")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        smoke_config = stage / "smoke.json"
        for prefix, core in (("", simuhome), ("fallback-", stage / "nonexistent-simulator")):
            smoke_config.write_text(json.dumps({"port": port, "simuhome_dir": path(core)}))
            runtime = logs / (prefix + "runtime")
            output = run_checked([*runner, str(executable), "--config", path(smoke_config),
                                  "--data-dir", path(runtime), "--smoke-test"],
                                 logs / (prefix + "smoke.log"), stage, timeout=150, env=env)
            if f"BUILD_SMOKE: PASS v{version}" not in output:
                raise BuildError(f"Missing {prefix}smoke success marker; see {logs}")
            if windows_cross:
                cross.verify_core(runtime, fallback=bool(prefix))
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                raise BuildError("Backend port remained open after frontend exit")
        if source_fingerprint(root) != source_hash:
            raise BuildError("Source files changed during build; retry with stable sources")
        archive = artifacts / (package.name + ".zip")
        if system == "macOS":
            run_checked(["/usr/bin/ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(package), str(archive)], logs / "archive.log", stage)
        else:
            shutil.make_archive(str(archive.with_suffix("")), "zip", artifacts, package.name)
        manifest = {"version": version, "platform": system, "architecture": arch, "godot": ENGINE_VERSION,
                    "python": python_version, "pyinstaller": PyInstaller.__version__, "source_sha256": source_hash,
                    "simuhome_source_sha256": checksum(simuhome / "src/simulator/domain/home.py"),
                    "bundled_simuhome_sha256": checksum(stage / "backend/resources/simuhome.zip"),
                    "built_at": dt.datetime.now(dt.timezone.utc).isoformat(), "archive": archive.name,
                    "launcher": executable.relative_to(artifacts).as_posix(), "sha256": checksum(archive),
                    "signing": "ad-hoc" if system == "macOS" else "unsigned", "smoke_test": "passed", "fallback_smoke_test": "passed"}
        if windows_cross:
            manifest.update(build_host="macOS", smoke_environment="Wine " + cross.WINE_VERSION)
        (artifacts / "build.json").write_text(json.dumps(manifest, indent=2) + "\n")
        (artifacts / "SHA256SUMS.txt").write_text(f"{manifest['sha256']}  {archive.name}\n")
        release = publish(root, artifacts, version, target)
    print(f"Built: {release}\nLauncher: {release / manifest['launcher']}\nLogs: {logs}", flush=True)
    return release


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("setup", "build", "build-windows", "version"))
    parser.add_argument("--version", dest="release_version", help="Explicit shared release version, useful for a CI matrix")
    parser.add_argument("--downloads-dir", type=Path, help="Reuse verified official archives")
    parser.add_argument("--simuhome-dir", type=Path, default=os.getenv("SIMUHOME_ROOT"))
    args = parser.parse_args()
    try:
        if args.command == "version":
            value = (ROOT / "VERSION").read_text().strip()
            parse_version(value)
            print(value)
        else:
            with build_lock(ROOT):
                if args.command == "setup":
                    setup(ROOT, args.downloads_dir)
                else:
                    cross = args.command == "build-windows" and sys.platform != "win32"
                    if cross and sys.platform != "darwin":
                        raise BuildError("build-windows requires macOS or Windows")
                    build(ROOT, args.release_version, args.simuhome_dir, windows_cross=cross, downloads_dir=args.downloads_dir)
    except (BuildError, OSError, ValueError, ImportError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        print(f"Build error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

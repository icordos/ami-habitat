import json
from pathlib import Path
import zipfile

import pytest

from tools import build


def test_targets_and_version_collision_protection(tmp_path):
    assert build.native_target("win32", "AMD64") == ("Windows", "x86_64")
    assert build.native_target("linux", "aarch64") == ("Linux", "arm64")
    assert build.native_target("darwin", "arm64") == ("macOS", "arm64")
    assert build.native_target("darwin", "x86_64") == ("macOS", "x86_64")
    with pytest.raises(build.BuildError):
        build.native_target("win32", "arm64")
    (tmp_path / "VERSION").write_text("0.1.0\n")
    (tmp_path / "build/v0.1.3/Linux-x86_64").mkdir(parents=True)
    assert build.next_version(tmp_path) == "0.1.4"
    for value in ("1.2", "01.2.3", "1.2.3-rc1", "../1.2.3"):
        with pytest.raises(build.BuildError):
            build.parse_version(value)


def test_safe_extraction_rejects_traversal_and_symlinks(tmp_path):
    archive = tmp_path / "unsafe.zip"
    for name in ("../escape", "/escape", "..\\escape"):
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr(name, "bad")
        with pytest.raises(build.BuildError):
            build.safe_extract(archive, tmp_path / "out")
    entry = zipfile.ZipInfo("link")
    entry.external_attr = 0o120777 << 16
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr(entry, "../escape")
    with pytest.raises(build.BuildError):
        build.safe_extract(archive, tmp_path / "out")


def test_publish_and_rollback_on_version_write_failure(tmp_path, monkeypatch):
    (tmp_path / "VERSION").write_text("0.1.0\n")
    (tmp_path / "build").mkdir()
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()
    (artifacts / "artifact").write_text("ready")
    with monkeypatch.context() as patch:
        def fail(*args):
            raise OSError("readonly")
        patch.setattr(build, "atomic_text", fail)
        with pytest.raises(OSError):
            build.publish(tmp_path, artifacts, "0.1.1", "Linux-x86_64")
    assert artifacts.exists()
    assert (tmp_path / "VERSION").read_text() == "0.1.0\n"
    release = build.publish(tmp_path, artifacts, "0.1.1", "Linux-x86_64")
    assert (release / "artifact").read_text() == "ready"
    assert (tmp_path / "VERSION").read_text() == "0.1.1\n"
    with pytest.raises(build.BuildError):
        build.publish(tmp_path, artifacts, "0.1.1", "Linux-x86_64")


def test_lock_rejects_parallel_build(tmp_path):
    with build.build_lock(tmp_path):
        with pytest.raises(build.BuildError, match="Another build"):
            with build.build_lock(tmp_path):
                pytest.fail("duplicate lock")


def test_dependency_scan_excludes_external_source_and_includes_dynamic_dependencies(tmp_path):
    source = tmp_path / "src/simulator/domain"
    source.mkdir(parents=True)
    (source / "home.py").write_text("import queue\nfrom pydantic import BaseModel\nfrom src.simulator.domain.other import Other\nfrom .other import Other\n")
    assert build.external_imports(tmp_path) == ["pydantic", "queue"]


def test_setup_pins_upstream_tools():
    assert len(build.SHA512) == 5
    assert all(len(value) == 128 for value in build.SHA512.values())


def test_windows_preset_on_mac(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "native_target", lambda: ("macOS", "arm64"))
    project = build.stage_sources(build.ROOT, tmp_path, "1.2.3", ("Windows", "x86_64"))
    preset = (project / "export_presets.cfg").read_text()
    assert 'platform="Windows Desktop"' in preset
    assert 'binary_format/architecture="x86_64"' in preset
    assert 'config/version="1.2.3"' in (project / "project.godot").read_text()
    assert not list(project.glob("*_test.gd"))


def test_wine_paths_and_smoke_checks(tmp_path):
    from tools import windows_cross
    if build.os.name != "nt":
        assert windows_cross.windows_path("/Users/a b/SimuHome") == r"Z:\Users\a b\SimuHome"
    log = tmp_path / "ami-habitat.log"
    for fallback, path in [(True, r"C:\Temp\resources\simuhome.zip"), (False, r"Z:\src\SimuHome")]:
        log.write_text(f"AmI-Habitat ready; active core={path}\n")
        windows_cross.verify_core(tmp_path, fallback=fallback)
        with pytest.raises(ValueError):
            windows_cross.verify_core(tmp_path, fallback=not fallback)


def test_build_errors_cannot_be_hidden_by_successful_exit():
    assert build.fatal_output("6572 ERROR: Hidden import 'dependency' not found")
    assert build.fatal_output("SCRIPT ERROR: Parse Error")
    assert not build.fatal_output('ERROR: Parameter "m" is null.\n at: mesh_get_surface_count (servers/rendering/dummy/storage/mesh_storage.h:120)')

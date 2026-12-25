import json
import os
from pathlib import Path
from shutil import copytree, ignore_patterns
import socket
import subprocess
import sys

import pytest

from backend import desktop
from tools.bundle_simulator import bundle_simulator

SIMUHOME = Path(os.environ.get("SIMUHOME_ROOT", Path(__file__).resolve().parents[2] / "SimuHome")).resolve()


def write_config(directory, **values):
    path = directory / "ami-habitat.json"
    path.write_text(json.dumps({"simuhome_dir": str(SIMUHOME), **values}))
    return path


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_config_paths_and_strict_validation(tmp_path, monkeypatch):
    fake_simulator = tmp_path / "checkout"
    home = fake_simulator / "src/simulator/domain/home.py"
    home.parent.mkdir(parents=True)
    home.touch()
    episodes = tmp_path / "episodes"
    episodes.mkdir()
    config = write_config(tmp_path, port=9095, simuhome_dir="checkout", scenario_dir="episodes")
    monkeypatch.chdir(tmp_path.parent)
    settings, simulator, scenarios = desktop.load_settings(config)
    assert settings.port == 9095 and simulator == fake_simulator and scenarios == episodes
    for value in (0, 65536, True, "8088", 1.5):
        with pytest.raises(ValueError):
            desktop.load_settings(write_config(tmp_path, port=value))
    for value in ("", None):
        with pytest.raises(ValueError):
            desktop.load_settings(write_config(tmp_path, simuhome_dir=value))
    with pytest.raises(ValueError):
        desktop.load_settings(write_config(tmp_path, unknown=True))
    _, simulator, scenarios = desktop.load_settings(write_config(tmp_path, simuhome_dir="does-not-exist"))
    assert simulator == tmp_path / "does-not-exist"
    assert scenarios == simulator / "data/benchmark"
    config.write_text("{broken")
    with pytest.raises(ValueError, match="Invalid configuration"):
        desktop.load_settings(config)


def test_portable_example_and_local_override(tmp_path, monkeypatch):
    example = Path(__file__).resolve().parents[1] / "ami-habitat.example.json"
    config = tmp_path / "ami-habitat.example.json"
    config.write_bytes(example.read_bytes())
    monkeypatch.setattr(desktop, "application_directory", lambda: tmp_path)
    monkeypatch.setattr(desktop, "user_data_directory", lambda: tmp_path / "user-data")
    assert desktop.default_config() == config
    settings, simulator, _ = desktop.load_settings(config)
    assert settings == desktop.Settings()
    assert simulator == tmp_path.parent / "SimuHome"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert desktop.default_config() == tmp_path / "ami-habitat.json"
    legacy = tmp_path / "realhome.json"
    legacy.write_text('{"port": 9898}')
    assert desktop.default_config() == legacy
    monkeypatch.setattr(sys, "frozen", False)
    assert desktop.default_config() == legacy
    local = write_config(tmp_path, port=9095)
    assert desktop.default_config() == local
    assert desktop.load_settings(local)[0].port == 9095


def test_shared_config_applies_to_every_packaged_release(tmp_path, monkeypatch):
    release, shared = tmp_path / "release", tmp_path / "user-data"
    release.mkdir()
    shared.mkdir()
    monkeypatch.setattr(desktop, "application_directory", lambda: release)
    monkeypatch.setattr(desktop, "user_data_directory", lambda: shared)
    beside = write_config(release)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert desktop.default_config() == beside
    common = write_config(shared)
    assert desktop.default_config() == common
    monkeypatch.setattr(sys, "frozen", False)
    assert desktop.default_config() == beside  # source runs keep their own config


def test_cold_start_without_external_simulator_uses_bundled_core(tmp_path):
    # Generate a fresh fallback without reading or writing a developer's local ZIP.
    root = Path(__file__).resolve().parents[1]
    copytree(root / "backend", tmp_path / "backend",
             ignore=ignore_patterns("__pycache__", "simuhome.zip"))
    (tmp_path / "VERSION").write_bytes((root / "VERSION").read_bytes())
    bundle_simulator(SIMUHOME, tmp_path / "backend/resources/simuhome.zip")
    # A fresh interpreter ensures src cannot be reused from previous runtime tests.
    script = '''
import sys
from pathlib import Path
from fastapi.testclient import TestClient
from backend.app import create_app
from backend.runtime import Runtime
runtime = Runtime(simulator_root=Path(sys.argv[1]))
assert runtime.using_bundled_simulator
assert "simuhome.zip" in sys.modules["src.simulator.domain.home"].__file__
with TestClient(create_app(runtime)) as client:
    assert client.get("/api/health").json()["simuhome"] == {"found": False, "path": str(Path(sys.argv[1]).resolve())}
    assert [entry["id"] for entry in client.get("/api/scenarios").json()] == ["lab308", "beia"]
    state = client.get("/api/state").json()
    assert state["scenario_id"] == "lab308"
    assert len(state["rooms"]["lab308"]["devices"]) == 7
    response = client.post("/workspaces/lab308/artifacts/lights_308/actions/turn_on", json={"brightness": 209})
    assert response.status_code == 200 and response.json()["attributes"]["brightness"] == 209
    response = client.post("/workspaces/lab308/artifacts/blinds_308/actions/open_cover", json={})
    assert response.status_code == 200
    assert response.json()["attributes"]["target_position"] == 100
print("FALLBACK_PASS")
'''
    result = subprocess.run([sys.executable, "-c", script, str(tmp_path / "missing")],
                            cwd=tmp_path, text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "FALLBACK_PASS" in result.stdout


def test_frozen_config_location_and_library_isolation(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "AmI-Habitat.app/Contents/MacOS/AmI-Habitat"))
    assert desktop.application_directory() == tmp_path
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/_MEIxxx")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/system/libraries")
    env = desktop.child_environment(9191, tmp_path / "ami-habitat.json")
    assert env["AMI_HABITAT_CONFIG"] == str((tmp_path / "ami-habitat.json").resolve())
    assert env["AMI_HABITAT_API_URL"] == "http://127.0.0.1:9191"
    assert env["REALHOME_API_URL"] == env["AMI_HABITAT_API_URL"]
    assert env["LD_LIBRARY_PATH"] == "/system/libraries"
    monkeypatch.delenv("LD_LIBRARY_PATH_ORIG")
    assert "LD_LIBRARY_PATH" not in desktop.child_environment(9191)


def test_port_conflict_does_not_launch_or_attach_to_another_service(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop, "frontend_command", lambda *a: ["unused"])
    monkeypatch.setattr(desktop, "start_frontend", lambda *a: pytest.fail("must not launch a viewer"))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        config = write_config(tmp_path, port=listener.getsockname()[1])
        with pytest.raises(RuntimeError, match="Cannot start HASP"):
            desktop.run(config, data_dir=tmp_path / "logs")
        assert listener.fileno() != -1


@pytest.mark.parametrize("child_exit", [0, 7])
def test_real_backend_lifecycle_and_configured_client_port(tmp_path, monkeypatch, child_exit):
    port = free_port()
    child_script = tmp_path / "viewer.py"
    child_script.write_text('''import json
import os, os, sys, urllib.request
base = os.environ['AMI_HABITAT_API_URL']
state = json.load(urllib.request.urlopen(base + '/api/state'))
assert state['scenario_id'] == 'lab308'
assert len(state['rooms']['lab308']['devices']) == 7
request = urllib.request.Request(base + '/workspaces/lab308/artifacts/lights_308/actions/turn_on',
    data=b'{"brightness": 211}', headers={'Content-Type': 'application/json'})
result = json.load(urllib.request.urlopen(request))
assert result['attributes']['brightness'] == 211
sys.exit(''' + str(child_exit) + ')\n')
    monkeypatch.setattr(desktop, "frontend_command", lambda *a: [sys.executable, str(child_script)])
    config = write_config(tmp_path, port=port)
    if child_exit:
        with pytest.raises(RuntimeError, match="Godot exited with code 7"):
            desktop.run(config, data_dir=tmp_path / "logs")
    else:
        assert desktop.run(config, data_dir=tmp_path / "logs") == 0
    with socket.socket() as probe:
        assert probe.connect_ex(("127.0.0.1", port)) != 0


def test_bad_backend_startup_does_not_launch_frontend(tmp_path, monkeypatch):
    from backend.runtime import Runtime
    port = free_port()
    def fail(_self, _scenario):
        raise RuntimeError("deliberate startup failure")
    monkeypatch.setattr(Runtime, "load", fail)
    monkeypatch.setattr(desktop, "frontend_command", lambda *a: ["unused"])
    monkeypatch.setattr(desktop, "start_frontend", lambda *a: pytest.fail("must not launch"))
    with pytest.raises(RuntimeError, match="HASP startup failed"):
        desktop.run(write_config(tmp_path, port=port), data_dir=tmp_path / "logs")
    with socket.socket() as probe:
        assert probe.connect_ex(("127.0.0.1", port)) != 0

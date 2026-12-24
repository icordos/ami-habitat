from datetime import datetime
import os
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from rdflib import Graph, RDF, URIRef

from backend.app import create_app
from backend.runtime import Runtime
from backend.scenarios import LAB308_DEFINITION
from backend.hasp import HMAS, TD, HCTL


@pytest.fixture
def lab(tmp_path):
    runtime = Runtime(scenario_dir=tmp_path)
    with TestClient(create_app(runtime)) as client:
        yield client, runtime


def test_embedded_source_matches_reference():
    root = os.getenv("AMI_AGENTS_ROOT")
    if not root:
        pytest.skip("Set AMI_AGENTS_ROOT to the reference AmI checkout")
    path = Path(root) / "ami_agents/environment/integration/HomeAssistant/lab308.yaml"
    assert LAB308_DEFINITION == yaml.safe_load(path.read_text())


def test_exact_seven_devices_and_initial_values(lab):
    c, runtime = lab
    snapshot = c.get("/api/state").json()
    devices = {d["device_id"]: d for d in snapshot["rooms"]["lab308"]["devices"]}
    assert set(devices) == set(LAB308_DEFINITION["devices"])
    assert set(runtime.home.devices_by_id) == set(devices)  # Real simulation devices, not snapshot aliases.
    for did, configs in LAB308_DEFINITION["devices"].items():
        config = configs[0]
        assert devices[did]["configuration"] == config
        attrs = devices[did]["attributes"]
        if "initial_value" in config:
            assert attrs["state"] == config["initial_value"]
        if config["platform"] == "sensor":
            assert attrs["name"] == config["name"]
            if "class" in config:
                assert attrs["device_class"] == config["class"]
            if "unit_of_measurement" in config:
                assert attrs["unit_of_measurement"] == config["unit_of_measurement"]
    assert devices["lights_308"]["attributes"]["brightness"] == 128
    clock = datetime.fromisoformat(devices["clock_308"]["attributes"]["state"])
    assert clock.tzinfo is not None
    assert clock.replace(tzinfo=None) == datetime.fromisoformat(snapshot["current_time"])
    graph = Graph().parse(data=c.get("/workspaces/lab308").text, format="turtle")
    assert len(list(graph.subjects(RDF.type, HMAS.Artifact))) == 7
    assert c.get("/workspaces/lab308/artifacts/__presence").status_code == 404
    assert c.get("/workspaces/lab308/artifacts/lab308_humidity_sensor").status_code == 404


def test_discovered_light_actions_color_range_validation_and_reload(lab):
    c, _ = lab
    c.headers["X-HASP-Variant"] = "legacy"
    base = "/workspaces/lab308/artifacts/lights_308"
    graph = Graph().parse(data=c.get(base).text, format="turtle")
    artifact = URIRef("http://testserver" + base + "#artifact")
    targets = {}
    for action in graph.objects(artifact, TD.hasActionAffordance):
        name = str(graph.value(action, TD.name))
        targets[name] = str(graph.value(graph.value(action, TD.hasForm), HCTL.hasTarget))
    assert set(targets) == {"turn_on", "turn_off", "toggle"}
    result = c.post(targets["turn_on"], json={"brightness": 255, "hs_color": [240, 100]})
    assert result.status_code == 200
    attrs = result.json()["attributes"]
    assert attrs["state"] == "on" and attrs["brightness"] == 255 and attrs["hs_color"] == [240, 100]
    for bad in [{"brightness": 256}, {"brightness": True}, {"brightness": 1.5},
                {"hs_color": [361, 50]}, {"hs_color": [0, 101]}, {"hs_color": [0]},
                {"brightness": 200, "hs_color": [0, -1]}, {"bogus": 2}]:
        assert c.post(targets["turn_on"], json=bad).status_code == 422
        assert c.get(base + "/properties/brightness").json() == 255
        assert c.get(base + "/properties/hs_color").json() == [240, 100]
    assert c.post(targets["toggle"], json={}).json()["attributes"]["state"] == "off"
    # Switching off removes the artificial-light contribution.
    assert c.get("/workspaces/lab308/artifacts/internal_light_sensing_308/properties/state").json() == 250
    assert c.get("/workspaces/lab308/artifacts/external_light_sensing_308/properties/state").json() == 5000
    revision = c.get("/api/state").json()["revision"]
    c.post("/api/scenarios/load", json={"scenario_id": "lab308"})
    assert c.get(base + "/properties/brightness").json() == 128
    assert c.get(base + "/properties/state").json() == "off"
    for header in ("X-AmI-Habitat-Revision", "X-RealHome-Revision"):
        assert c.post(targets["turn_on"], json={}, headers={header: str(revision)}).status_code == 409
    assert c.post("/workspaces/lab308/artifacts/temperature_sensing_308/actions/turn_on", json={}).status_code == 404


def test_blinds_ticks_duration_stop_reverse_and_clock():
    Runtime()  # Load the external SimuHome package before importing the extension.
    from backend.virtual_devices import VirtualHome
    home = VirtualHome(LAB308_DEFINITION, lambda: {}, tick_interval=0.1, base_time="2026-09-24 09:00:00")
    cover = home.devices_by_id["blinds_308"][1]
    clock = home.devices_by_id["clock_308"][1]
    start = datetime.fromisoformat(clock.get_all_attributes()["state"])

    def action(name, **args):
        result = home._execute_command("blinds_308", 1, "Virtual", name, args)
        assert result.success

    action("open_cover")
    home._fast_forward_to(9)
    assert cover.values["current_position"] == 0  # No sub-second motion updates.
    home._fast_forward_to(10)
    assert cover.values["current_position"] == pytest.approx(100 / 30)
    home._fast_forward_to(299)
    assert cover.values["state"] == "opening"
    home._fast_forward_to(300)
    assert cover.values["current_position"] == 100 and cover.values["state"] == "open"
    assert (datetime.fromisoformat(clock.get_all_attributes()["state"]) - start).total_seconds() == 30
    action("close_cover")
    home._fast_forward_to(450)
    assert cover.values["current_position"] == 50
    action("stop_cover")
    home._fast_forward_to(550)
    assert cover.values["current_position"] == 50
    action("set_cover_position", position=80)
    home._fast_forward_to(640)
    assert cover.values["current_position"] == 80 and cover.values["state"] == "open"
    action("close_cover")
    home._fast_forward_to(880)
    assert cover.values["current_position"] == 0 and cover.values["state"] == "closed"


def test_counter_tracks_residents_expiry_and_reset(lab):
    c, runtime = lab
    now = [0.0]
    runtime._clock = lambda: now[0]
    revision = runtime.revision
    path = "/workspaces/lab308/artifacts/person_counter_308/properties/state"
    def presence(actor, room):
        return c.post("/api/character/presence", json={"actor_id": actor, "room_id": room, "revision": revision})
    presence("a", "lab308")
    presence("b", "lab308")
    assert c.get(path).json() == 2
    presence("a", None)
    assert c.get(path).json() == 1
    now[0] += 7
    assert c.get(path).json() == 0
    presence("b", "lab308")
    c.post("/api/scenarios/load", json={"scenario_id": "lab308"})
    assert c.get(path).json() == 0

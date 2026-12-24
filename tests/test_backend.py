import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from rdflib import Graph, RDF, URIRef

from backend.app import create_app
from backend.hasp import HMAS, TD, HCTL, JS
from backend.runtime import Runtime


@pytest.fixture
def client(tmp_path):
    runtime = Runtime(scenario_dir=tmp_path)
    episode = {
        "query": "Turn on the lamp",
        "initial_home_config": {
            "tick_interval": 0.01,
            "base_time": "2025-08-23 12:00:00",
            "rooms": {"study": {"devices": [{
                "device_id": "study_lamp", "device_type": "dimmable_light",
                "attributes": {"1.OnOff.OnOff": False, "1.LevelControl.CurrentLevel": 100}
            }], "state": {"temperature": 2200, "humidity": 4500, "illuminance": 100}}}
        }
    }
    (tmp_path / "lamp.json").write_text(json.dumps(episode))
    with TestClient(create_app(runtime)) as c:
        yield c, runtime, tmp_path, episode


def test_discovery_links_and_typed_property(client):
    c, _, _, _ = client
    assert c.get("/api/state").json()["scenario_id"] == "lab308"
    assert c.post("/api/scenarios/load", json={"scenario_id": "lamp.json"}).status_code == 200
    graph = Graph().parse(data=c.get("/").text, format="turtle")
    platform = next(graph.subjects(RDF.type, HMAS.HypermediaMASPlatform))
    assert str(graph.value(platform, TD.title)) == "AmI-Habitat"
    assert c.get("/openapi.json").json()["info"]["title"] == "AmI-Habitat"
    ws = next(graph.objects(platform, HMAS.hosts))
    graph = Graph().parse(data=c.get(str(ws).split("#")[0]).text, format="turtle")
    artifact = URIRef("http://testserver/workspaces/study/artifacts/study_lamp#artifact")
    assert (ws, HMAS.contains, artifact) in graph
    graph = Graph().parse(data=c.get(str(artifact).split("#")[0]).text, format="turtle")
    properties = list(graph.objects(artifact, TD.hasPropertyAffordance))
    assert properties
    for prop in properties:
        form = graph.value(prop, TD.hasForm)
        url = graph.value(form, HCTL.hasTarget)
        assert c.get(str(url)).status_code == 200
    response = c.get("/workspaces/study/artifacts/study_lamp/properties/1.OnOff.OnOff")
    assert response.json() is False
    assert c.get("/workspaces/study/artifacts/study_temperature_sensor/properties/state").json() == 22.0
    actions = {str(graph.value(action, TD.name)): str(graph.value(graph.value(action, TD.hasForm), HCTL.hasTarget))
               for action in graph.objects(artifact, TD.hasActionAffordance)}
    assert c.post(actions["light_turn_on"], json={"brightness": 255}).status_code == 200
    assert c.get("/workspaces/study/artifacts/study_lamp/properties/1.OnOff.OnOff").json() is True
    assert c.get("/workspaces/study/artifacts/study_lamp/properties/1.LevelControl.CurrentLevel").json() == 254
    assert c.get("/workspaces/study/properties/illuminance").json() == 600
    assert c.post(actions["light_turn_off"]).status_code == 200


def test_failed_load_preserves_world_and_success_replaces_it(client):
    c, runtime, directory, episode = client
    first = c.post("/api/scenarios/load", json={"scenario_id": "lamp.json"}).json()
    old_home = runtime.home
    bad = json.loads(json.dumps(episode))
    bad["initial_home_config"]["rooms"]["study"]["devices"][0]["device_type"] = "unsupported"
    (directory / "bad.json").write_text(json.dumps(bad))
    assert c.post("/api/scenarios/load", json={"scenario_id": "bad.json"}).status_code == 422
    assert runtime.home is old_home and old_home.is_running
    assert c.get("/api/state").json()["revision"] == first["revision"]
    episode["initial_home_config"]["rooms"] = {"hall": {"devices": [], "state": {"humidity": 4000}}}
    (directory / "hall.json").write_text(json.dumps(episode))
    second = c.post("/api/scenarios/load", json={"scenario_id": "hall.json"}).json()
    assert set(second["rooms"]) == {"hall"}
    assert second["revision"] == first["revision"] + 1
    assert not old_home.is_running
    assert c.get("/workspaces/study").status_code == 404


def test_invalid_paths_and_missing_properties(client):
    c, _, _, _ = client
    assert c.post("/api/scenarios/load", json={"scenario_id": "../outside.json"}).status_code == 422
    assert c.get("/workspaces/unknown").status_code == 404
    c.post("/api/scenarios/load", json={"scenario_id": "lamp.json"})
    assert c.get("/workspaces/study/artifacts/study_lamp/properties/missing").status_code == 404


def test_builtin_default_without_scenario_files(tmp_path):
    runtime = Runtime(scenario_dir=tmp_path / "missing")
    with TestClient(create_app(runtime)) as c:
        catalog = c.get("/api/scenarios").json()
        assert catalog == [
            {"id": "lab308", "name": "Lab 308 (built-in)", "source": "builtin", "is_default": True},
            {"id": "beia", "name": "BEIA Living Lab (built-in)", "source": "builtin", "is_default": False},
        ]
        state = c.get("/api/state").json()
        assert state["scenario_id"] == "lab308"
        assert set(state["rooms"]) == {"lab308"}
        assert {d["device_id"] for d in state["rooms"]["lab308"]["devices"]} == {
            "lights_308", "blinds_308", "temperature_sensing_308", "internal_light_sensing_308",
            "external_light_sensing_308", "person_counter_308", "clock_308"}
        base = "/workspaces/lab308/artifacts/"
        assert c.get(base + "lights_308/properties/state").json() == "off"
        assert c.get(base + "blinds_308/properties/current_position").json() == 0
        assert c.get(base + "person_counter_308/properties/state").json() == 0


def test_builtin_and_files_coexist_and_reload_cleanly(client):
    c, _, directory, episode = client
    # A file with the same stem keeps its own ID and cannot replace the built-in.
    (directory / "lab308.json").write_text(json.dumps(episode))
    catalog = c.get("/api/scenarios").json()
    assert [entry["id"] for entry in catalog] == ["lab308", "beia", "lab308.json", "lamp.json"]
    assert catalog[0]["is_default"] is True
    assert all(entry["source"] == "builtin" for entry in catalog[:2])
    assert all(entry["source"] == "file" for entry in catalog[2:])
    first = c.get("/api/state").json()
    c.post("/api/character/presence", json={"actor_id": "alice", "room_id": "lab308", "revision": first["revision"]})
    loaded = c.post("/api/scenarios/load", json={"scenario_id": "lab308.json"}).json()
    assert set(loaded["rooms"]) == {"study"}
    reloaded = c.post("/api/scenarios/load", json={"scenario_id": "lab308"}).json()
    assert reloaded["revision"] > loaded["revision"]
    assert reloaded["rooms"]["lab308"]["presence"]["people_count"] == 0
    assert c.get("/workspaces/study").status_code == 404


def test_sensor_devices_have_live_values_units_and_hasp_profiles(client):
    c, runtime, directory, episode = client
    episode["initial_home_config"]["rooms"]["study"]["state"]["temperature"] = 2750
    (directory / "warm.json").write_text(json.dumps(episode))
    for scenario, expected in [("lamp.json", 22.0), ("warm.json", 27.5)]:
        state = c.post("/api/scenarios/load", json={"scenario_id": scenario}).json()
        room = state["rooms"]["study"]
        sensors = [d for d in room["devices"] if d.get("source") == "realhome_sensor"]
        assert len(sensors) == 4
        temperature = next(d for d in sensors if d["measurement"] == "temperature")
        assert temperature["attributes"] == {"state": expected, "unit": "°C"}
        assert temperature["attributes"]["state"] == room["state"]["temperature"] / 100
        ws = Graph().parse(data=c.get("/workspaces/study").text, format="turtle")
        for sensor in sensors:
            base = "http://testserver/workspaces/study/artifacts/" + sensor["device_id"]
            artifact = URIRef(base + "#artifact")
            assert list(ws.subjects(HMAS.contains, artifact))
            graph = Graph().parse(data=c.get(base).text, format="turtle")
            for prop in graph.objects(artifact, TD.hasPropertyAffordance):
                target = graph.value(graph.value(prop, TD.hasForm), HCTL.hasTarget)
                assert c.get(str(target)).status_code == 200
            assert c.get(base + "/properties/unit").json() == sensor["attributes"]["unit"]
        # Polling adds no duplicate devices and never inserts adapters into SimuHome.
        assert len(c.get("/api/state").json()["rooms"]["study"]["devices"]) == 5
        native = runtime.home.queue_api("get_home_state").data["rooms"]["study"]
        assert len(native["devices"]) == 1
        assert "state" not in native["devices"][0]["attributes"]


def test_sensor_ids_do_not_overwrite_scenario_devices(client):
    c, _, directory, episode = client
    episode["initial_home_config"]["rooms"]["study"]["devices"][0]["device_id"] = "study_temperature_sensor"
    (directory / "collision.json").write_text(json.dumps(episode))
    state = c.post("/api/scenarios/load", json={"scenario_id": "collision.json"}).json()
    devices = state["rooms"]["study"]["devices"]
    assert len({d["device_id"] for d in devices}) == len(devices)
    base = "/workspaces/study/artifacts/"
    assert c.get(base + "study_temperature_sensor/properties/1.OnOff.OnOff").json() is False
    assert c.get(base + "_study_temperature_sensor/properties/state").json() == 22.0


def test_every_local_benchmark_initializes():
    runtime = Runtime()
    paths = sorted(runtime.scenario_dir.glob("*.json"))
    if not paths:
        pytest.skip("No local benchmark available")
    for path in paths:
        payload = json.loads(path.read_text())
        config = runtime.Config.model_validate(payload["initial_home_config"])
        home = runtime.Home(tick_interval=config.tick_interval, base_time=config.base_time)
        result = runtime.initialize(home, config)
        assert result.success, f"{path.name}: {result.error_detail}"
        state = home._get_home_state().data
        assert set(state["rooms"]) == set(config.rooms), path.name
        expected = sum(len(r.devices) for r in config.rooms.values())
        assert sum(len(r.get("devices", [])) for r in state["rooms"].values()) == expected, path.name


def test_presence_transitions_are_discoverable_and_typed(client):
    c, _, directory, episode = client
    episode["initial_home_config"]["rooms"]["hall"] = {"devices": [], "state": {"humidity": 4000}}
    (directory / "two.json").write_text(json.dumps(episode))
    revision = c.post("/api/scenarios/load", json={"scenario_id": "two.json"}).json()["revision"]
    base = "/workspaces/study/artifacts/__presence"
    assert c.get(base + "/properties/state").json() is False
    workspace = Graph().parse(data=c.get("/workspaces/study").text, format="turtle")
    artifact = URIRef("http://testserver" + base + "#artifact")
    assert list(workspace.subjects(HMAS.contains, artifact))
    graph = Graph().parse(data=c.get(base).text, format="turtle")
    for name, kind in [("state", JS.BooleanSchema), ("people_count", JS.IntegerSchema)]:
        prop = URIRef("http://testserver" + base + "/properties/" + name + "#property")
        assert (graph.value(prop, TD.hasOutputSchema), RDF.type, kind) in graph

    def enter(actor, room):
        response = c.post("/api/character/presence", json={"actor_id": actor, "room_id": room, "revision": revision})
        assert response.status_code == 200
        return response.json()["rooms"]

    assert enter("alice", "study")["study"] == {"state": True, "people_count": 1}
    assert c.get(base + "/properties/state").json() is True
    assert enter("alice", "study")["study"]["people_count"] == 1  # Heartbeat is idempotent.
    assert enter("bob", "study")["study"]["people_count"] == 2
    rooms = enter("alice", "hall")
    assert rooms["study"]["people_count"] == rooms["hall"]["people_count"] == 1
    assert enter("bob", None)["study"] == {"state": False, "people_count": 0}
    assert c.get(base + "/properties/people_count").json() == 0
    assert c.get("/api/state").json()["rooms"]["hall"]["presence"]["state"] is True


def test_presence_expiry_validation_and_scenario_reset(client):
    c, runtime, _, _ = client
    now = [100.0]
    runtime._clock = lambda: now[0]
    revision = c.post("/api/scenarios/load", json={"scenario_id": "lamp.json"}).json()["revision"]
    payload = {"actor_id": "resident", "room_id": "study", "revision": revision}
    assert c.post("/api/character/presence", json=payload).status_code == 200
    assert c.post("/api/character/presence", json={**payload, "room_id": "missing"}).status_code == 422
    now[0] += runtime.PRESENCE_LEASE_SECONDS - 0.1
    assert c.get("/api/state").json()["rooms"]["study"]["presence"]["state"] is True
    now[0] += 0.2
    assert c.get("/workspaces/study/artifacts/__presence/properties/state").json() is False
    assert c.post("/api/character/presence", json=payload).status_code == 200
    state = c.post("/api/scenarios/load", json={"scenario_id": "lamp.json"}).json()
    assert state["rooms"]["study"]["presence"] == {"state": False, "people_count": 0}
    assert c.post("/api/character/presence", json=payload).status_code == 409
    assert c.post("/api/character/presence", json={**payload, "actor_id": ""}).status_code == 422

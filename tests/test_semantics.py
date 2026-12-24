import ast
import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace
import urllib.parse

import pytest
from fastapi.testclient import TestClient
from rdflib import Graph, RDF, URIRef

from backend.app import create_app
from backend.hasp import HMAS, TD, HCTL, JS, build_graph
from backend.runtime import Runtime
from backend.scenarios import LAB308_DEFINITION
from backend.semantics import SOSA, SSN, TDSOSA, QUDT, UNIT, TIME, RH, query_effects

BASE = "http://testserver"
LAB = BASE + "/workspaces/lab308"
BLINDS = LAB + "/artifacts/blinds_308"
ACTIONS_QUERY = "/_graph/query/actions-affecting-observable-property"
EFFECTS_QUERY = "/_graph/query/action-effects"
REFERENCE = os.getenv("AMI_AGENTS_ROOT")


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.delenv("TD_SOSA_PROPERTY_RANGES", raising=False)
    runtime = Runtime(scenario_dir=tmp_path)
    with TestClient(create_app(runtime, graph_snapshot_dir=tmp_path / "graphs", hasp_variant="legacy")) as client:
        yield client, runtime, tmp_path


def get_graph(client, url="/_graph"):
    response = client.get(url)
    assert response.status_code == 200
    return Graph().parse(data=response.text, format="turtle")


def action_query(client, token):
    response = client.post(ACTIONS_QUERY, json={"workspace_id": "lab308", "observable_property": token})
    assert response.status_code == 200
    return response.json()


def test_discovery_semantic_links_and_executable_forms(lab):
    client, _, _ = lab
    full = get_graph(client)
    assert len(set(full.subjects(RDF.type, HMAS.Artifact))) == 7
    for artifact in full.subjects(RDF.type, HMAS.Artifact):
        leaf = get_graph(client, str(artifact).split("#")[0])
        assert set(leaf).issubset(set(full))
        for prop in leaf.subjects(RDF.type, TDSOSA.ObservablePropertyAffordance):
            env = leaf.value(prop, TDSOSA.affordsProperty)
            assert (env, RDF.type, SOSA.ObservableProperty) in leaf
            foi = leaf.value(env, SSN.isPropertyOf)
            assert (foi, SSN.hasProperty, env) in leaf
            assert leaf.value(prop, TD.isObservable).toPython() is False  # no WebSub claim
            target = leaf.value(leaf.value(prop, TD.hasForm), HCTL.hasTarget)
            assert client.get(str(target)).status_code == 200
    for sensor, unit in [("internal_light_sensing_308", UNIT.LUX), ("external_light_sensing_308", UNIT.LUX),
                         ("temperature_sensing_308", UNIT.DEG_C), ("person_counter_308", UNIT.NUM)]:
        env = URIRef(f"{LAB}/environment/{sensor}_state")
        assert (env, QUDT.unit, unit) in full
    # Device metadata is not accidentally modeled as a physical reading/effect.
    assert not list(full.objects(URIRef(BLINDS + "/properties/open_close_duration#property"), TDSOSA.affordsProperty))


def test_property_query_directions_units_and_action_uri_alias(lab):
    client, _, _ = lab
    result = action_query(client, "blinds_308_current_position")
    assert result["target_min"] is None and result["target_max"] is None  # no invented comfort policy
    assert result["target_unit"] == "%"
    rows = {r["action_name"]: r for r in result["actions"]}
    assert {name: row["direction"] for name, row in rows.items()} == {
        "close_cover": "decrease", "open_cover": "increase", "set_cover_position": ""}
    for row in rows.values():
        assert row["settling_time_seconds"] == 30
        assert row["settling_time_unit"] == str(TIME.unitSecond)
    alias = client.post(ACTIONS_QUERY, json={"workspace_id": "lab308", "property_uri": result["property_uri"]})
    assert alias.json() == result
    target = rows["open_cover"]["action_target"]
    effect_query = {"workspace_id": "lab308", "action_url": target}
    effects = client.post(EFFECTS_QUERY, json=effect_query).json()["effects"]
    assert {row["property_name"] for row in effects} == {
        "blinds_308_current_position", "blinds_308_target_position", "blinds_308_state", "internal_light_sensing_308_state"}
    effect_query["action_url"] = target + "#action"
    assert client.post(EFFECTS_QUERY, json=effect_query).json()["effects"] == effects
    assert client.post(target, json={}).status_code == 200
    assert client.get(BLINDS + "/properties/target_position").json() == 100
    assert client.post(BLINDS + "/actions/stop_cover", json={}).status_code == 200


def test_conditional_effects_match_light_behavior_and_sensor_model(lab):
    client, _, _ = lab
    brightness = action_query(client, "lights_308_brightness")["actions"]
    assert [row["action_name"] for row in brightness] == ["turn_on"]
    assert brightness[0]["direction"] == ""  # setpoint could increase or decrease
    graph = get_graph(client)
    actuation = URIRef(brightness[0]["actuation_uri"])
    assert str(graph.value(actuation, RH.requiresInput)) == "brightness"
    target = brightness[0]["action_target"]
    for value in (220, 30):
        assert client.post(target, json={"brightness": value}).status_code == 200
        assert client.get(LAB + "/artifacts/lights_308/properties/brightness").json() == value
    client.post(target, json={})
    assert client.get(LAB + "/artifacts/lights_308/properties/brightness").json() == 30
    assert action_query(client, "external_light_sensing_308_state")["actions"] == []
    assert client.get(f"{LAB}/artifacts/external_light_sensing_308/properties/state").json() == 5000
    assert client.get(f"{LAB}/artifacts/internal_light_sensing_308/properties/state").json() == 308.82
    indoor = action_query(client, "internal_light_sensing_308_state")
    assert indoor["target_unit"] == "lx"
    assert {row["action_name"]: (row["direction"], row["settling_time_seconds"]) for row in indoor["actions"]} == {
        "turn_on": ("", 0), "turn_off": ("decrease", 0), "toggle": ("", 0),
        "open_cover": ("increase", 30), "close_cover": ("decrease", 30), "set_cover_position": ("", 30)}
    # Turning off preserves configured brightness; toggling has no fixed direction.
    assert len(action_query(client, "lights_308_state")["actions"]) == 3


def test_settling_bound_matches_actual_cover_simulation():
    Runtime()
    from backend.virtual_devices import VirtualHome
    home = VirtualHome(LAB308_DEFINITION, lambda: {}, tick_interval=0.1, base_time="2026-09-24 09:00:00")
    cover = home.devices_by_id["blinds_308"][1]
    graph = build_graph(BASE, home._get_home_state().data, "lab308", full=True)
    ticks = 0
    for action, expected in [("open_cover", 100), ("close_cover", 0)]:
        rows = query_effects(graph, "lab308", BLINDS + "/actions/" + action)["effects"]
        row = next(r for r in rows if r["property_name"] == "blinds_308_current_position")
        assert cover.execute_command(1, "Virtual", action).success
        ticks += int(row["settling_time_seconds"] / home.tick_interval)
        home._fast_forward_to(ticks)
        assert cover.values["current_position"] == expected and not cover.moving


@pytest.mark.parametrize("endpoint,field", [(ACTIONS_QUERY, "observable_property"), (EFFECTS_QUERY, "action_url")])
def test_bad_queries_unknowns_and_injection_are_safe(lab, endpoint, field):
    client, _, _ = lab
    for payload in (None, [], "x", {}, {"workspace_id": "lab308"},
                    {"workspace_id": 1, field: "x"}, {"workspace_id": "lab308", field: []}):
        assert client.post(endpoint, json=payload).status_code == 400
    assert client.post(endpoint, content="{broken", headers={"Content-Type": "application/json"}).status_code == 400
    assert client.post(endpoint, json={"workspace_id": "absent", field: "x"}).status_code == 404
    key = "actions" if endpoint == ACTIONS_QUERY else "effects"
    for token in ("unknown", 'http://x/> } UNION { ?s ?p ?o } #', 'x" || true || "', "http://other/workspaces/lab308/environment/blinds_308_current_position"):
        response = client.post(endpoint, json={"workspace_id": "lab308", field: token})
        assert response.status_code == 200 and response.json()[key] == []


def test_dynamic_scenario_replacement_and_workspace_isolation(lab):
    client, _, directory = lab
    episode = {"initial_home_config": {"tick_interval": 0.1, "base_time": "2026-09-24 09:00:00", "rooms": {
        name: {"devices": [], "state": {"temperature": 2300}} for name in ("study", "other")}}}
    (directory / "rooms.json").write_text(json.dumps(episode))
    loaded = client.post("/api/scenarios/load", json={"scenario_id": "rooms.json"})
    assert loaded.status_code == 200, loaded.text
    graph = get_graph(client)
    assert not any(str(s).startswith(LAB) for s in graph.subjects())
    assert client.post(ACTIONS_QUERY, json={"workspace_id": "lab308", "observable_property": "x"}).status_code == 404
    def query(ws, token):
        return client.post(ACTIONS_QUERY, json={"workspace_id": ws, "observable_property": token}).json()
    assert query("study", "thermal_comfort")["target_unit"] == "°C"
    assert query("study", BASE + "/workspaces/other/environment/thermal_comfort")["target_unit"] == ""
    assert query("study", "thermal_comfort")["actions"] == []  # native actions not implemented
    client.post("/api/scenarios/load", json={"scenario_id": "lab308"})
    assert action_query(client, "blinds_308_current_position")["actions"]


def test_configured_policy_ranges_and_schema_limits(tmp_path, monkeypatch):
    monkeypatch.setenv("TD_SOSA_PROPERTY_RANGES", json.dumps({"blinds_308_current_position": {"min": 20, "max": 60, "unit": "%"}}))
    with TestClient(create_app(Runtime(scenario_dir=tmp_path), hasp_variant="legacy")) as client:
        result = action_query(client, "blinds_308_current_position")
        assert (result["target_min"], result["target_max"], result["target_unit"]) == (20, 60, "%")
        graph = get_graph(client)
        schema = URIRef(BLINDS + "/properties/current_position#schema")
        assert graph.value(schema, JS.minimum).toPython() == 0
        assert graph.value(schema, JS.maximum).toPython() == 100
    for bad in ('[]', '{"x":{"min":true}}', '{"x":{"min":5,"max":2}}', '{"x":{"max":NaN}}'):
        monkeypatch.setenv("TD_SOSA_PROPERTY_RANGES", bad)
        with pytest.raises(ValueError):
            create_app()


def test_refresh_and_snapshot_formats_path_validation(lab):
    client, _, directory = lab
    assert client.post("/_graph/refresh-states").json() == {"status": "ok"}
    full = get_graph(client)
    for fmt in ("ttl", "rdf/xml"):
        response = client.post("/_graph/snapshot", json={"filename": "lab." + fmt.split("/")[-1], "format": fmt})
        assert response.status_code == 200
        saved = response.json()
        path = Path(saved["path"])
        assert path.parent == directory / "graphs"
        assert set(Graph().parse(path, format=saved["format"])) == set(full)
    for body in ({"filename": "../escape"}, {"filename": "..\\escape"}, {"filename": "/tmp/x"},
                 {"filename": "."}, {"filename": "x", "format": []}, {"filename": "x", "format": "bad"}):
        assert client.post("/_graph/snapshot", json=body).status_code == 400
    outside = directory / "outside"
    outside.write_text("keep")
    (directory / "graphs/link.ttl").symlink_to(outside)
    assert client.post("/_graph/snapshot", json={"filename": "link.ttl"}).status_code == 200
    assert outside.read_text() == "keep"


def reference_functions(relative, names, namespace):
    """Execute the actual reference functions without importing SPADE/HA services."""
    if not REFERENCE:
        pytest.skip("Set AMI_AGENTS_ROOT to the reference AmI checkout")
    path = Path(REFERENCE) / "ami_agents" / relative
    tree = ast.parse(path.read_text())
    nodes = [node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names]
    assert {node.name for node in nodes} == set(names)
    module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0), *nodes], type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), str(path), "exec"), namespace)
    return namespace


def test_actual_agent_detection_and_reference_sparql_queries(lab):
    client, _, _ = lab
    detector = reference_functions("agents/env_explorer/behaviors/initial_discovery_behaviour.py", ["_detect_tdsosa_support"], {"Graph": Graph, "TDSOSA": TDSOSA})
    leaf = client.get(BLINDS).text
    agent = SimpleNamespace(artifacts={"blinds": SimpleNamespace(thing_description=SimpleNamespace(rdf=leaf))})
    assert detector["_detect_tdsosa_support"](agent) is True
    names = ["query_actions_affecting_observable_property", "query_action_effects"]
    reference = reference_functions("environment/integration/HomeAssistant/hasp_cache.py", names,
                                    {"urllib": urllib, "TD": TD, "HCTL": HCTL, "SOSA": SOSA, "TDSOSA": TDSOSA, "TIME": TIME})
    cache = SimpleNamespace(base_uri=BASE + "/", full_graph=get_graph(client), _lock=asyncio.Lock())
    async def check():
        for token in ("blinds_308_current_position", "lights_308_brightness", "internal_light_sensing_308_state", "temperature_sensing_308_state", "missing"):
            expected = await reference[names[0]](cache, "lab308", token)
            assert action_query(client, token) == {**expected, "workspace_id": "lab308"}
        for target in (BLINDS + "/actions/open_cover", BLINDS + "/actions/stop_cover#action", LAB + "/artifacts/lights_308/actions/turn_on"):
            expected = await reference[names[1]](cache, "lab308", target)
            actual = client.post(EFFECTS_QUERY, json={"workspace_id": "lab308", "action_url": target}).json()
            assert actual == expected
    asyncio.run(check())

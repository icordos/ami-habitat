"""Wire tests for the two upstream HASP discovery formats and local aliases."""
import hashlib
import hmac
import json
from datetime import datetime
from queue import Queue

import httpx
import pytest
from fastapi.testclient import TestClient
from rdflib import Graph, Literal, RDF, RDFS, URIRef

from backend.app import create_app
from backend.hasp import HCTL, HMAS, JS, TD
from backend.homeont import HOME, SAREF
from backend.runtime import Runtime
from backend.semantics import QUDT, SOSA, SSN, TDSOSA, UNIT

BASE = "http://testserver/workspaces/lab308"
LAMP = BASE + "/artifacts/lights_308"
BLINDS = BASE + "/artifacts/blinds_308"
SENSOR = BASE + "/artifacts/internal_light_sensing_308"
QUERY = "/_graph/query/actions-affecting-observable-property"
EFFECTS = "/_graph/query/action-effects"


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Runtime(scenario_dir=tmp_path), hasp_variant="latest")) as c:
        yield c


def graph(c, path, style="latest"):
    result = c.get(path, headers={"X-HASP-Variant": style})
    assert result.status_code == 200
    return Graph().parse(data=result.text, format="turtle")


def actions(c, name):
    return c.post(QUERY, json={"workspace_id": "lab308", "observable_property": name}).json()


@pytest.mark.parametrize("style", ["latest", "release-1.0"])
def test_blinds_resolve_as_specific_and_generic_cover(client, style):
    art = URIRef(BLINDS + "#artifact")
    for path in (BASE, BLINDS, "/_graph"):
        g = graph(client, path, style)
        assert set(g.subjects(RDF.type, HOME.Blinds)) == {art}
        assert (art, RDF.type, HOME.WindowCoveringController) in g
        assert (art, RDFS.label, Literal("Blinds")) in g
    for command in (SAREF.OpenCommand, SAREF.CloseCommand):
        assert any((action, RDF.type, command) in g for action in g.objects(art, TD.hasActionAffordance))


def test_room_observations_commands_and_effects(client):
    g = graph(client, "/_graph")
    room = URIRef(BASE + "#place")
    env = URIRef(BASE + "#environment")
    var = URIRef(BASE + "#illuminance")
    assert (room, RDF.type, HOME.StudyRoom) in g
    assert (room, HOME.hasEnvironment, env) in g
    assert set(g.objects(env, SSN.hasProperty)) == {
        var, URIRef(BASE + "#air_temperature"), URIRef(BASE + "#occupant_count")}
    assert set(g.objects(URIRef(BASE + "#outdoor_illuminance"), SSN.isPropertyOf)) == {
        URIRef(BASE + "#outdoor_environment")}
    assert (var, QUDT.unit, UNIT.LUX) in g
    assert (var, RDF.type, HOME.Illuminance) in g
    assert (var, SOSA.isObservedBy, URIRef(SENSOR + "#artifact")) in g
    assert (URIRef(LAMP + "#artifact"), RDF.type, HOME.ColorLight) in g
    assert (URIRef(LAMP + "#artifact"), HOME.isLocatedIn, room) in g
    assert not list(g.triples((None, TDSOSA.affordsProperty, None)))
    assert not list(g.triples((None, TDSOSA.settlingTime, None)))
    for artifact in g.subjects(RDF.type, HMAS.Artifact):
        leaf = graph(client, str(artifact).split("#")[0])
        assert set(leaf) <= set(g)
        for prop in leaf.objects(artifact, TD.hasPropertyAffordance):
            url = leaf.value(leaf.value(prop, TD.hasForm), HCTL.hasTarget)
            assert client.get(str(url)).status_code == 200
    query = actions(client, "illuminance")
    assert actions(client, "luminosity") == actions(client, str(var)) == query
    assert actions(client, "outdoor_luminosity")["actions"] == []
    assert {row["action_name"]: row["direction"] for row in query["actions"]} == {
        "light_turn_on": "increase", "light_turn_off": "decrease", "cover_open_cover": "increase",
        "cover_close_cover": "decrease", "cover_set_cover_position": ""}
    for row in query["actions"]:
        assert "settling_time_seconds" not in row
        effects = client.post(EFFECTS, json={"workspace_id": "lab308", "action_url": row["action_target"]}).json()
        effect, = effects["effects"]
        assert effect["property_name"] == "illuminance"
        assert effect["property_uri"] == str(var)
        assert effect["direction"] == row["direction"]
    action = URIRef(LAMP + "/actions/light_turn_on#action")
    assert (action, RDF.type, SAREF.OnCommand) in g
    assert (action, SAREF.actsUpon, URIRef(LAMP + "/properties/light_brightness#property")) in g
    assert (URIRef(BLINDS + "/actions/cover_set_cover_position#input-position"), JS.description,
            Literal("Percent open: 0 is fully closed, 100 is fully open.")) in g


def test_discovery_variants_drive_one_world(client):
    for style, name, suffix, field in (
        ("latest", "light_turn_on", "actions/light_turn_on", "light"),
        ("release-1.0", "LightTurnOn", "ha/light/turn_on", "lightState"),
        ("legacy", "turn_on", "actions/turn_on", "state"),
    ):
        g = graph(client, LAMP, style)
        art = URIRef(LAMP + "#artifact")
        a, = [a for a in g.objects(art, TD.hasActionAffordance) if str(g.value(a, TD.name)) == name]
        target = str(g.value(g.value(a, TD.hasForm), HCTL.hasTarget))
        assert target == LAMP + "/" + suffix
        assert client.post(target, json={"brightness": 255}).status_code == 200
        assert client.get(LAMP + "/properties/" + field).json() == "on"
        assert client.get(BASE + "/properties/luminosity").json() == 750
        assert client.get(SENSOR + "/properties/sensor").json() == 750
        assert client.post(LAMP + "/actions/turn_off").json()["attributes"]["state"] == "off"
    assert client.get(BASE + "/properties/outdoor_illuminance").json() == 5000
    assert client.get(BASE + "/properties/nonexistent").status_code == 404
    assert client.get(BASE + "/artifacts/light.lights_308/properties/light").json() == "off"
    assert client.get(SENSOR + "/properties/sensor_metadata").json()["unit_of_measurement"] == "lx"
    assert client.post(LAMP + "/ha/cover/turn_on").status_code == 404
    assert client.post(LAMP + "/actions/light_turn_on", json={"brightness": 257}).status_code == 400
    assert client.get(LAMP + "/properties/light").json() == "off"
    missing = client.post(LAMP + "/actions/cover_open_cover")
    assert missing.status_code == 404 and "light_turn_on" in missing.json()["detail"]["available"]
    assert client.get(LAMP + "/properties/light_turn_on").status_code == 404
    assert client.get("/_graph", headers={"X-HASP-Variant": "bad"}).status_code == 400
    clock = client.get("/_clock").json()
    assert clock["entity_id"] == "sensor.clock_308"
    assert datetime.fromisoformat(clock["iso"]).strftime("%Y-%m-%d %H:%M:%S") == clock["now"]


def test_profile_overrides_and_unobserved_variables(tmp_path):
    path = tmp_path / "home.yaml"
    path.write_text("""hasp:
  areas: [lab308]
  clock_entity: sensor.absent
semantic:
  areas:
    lab308: {location_class: 'homeont:Office'}
  ranges:
    illuminance: {min: 210, unit: lx}
  devices:
    lights_308:
      device_class: ['homeont:ColorLight', 'homeont:DimmableLight']
    blinds_308:
      device_class: 'homeont:Curtain'
      effects:
        - {class: 'homeont:Glare', services: [open_cover, close_cover]}
""")
    with TestClient(create_app(Runtime(scenario_dir=tmp_path), hasp_profile=path)) as c:
        assert c.get("/_clock").status_code == 404
        g = graph(c, BASE)
        assert (URIRef(BASE + "#place"), RDF.type, HOME.Office) in g
        assert (URIRef(LAMP + "#artifact"), RDF.type, HOME.DimmableLight) in g
        assert (URIRef(BLINDS + "#artifact"), RDF.type, HOME.Curtain) in g
        assert (None, RDF.type, HOME.Blinds) not in g
        glare = URIRef(BASE + "#glare")
        assert (glare, TD.isObservable, Literal(False)) in g and not g.value(glare, TD.hasForm)
        assert c.get(BASE + "/properties/glare").status_code == 404
        assert actions(c, "illuminance")["target_min"] == 210
        assert {row["action_name"] for row in actions(c, "glare")["actions"]} == {"cover_open_cover", "cover_close_cover"}


def test_native_cover_and_group(tmp_path):
    config = {"initial_home_config": {"tick_interval": 0.1, "base_time": "2026-09-24 09:00:00", "rooms": {
        "office": {"devices": [{"device_id": "shade", "device_type": "window_covering_controller", "attributes": {}}]},
        "meters": {"devices": [], "state": {"temperature": 2200}}}}}
    (tmp_path / "room.json").write_text(json.dumps(config))
    profile = tmp_path / "profile.yaml"
    profile.write_text("semantic: {areas: {meters: {group_class: 'homeont:DeviceGroup'}}}")
    with TestClient(create_app(Runtime(scenario_dir=tmp_path), hasp_profile=profile)) as c:
        response = c.post("/api/scenarios/load", json={"scenario_id": "room.json"})
        assert response.status_code == 200, response.text
        g = graph(c, "/workspaces/meters")
        assert (None, RDF.type, HOME.DeviceGroup) in g
        assert not list(g.triples((None, HOME.hasEnvironment, None)))
        assert c.get("/workspaces/meters/properties/air_temperature").status_code == 404
        shade = "/workspaces/office/artifacts/shade"
        assert (None, RDF.type, HOME.Blinds) not in graph(c, shade)
        assert c.post(shade + "/actions/cover_set_cover_position", json={"position": 30}).status_code == 200
        assert c.get(shade + "/properties/cover_target_position").json() == 30
        assert c.get(shade + "/properties/1.WindowCovering.TargetPositionLiftPercent100ths").json() == 7000


def test_native_climate_commands_report_real_simulator_values(client):
    scenario = {"initial_home_config": {"tick_interval": 0.1, "base_time": "2026-09-24 09:00:00",
        "rooms": {"office": {"devices": [{"device_id": "ac", "device_type": "air_conditioner",
            "attributes": {"1.Thermostat.OccupiedHeatingSetpoint": 1800,
                           "1.Thermostat.OccupiedCoolingSetpoint": 2500}}]}}}}
    (client.app.state.runtime.scenario_dir / "ac.json").write_text(json.dumps(scenario))
    result = client.post("/api/scenarios/load", json={"scenario_id": "ac.json"})
    assert result.status_code == 200, result.text
    ac = "/workspaces/office/artifacts/ac"
    assert client.post(ac + "/actions/climate_turn_on").status_code == 200
    for action, args in (("set_hvac_mode", {"hvac_mode": "cool"}), ("set_temperature", {"temperature": 22.5}),
                         ("set_percentage", {"percentage": 70})):
        result = client.post(ac + "/actions/climate_" + action, json=args)
        assert result.status_code == 200, result.text
    assert client.post(ac + "/actions/climate_set_hvac_mode", json={"hvac_mode": "fake"}).status_code == 400
    assert client.get(ac + "/properties/1.Thermostat.OccupiedCoolingSetpoint").json() == 2250
    assert client.get(ac + "/properties/climate_percentage").json() == 70
    snapshot = client.post(ac + "/actions/climate_get_state").json()
    assert snapshot["state"] == "cool" and snapshot["targetTemperature"] == 22.5
    assert client.post(ac + "/getThermostatState").json()["targetTemperature"] == 22.5
    g = graph(client, ac)
    assert (None, JS.enum, Literal("heat")) in g
    assert (URIRef("http://testserver" + ac + "#artifact"), SOSA.observes,
            URIRef("http://testserver/workspaces/office#air_temperature")) in g


def test_verified_notifications_and_scenario_scope(client, monkeypatch):
    events = Queue()
    callback = "http://localhost:9005/state?key=one"
    async def verify(self, url, **kwargs):
        assert url.params["key"] == "one"
        return httpx.Response(200, text=url.params["hub.challenge"], request=httpx.Request("GET", url))
    async def receive(self, url, *, content, headers):
        events.put((json.loads(content), headers, content))
        return httpx.Response(200, request=httpx.Request("POST", url))
    monkeypatch.setattr(httpx.AsyncClient, "get", verify)
    monkeypatch.setattr(httpx.AsyncClient, "post", receive)
    assert client.post(BASE + "/focus", json={"callbackUrl": "file:///tmp/invalid"}).status_code == 400
    assert client.post(BASE + "/focus", json={"callbackUrl": callback, "artifactName": "light.lights_308"}).status_code == 202
    form = {"hub.topic": SENSOR + "#artifact", "hub.callback": callback, "hub.mode": "subscribe",
            "hub.lease_seconds": "60", "hub.secret": "example"}
    assert client.post("/hub/", data=form).status_code == 202
    assert client.post(LAMP + "/actions/light_turn_on", json={"brightness_pct": 100}).status_code == 200
    sent = {event[0]["affordance"]: event for event in [events.get(timeout=2), events.get(timeout=2)]}
    assert sent["light"][0]["state"] == "on"
    sensor, headers, raw = sent["sensor"]
    assert sensor["topic"] == form["hub.topic"] and sensor["state"] == 750
    assert headers["X-Hub-Signature"] == "sha256=" + hmac.new(b"example", raw, hashlib.sha256).hexdigest()
    assert client.post("/hub/", json={**form, "hub.mode": "unsubscribe"}).status_code == 202
    assert client.post(LAMP + "/actions/turn_off").status_code == 200
    assert events.get(timeout=2)[0]["state"] == "off"
    assert client.post("/api/scenarios/load", json={"scenario_id": "lab308"}).status_code == 200
    assert client.post("/hub/", json={"mode": "unsubscribe", "topic": LAMP + "#artifact",
                                      "callback": callback}).status_code == 404
    assert events.empty()

"""End-to-end tests for the built-in BEIA Living Lab scenario."""
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from rdflib import Graph, Literal, RDF, URIRef

from backend.app import create_app
from backend.hasp import HCTL, HMAS, JS, TD
from backend.homeont import HOME
from backend.runtime import Runtime
from backend.semantics import SOSA, SSN, TDSOSA

BASE = "http://testserver"
QUERY = "/_graph/query/actions-affecting-observable-property"
EFFECTS = "/_graph/query/action-effects"


@pytest.fixture
def beia(tmp_path):
    runtime = Runtime(scenario_dir=tmp_path)
    with TestClient(create_app(runtime, hasp_variant="latest")) as client:
        loaded = client.post("/api/scenarios/load", json={"scenario_id": "beia"})
        assert loaded.status_code == 200, loaded.text
        yield client, runtime


def graph(client, path="/_graph"):
    response = client.get(path)
    assert response.status_code == 200, response.text
    return Graph().parse(data=response.text, format="turtle")


def test_beia_areas_devices_and_clock(beia):
    client, runtime = beia
    state = client.get("/api/state").json()
    assert state["scenario_id"] == "beia"
    assert set(state["rooms"]) == {"peroni_22", "garaj", "telemetrie", "invertoare", "solaredge"}

    by_room = {rid: {d["device_id"] for d in room["devices"]} for rid, room in state["rooms"].items()}
    assert by_room["garaj"] == {
        "blue_air_garage", "lg_garaj_hvac", "actuator_geam_2",
        "weather_station_70_ee_50_2e_da_88", "optix_lg", "priza_inteligenta_fibaro",
        "broadlink_rm4_pro_garaj", "rfbridge433", "homematic_ccu3",
        "camera_termica_1", "camera_termica_2", "televizor_samsung_qe75q800tatxxh",
    }
    assert by_room["peroni_22"] == {
        "deschidere_inchidere_geam_telecontact",
        "flood_sensor_1", "flood_sensor_2", "flood_sensor_3", "flood_sensor_4", "flood_sensor_6",
    }
    assert by_room["telemetrie"] == {"smart_plug_0001dbe9a623ca"}
    assert by_room["invertoare"] == {"solarassistant_effekta"}
    assert by_room["solaredge"] == {"solaredge_i4", "solaredge_i4_m1"}
    assert len(runtime.home.devices_by_id) == 22

    # Exact devices: no synthetic __presence or realhome_sensor artifacts added.
    assert client.get("/workspaces/garaj/artifacts/__presence").status_code == 404
    assert client.get("/workspaces/garaj/artifacts/garaj_temperature_sensor").status_code == 404

    clock = client.get("/_clock").json()
    assert clock["entity_id"] == "sensor.sim_time"
    assert datetime.fromisoformat(clock["iso"]).strftime("%Y-%m-%d %H:%M:%S") == clock["now"]


def test_beia_yaml_homeont_semantics_and_ranges(beia):
    client, _ = beia
    g = graph(client, "/_graph")

    # Rooms vs DeviceGroups from beia.yaml
    assert (URIRef(BASE + "/workspaces/peroni_22#place"), RDF.type, HOME.Kitchen) in g
    assert (URIRef(BASE + "/workspaces/garaj#place"), RDF.type, HOME.Garage) in g
    for group_id in ("telemetrie", "invertoare", "solaredge"):
        group_node = URIRef(f"{BASE}/workspaces/{group_id}#group")
        assert (group_node, RDF.type, HOME.DeviceGroup) in g
        assert (URIRef(f"{BASE}/workspaces/{group_id}#environment"), None, None) not in g
        assert client.get(f"/workspaces/{group_id}/properties/air_temperature").status_code == 404

    # 2-in-1 Blue Air Garage
    blueair = URIRef(BASE + "/workspaces/garaj/artifacts/blue_air_garage#artifact")
    assert (blueair, RDF.type, HOME.AirPurifier) in g
    assert (blueair, RDF.type, HOME.Dehumidifier) in g
    assert (URIRef(BASE + "/workspaces/garaj/artifacts/blue_air_garage/properties/fan#property"), RDF.type, HOME.AirPurifierOnOff) in g
    assert (URIRef(BASE + "/workspaces/garaj/artifacts/blue_air_garage/properties/fan_percentage#property"), RDF.type, HOME.AirPurifierFanSpeed) in g

    # TV, Broadlink, RFBridge, CCU3, Thermal cameras, Weather station
    tv = URIRef(BASE + "/workspaces/garaj/artifacts/televizor_samsung_qe75q800tatxxh#artifact")
    assert (tv, RDF.type, HOME.Tv) in g
    assert (URIRef(BASE + "/workspaces/garaj/artifacts/televizor_samsung_qe75q800tatxxh/properties/switch#property"), RDF.type, HOME.TvOnOff) in g

    broadlink = URIRef(BASE + "/workspaces/garaj/artifacts/broadlink_rm4_pro_garaj#artifact")
    assert (broadlink, RDF.type, HOME.InfraredBlaster) in g
    bl_action = URIRef(BASE + "/workspaces/garaj/artifacts/broadlink_rm4_pro_garaj/actions/send_command_set_value#action")
    assert (bl_action, RDF.type, HOME.SendCodeCommand) in g
    assert client.post(EFFECTS, json={"workspace_id": "garaj", "action_url": str(bl_action)}).json()["effects"] == []

    rfbridge = URIRef(BASE + "/workspaces/garaj/artifacts/rfbridge433#artifact")
    assert (rfbridge, RDF.type, HOME.RadioBridge) in g
    rf_action = URIRef(BASE + "/workspaces/garaj/artifacts/rfbridge433/actions/send_code_set_value#action")
    assert (rf_action, RDF.type, HOME.SendCodeCommand) in g

    assert (URIRef(BASE + "/workspaces/garaj/artifacts/homematic_ccu3#artifact"), RDF.type, HOME.HomeAutomationHub) in g
    assert (URIRef(BASE + "/workspaces/garaj/artifacts/weather_station_70_ee_50_2e_da_88#artifact"), RDF.type, HOME.WeatherStation) in g

    # Thermal cameras measure surface temperature, NOT garage air_temperature
    garaj_air = URIRef(BASE + "/workspaces/garaj#air_temperature")
    for idx in (1, 2):
        cam = URIRef(f"{BASE}/workspaces/garaj/artifacts/camera_termica_{idx}#artifact")
        assert (cam, RDF.type, HOME.ThermalCamera) in g
        assert (cam, SOSA.observes, garaj_air) not in g
        assert (URIRef(f"{BASE}/workspaces/garaj/artifacts/camera_termica_{idx}/properties/max_temperature#property"),
                RDF.type, HOME.SurfaceTemperatureMax) in g

    # Air temperature is observed by Weather station, OPTIX LG, and LG Garaj HVAC
    observers = set(g.objects(garaj_air, SOSA.isObservedBy))
    assert observers == {
        URIRef(BASE + "/workspaces/garaj/artifacts/weather_station_70_ee_50_2e_da_88#artifact"),
        URIRef(BASE + "/workspaces/garaj/artifacts/optix_lg#artifact"),
        URIRef(BASE + "/workspaces/garaj/artifacts/lg_garaj_hvac#artifact"),
    }

    # SolarEdge & Effekta device classes, property classes, and GridPower description
    assert (URIRef(BASE + "/workspaces/invertoare/artifacts/solarassistant_effekta#artifact"), RDF.type, HOME.HybridInverter) in g
    assert (URIRef(BASE + "/workspaces/invertoare/artifacts/solarassistant_effekta/properties/pv_power#property"), RDF.type, HOME.PhotovoltaicPower) in g
    assert (URIRef(BASE + "/workspaces/solaredge/artifacts/solaredge_i4#artifact"), RDF.type, HOME.SolarInverter) in g
    assert (URIRef(BASE + "/workspaces/solaredge/artifacts/solaredge_i4_m1#artifact"), RDF.type, HOME.EnergyMeter) in g
    assert (URIRef(BASE + "/workspaces/solaredge/artifacts/solaredge_i4_m1/properties/ac_power#property"), RDF.type, HOME.GridPower) in g
    assert (URIRef(BASE + "/workspaces/solaredge/artifacts/solaredge_i4_m1/properties/ac_power#schema"), JS.description,
            Literal("positive: exported to the grid; negative: imported from it")) in g
    assert (URIRef(BASE + "/workspaces/solaredge/artifacts/solaredge_i4_m1/properties/exported_kwh#property"), RDF.type, HOME.EnergyExported) in g

    # Comfort ranges from beia.yaml
    temp_query = client.post(QUERY, json={"workspace_id": "garaj", "observable_property": "air_temperature"}).json()
    assert (temp_query["target_min"], temp_query["target_max"], temp_query["target_unit"]) == (16.0, 26.0, "degC")
    assert any(row["action_name"] == "climate_set_hvac_mode" for row in temp_query["actions"])

    pm25_query = client.post(QUERY, json={"workspace_id": "garaj", "observable_property": "pm25_mass_concentration"}).json()
    assert pm25_query["target_max"] == 25.0
    assert pm25_query["target_unit"] == "μg/m³"
    assert {"fan_turn_on", "fan_set_percentage", "fan_set_preset_mode"} <= {row["action_name"] for row in pm25_query["actions"]}

    co2_query = client.post(QUERY, json={"workspace_id": "garaj", "observable_property": "carbon_dioxide_concentration"}).json()
    assert co2_query["target_max"] == 1000.0
    assert co2_query["target_unit"] == "ppm"

    # Every advertised property read form in the graph must return HTTP 200.
    for artifact in g.subjects(RDF.type, HMAS.Artifact):
        leaf = graph(client, str(artifact).split("#")[0])
        assert set(leaf) <= set(g)
        for prop in leaf.objects(artifact, TD.hasPropertyAffordance):
            target = leaf.value(leaf.value(prop, TD.hasForm), HCTL.hasTarget)
            assert client.get(str(target)).status_code == 200, str(target)


def test_beia_actions_and_coupled_physics(beia):
    client, runtime = beia
    home = runtime.home

    # 1. Noon in Bucharest -> SolarEdge producing and exporting over 1.5 kW base load.
    assert client.get("/workspaces/solaredge/artifacts/solaredge_i4/properties/status").json() == "Producing"
    initial_export = client.get("/workspaces/solaredge/artifacts/solaredge_i4_m1/properties/ac_power").json()
    assert initial_export > 0

    # 2. Turning on LG Garaj HVAC in cool mode (16 C) energizes Fibaro plug and lowers grid export.
    res = client.post("/workspaces/garaj/artifacts/lg_garaj_hvac/actions/climate_set_hvac_mode", json={"hvac_mode": "cool"})
    assert res.status_code == 200
    assert client.post("/workspaces/garaj/artifacts/lg_garaj_hvac/actions/climate_set_temperature", json={"temperature": 16}).status_code == 200
    assert client.get("/workspaces/garaj/artifacts/priza_inteligenta_fibaro/properties/switch").json() == "on"
    assert client.get("/workspaces/garaj/artifacts/priza_inteligenta_fibaro/properties/power").json() > 300
    assert client.get("/workspaces/solaredge/artifacts/solaredge_i4_m1/properties/ac_power").json() < initial_export

    # 3. Broadlink RF commands control Actuator geam 2; IR commands control LG HVAC while plug is on.
    assert client.post("/workspaces/garaj/artifacts/broadlink_rm4_pro_garaj/actions/send_command_set_value",
                       json={"value": "window2_open"}).status_code == 200
    assert client.get("/workspaces/garaj/artifacts/actuator_geam_2/properties/target_position").json() == 100
    assert client.post("/workspaces/garaj/artifacts/broadlink_rm4_pro_garaj/actions/send_command_set_value",
                       json={"value": "lg_temp_21"}).status_code == 200
    assert client.get("/workspaces/garaj/artifacts/lg_garaj_hvac/properties/climate_temperature").json() == 21.0

    # 4. Blue Air purifier cleans PM2.5 while window finishes opening (20s travel).
    assert client.post("/workspaces/garaj/artifacts/blue_air_garage/actions/fan_set_percentage", json={"percentage": 100}).status_code == 200
    pm25_before = client.get("/workspaces/garaj/artifacts/blue_air_garage/properties/pm25").json()
    home.stop_simulation()
    home._fast_forward_to(home.current_tick + 300)  # +30 simulated seconds (finishes 20s window travel)
    home.start_simulation()
    assert client.get("/workspaces/garaj/artifacts/actuator_geam_2/properties/cover").json() == "open"
    assert client.get("/workspaces/garaj/artifacts/blue_air_garage/properties/pm25").json() < pm25_before

    # Closing the window and enabling the dehumidifier lowers garage humidity.
    assert client.post("/workspaces/garaj/artifacts/actuator_geam_2/actions/cover_close_cover", json={}).status_code == 200
    assert client.post("/workspaces/garaj/artifacts/blue_air_garage/actions/dehumidifier_turn_on", json={}).status_code == 200
    home.stop_simulation()
    home._fast_forward_to(home.current_tick + 250)  # finish closing window
    humidity_closed = home.world["h_in"]
    home._fast_forward_to(home.current_tick + 600)  # +60 simulated seconds with window closed
    home.start_simulation()
    assert client.get("/workspaces/garaj/artifacts/actuator_geam_2/properties/cover").json() == "closed"
    assert client.get("/workspaces/garaj/artifacts/weather_station_70_ee_50_2e_da_88/properties/humidity").json() < humidity_closed

    # 5. Resident presence in Garaj drives OPTIX LG motion sensor.
    revision = client.get("/api/state").json()["revision"]
    assert client.get("/workspaces/garaj/artifacts/optix_lg/properties/motion").json() == "off"
    assert client.post("/api/character/presence", json={"actor_id": "resident", "room_id": "garaj", "revision": revision}).status_code == 200
    assert client.get("/workspaces/garaj/artifacts/optix_lg/properties/motion").json() == "on"

    # 6. Effekta priority selection & input validation.
    assert client.post("/workspaces/invertoare/artifacts/solarassistant_effekta/actions/output_source_priority_select_option",
                       json={"option": "Utility/Solar/Battery"}).status_code == 200
    assert client.get("/workspaces/invertoare/artifacts/solarassistant_effekta/properties/device_mode").json() == "Grid"
    assert client.post("/workspaces/garaj/artifacts/blue_air_garage/actions/fan_set_percentage",
                       json={"percentage": 150}).status_code == 422
    assert client.post("/workspaces/garaj/artifacts/lg_garaj_hvac/actions/climate_set_hvac_mode",
                       json={"hvac_mode": "invalid"}).status_code == 422


def test_switching_between_beia_and_lab308_resets_scenario_semantics(beia):
    client, _ = beia
    assert client.post("/api/scenarios/load", json={"scenario_id": "lab308"}).status_code == 200
    assert client.get("/workspaces/garaj").status_code == 404
    g = graph(client, "/workspaces/lab308")
    assert (URIRef(BASE + "/workspaces/lab308#place"), RDF.type, HOME.StudyRoom) in g
    assert (URIRef(BASE + "/workspaces/lab308#air_temperature"), TDSOSA.targetMaxValue, None) not in g


def test_beia_yaml_loads_as_external_hasp_profile(tmp_path):
    from backend.scenarios import BEIA_PROFILE_YAML
    profile = tmp_path / "beia.yaml"
    profile.write_text(BEIA_PROFILE_YAML, encoding="utf-8")
    with TestClient(create_app(Runtime(scenario_dir=tmp_path), hasp_variant="latest", hasp_profile=profile)) as c:
        assert c.post("/api/scenarios/load", json={"scenario_id": "beia"}).status_code == 200
        g = graph(c, "/workspaces")
        workspaces = {str(ws).split("#")[0].rsplit("/", 1)[-1] for ws in g.subjects(RDF.type, HMAS.Workspace)}
        assert workspaces == {"peroni_22", "garaj", "telemetrie", "invertoare", "solaredge"}
        assert c.get("/_clock").json()["entity_id"] == "sensor.sim_time"


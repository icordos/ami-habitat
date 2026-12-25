"""End-to-end tests for the built-in BEIA Living Lab scenario."""
from datetime import datetime
import time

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
    assert client.post("/api/beia/sim", json={"outdoor_humidity": 50}).status_code == 200
    assert client.post("/workspaces/garaj/artifacts/actuator_geam_2/actions/cover_close_cover", json={}).status_code == 200
    assert client.post("/workspaces/garaj/artifacts/blue_air_garage/actions/dehumidifier_set_humidity",
                       json={"humidity": 35}).status_code == 200
    assert client.post("/workspaces/garaj/artifacts/blue_air_garage/actions/dehumidifier_turn_on", json={}).status_code == 200
    home.stop_simulation()
    home._fast_forward_to(home.current_tick + 250)  # finish closing window
    humidity_closed = home.world["h_in"]
    home._fast_forward_to(home.current_tick + 600)  # +60 real seconds (= 10 sim min at 10x) with window closed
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


@pytest.mark.parametrize("target,expected", [(30, 30), (40, 40), (50, 45), (80, 45)])
def test_beia_dehumidifier_respects_target(beia, target, expected):
    from backend.beia_lab import BeiaHome

    home = BeiaHome(lambda: {})
    home.apply_sim_controls({"speed": 60, "outdoor_humidity": 45})
    home.apply_device_action("blue_air_garage", "dehumidifier_set_humidity", {"humidity": target})
    home.apply_device_action("blue_air_garage", "dehumidifier_turn_on", {})
    for _ in range(60):
        home.step_physics(1.0)
    assert home.world["h_in"] == pytest.approx(expected)

    # Raising the setpoint must allow natural humidity exchange to resume.
    home.apply_device_action("blue_air_garage", "dehumidifier_set_humidity", {"humidity": 80})
    home.apply_sim_controls({"outdoor_humidity": 90})
    home.step_physics(1.0)
    assert expected < home.world["h_in"] < expected + 1


def test_beia_presence_expires_without_polling(beia):
    _, runtime = beia
    home = runtime.home
    home.stop_simulation()
    now = 100.0
    runtime._clock = lambda: now
    runtime.update_presence("alice", "garaj", runtime.revision)
    now += 1
    runtime.update_presence("bob", "garaj", runtime.revision)

    # Alice's lease expires first. No snapshots or presence reports during these ticks.
    now += runtime.PRESENCE_LEASE_SECONDS - 1
    initial = home.world["co2"]
    home.step_physics(1.0)
    occupied = home.world["co2"]
    assert occupied > initial
    assert home.device_attributes("optix_lg")["motion"] == "on"

    now += 1
    home.step_physics(1.0)
    assert home.world["co2"] < occupied
    assert home.device_attributes("optix_lg")["motion"] == "off"

    home.apply_sim_controls({"occupancy": True})
    before = home.world["co2"]
    home.step_physics(1.0)
    assert home.world["co2"] > before
    assert home.device_attributes("optix_lg")["motion"] == "on"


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


def test_beia_time_evolving_diurnal_physics_and_sim_controls(beia):
    client, runtime = beia
    home = runtime.home

    # 1. Inspect initial simulator state & oracles at noon.
    sim = client.get("/api/beia/sim").json()
    assert sim["running"] is True and sim["auto_weather"] is True
    assert sim["sun_elevation"] > 30.0
    noon_lux = client.get("/workspaces/garaj/artifacts/optix_lg/properties/illuminance").json()
    noon_ac = client.get("/workspaces/solaredge/artifacts/solaredge_i4/properties/ac_power").json()
    assert noon_lux > 200 and noon_ac > 1500

    # 2. Jump clock to night (23:00): sun below horizon, SolarEdge sleeps, grid imports, lux drops.
    night = client.post("/api/beia/sim", json={"number.sim_clock_hour": 23.0}).json()
    assert night["sun_elevation"] < -2.0
    assert client.get("/workspaces/solaredge/artifacts/solaredge_i4/properties/status").json() == "Sleeping"
    assert client.get("/workspaces/solaredge/artifacts/solaredge_i4/properties/ac_power").json() == 0
    assert client.get("/workspaces/solaredge/artifacts/solaredge_i4_m1/properties/ac_power").json() < 0
    assert client.get("/workspaces/garaj/artifacts/optix_lg/properties/illuminance").json() < noon_lux

    # 3. Accelerated clock (60x) rolls across midnight and evolves diurnal weather/indoor values.
    assert client.post("/api/beia/sim", json={"speed": 60.0}).status_code == 200
    t0 = datetime.fromisoformat(client.get("/_clock").json()["iso"])
    home.stop_simulation()
    # 120 real seconds at 60x = 120 simulated minutes (2 hours -> 01:00 next day).
    home._fast_forward_to(home.current_tick + 1200)
    home.start_simulation()
    t1 = datetime.fromisoformat(client.get("/_clock").json()["iso"])
    assert (t1 - t0).total_seconds() == pytest.approx(7200.0, abs=15.0)
    assert t1.date() > t0.date()

    # 4. Pausing freezes simulated time and physics.
    assert client.post("/api/beia/sim", json={"running": False}).status_code == 200
    frozen_time = client.get("/_clock").json()["iso"]
    home.stop_simulation()
    home._fast_forward_to(home.current_tick + 100)
    home.start_simulation()
    assert client.get("/_clock").json()["iso"] == frozen_time

    # 5. HA-style stimulus controls: manual outdoor overrides, flood sensor, RF injection, SA offline freeze.
    assert client.post("/api/beia/sim", json={
        "running": True,
        "number.sim_outdoor_temperature": 40.0,
        "number.sim_outdoor_pm25": 120.0,
        "switch.sim_flood1": True,
        "text.sim_inject_rf_code": "RF_TEST_99",
        "switch.sim_sa_online": False,
    }).status_code == 200
    assert client.get("/workspaces/peroni_22/artifacts/flood_sensor_1/properties/flood").json() == "on"
    assert client.get("/workspaces/garaj/artifacts/rfbridge433/properties/last_code_received").json() == "RF_TEST_99"
    effekta_frozen_soc = client.get("/workspaces/invertoare/artifacts/solarassistant_effekta/properties/battery_state_of_charge").json()

    assert client.post("/workspaces/garaj/artifacts/actuator_geam_2/actions/cover_open_cover", json={}).status_code == 200
    t_before = client.get("/workspaces/garaj/artifacts/weather_station_70_ee_50_2e_da_88/properties/temperature").json()
    home.stop_simulation()
    home._fast_forward_to(home.current_tick + 300)
    home.start_simulation()
    assert client.get("/workspaces/garaj/artifacts/weather_station_70_ee_50_2e_da_88/properties/temperature").json() > t_before
    # Effekta telemetry stayed frozen while sa_online was False.
    assert client.get("/workspaces/invertoare/artifacts/solarassistant_effekta/properties/battery_state_of_charge").json() == effekta_frozen_soc
    # Manual outdoor temperature override was preserved even while auto_weather remained enabled.
    assert client.get("/api/beia/sim").json()["outdoor_temperature"] == 40.0

    # 6. Validation errors & reset, plus 404 when switching away from BEIA.
    assert client.post("/api/beia/sim", json={"unknown_control": 1}).status_code == 422
    assert client.post("/api/beia/sim", json={"speed": 9999}).status_code == 422
    reset_sim = client.post("/api/beia/sim", json={"reset": True}).json()
    assert reset_sim["manual_overrides"] == [] and reset_sim["flood1"] is False
    assert client.post("/api/scenarios/load", json={"scenario_id": "lab308"}).status_code == 200
    assert client.get("/api/beia/sim").status_code == 404


OUTDOOR_STEP_LIMITS = {
    # Largest plausible change per simulated minute.
    "cloud": 0.3, "t_out": 0.08, "h_out": 0.25, "pm25_out": 0.3, "pressure": 0.05,
    "base_load": 10.0, "effekta_load": 4.0, "illuminance": 25.0, "sun_el": 0.3,
}


@pytest.mark.parametrize("start, days", [
    ("2026-09-24 12:00:00", 2),   # default scenario start, two midnights
    ("2026-12-31 00:00:00", 2),   # New Year
    ("2027-03-27 12:00:00", 1),   # spring DST change
    ("2026-10-24 12:00:00", 1),   # autumn DST change
])
def test_beia_environment_has_no_jumps(beia, start, days):
    from backend.beia_lab import BeiaHome

    home = BeiaHome(lambda: {}, base_time=start)
    home.apply_sim_controls({"speed": 60})
    previous = dict(home.world)
    for _ in range(days * 1440):
        home.step_physics(1.0)  # one simulated minute
        world = home.world
        for key, limit in OUTDOOR_STEP_LIMITS.items():
            step = abs(world[key] - previous[key])
            assert step <= limit, f"{key} jumped by {step:.3f} at {home.sim_moment()}"
        previous = dict(world)


def test_beia_light_is_monotonic_through_dawn_and_dusk(beia):
    from backend.beia_lab import BeiaHome

    home = BeiaHome(lambda: {})
    home.apply_sim_controls({"speed": 60, "cloud_cover": 20})
    for start, sign in ((6.0, 1), (18.0, -1)):
        home.apply_sim_controls({"clock_hour": start})
        readings = [home.world["illuminance"]]
        for _ in range(120):
            home.step_physics(1.0)
            readings.append(home.world["illuminance"])
        assert all(sign * (b - a) >= 0 for a, b in zip(readings, readings[1:]))
        assert abs(readings[-1] - readings[0]) > 50


def test_beia_seasons(beia):
    from backend.beia_lab import BeiaHome

    january, july = (BeiaHome(lambda: {}, base_time=f"2027-{month}-15 15:00:00").world for month in ("01", "07"))
    assert january["t_out"] < 8 and 28 < july["t_out"] < 38
    assert january["h_out"] > july["h_out"]


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="needs POSIX time zones")
@pytest.mark.parametrize("zone", ["UTC", "America/Los_Angeles", "Asia/Tokyo"])
def test_beia_clock_ignores_host_time_zone(tmp_path, monkeypatch, zone):
    monkeypatch.setenv("TZ", zone)
    time.tzset()
    try:
        runtime = Runtime(scenario_dir=tmp_path)
        with TestClient(create_app(runtime, hasp_variant="latest")) as client:
            assert client.post("/api/scenarios/load", json={"scenario_id": "beia"}).status_code == 200
            assert client.get("/_clock").json()["iso"].startswith("2026-09-24T12:0")
            assert client.get("/_clock").json()["iso"].endswith("+03:00")
            assert client.get("/api/beia/sim").json()["sun_elevation"] == pytest.approx(43.0, abs=0.5)
            winter = runtime.home
            winter.sim_epoch += 90 * 86400
            assert client.post("/api/beia/sim", json={"clock_hour": 9}).json()["sim_time"].endswith("+02:00")
    finally:
        monkeypatch.undo()
        time.tzset()


def test_beia_rejected_controls_change_nothing_and_reset_is_boolean(beia):
    client, _ = beia
    post = lambda payload: client.post("/api/beia/sim", json=payload)
    assert post({"speed": 60, "flood1": True, "outdoor_temperature": 30}).json()["manual_overrides"] == ["outdoor_temperature"]
    for bad in ({"speed": 99, "cloud_cover": 999}, {"flood1": False, "inject_rf_code": ""}, {"reset": "maybe"}):
        assert post(bad).status_code == 422
    kept = post({"reset": "off"}).json()
    assert kept["speed"] == 60 and kept["flood1"] is True and kept["manual_overrides"] == ["outdoor_temperature"]
    assert post({"reset": "on"}).json()["flood1"] is False

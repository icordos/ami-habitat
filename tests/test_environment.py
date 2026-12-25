"""The shared clock, weather and controls, on Lab 308 and ordinary SimuHome episodes."""
from datetime import datetime
import json
import time

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.runtime import Runtime

EPISODE = {
    "query": "Test home",
    "initial_home_config": {
        "tick_interval": 0.1,
        "base_time": "2025-08-23 12:00:00",
        "rooms": {
            "living_room": {
                "state": {"temperature": 2500, "humidity": 5000, "illuminance": 800, "pm10": 40},
                "devices": [
                    {"device_id": "lamp", "device_type": "on_off_light", "attributes": {"1.OnOff.OnOff": False}},
                ],
            },
            "empty_room": {"state": {"temperature": 2200, "humidity": 4000, "illuminance": 100, "pm10": 10}, "devices": []},
        },
    },
}


@pytest.fixture
def api(tmp_path):
    (tmp_path / "episode.json").write_text(json.dumps(EPISODE))
    runtime = Runtime(scenario_dir=tmp_path)
    with TestClient(create_app(runtime)) as client:
        client.runtime = runtime
        yield client


def load(api, scenario_id):
    response = api.post("/api/scenarios/load", json={"scenario_id": scenario_id})
    assert response.status_code == 200, response.text
    return response.json()


def control(api, **values):
    response = api.post("/api/environment", json=values)
    assert response.status_code == 200, response.text
    return response.json()


def advance(api, seconds):
    """Advance simulated time exactly, without waiting for it."""
    home = api.runtime.home
    home.stop_simulation()
    assert home._fast_forward_to(home.current_tick + round(seconds / home.tick_interval)).success
    home.start_simulation()


def room(api, name="living_room"):
    return api.get("/api/state").json()["rooms"][name]["state"]


def lab_sensor(api, name):
    return api.get(f"/workspaces/lab308/artifacts/{name}/properties/state", headers={"X-HASP-Variant": "legacy"}).json()


@pytest.mark.parametrize("scenario_id", ["lab308", "beia", "episode.json"])
def test_every_scenario_has_the_same_core_controls(api, scenario_id):
    snapshot = load(api, scenario_id)
    core = {"speed", "running", "auto_weather", "manual_overrides", "clock_hour", "sim_time", "sun_elevation",
            "cloud_cover", "outdoor_temperature", "outdoor_humidity", "outdoor_pm25"}
    assert core <= set(snapshot["simulator"]) and core <= set(api.get("/api/environment").json())

    moved = control(api, running=False, clock_hour=14.5, outdoor_temperature=31, speed=60)
    assert datetime.fromisoformat(moved["sim_time"]).strftime("%H:%M:%S") == "14:30:00"
    assert moved["outdoor_temperature"] == 31 and moved["manual_overrides"] == ["outdoor_temperature"]
    assert moved["speed"] == 60
    time.sleep(0.3)
    state = api.get("/api/state").json()
    assert state["current_time"].endswith("14:30:00")  # paused, and shared by every view
    assert api.get("/_clock").json()["now"] == state["current_time"]

    for bad in ({"speed": 2, "cloud_cover": 999}, {"unknown": 1}, {"reset": "maybe"}, {"outdoor_temperature": True}):
        assert api.post("/api/environment", json=bad).status_code == 422
    assert api.get("/api/environment").json() == moved

    reset = control(api, reset=True)
    assert reset["running"] is True and reset["manual_overrides"] == []
    assert reset["sim_time"][:16] == snapshot["simulator"]["sim_time"][:16]
    assert api.get("/api/beia/sim").status_code == (200 if scenario_id == "beia" else 404)


def test_episode_starts_exactly_as_authored_and_follows_outdoors(api):
    load(api, "episode.json")
    start = room(api)
    assert start["temperature"] == pytest.approx(2500, abs=1) and start["humidity"] == pytest.approx(5000, abs=1)
    assert start["illuminance"] == pytest.approx(800, abs=2) and start["pm10"] == pytest.approx(40, abs=0.5)

    control(api, outdoor_temperature=45, outdoor_humidity=95, outdoor_pm25=200)
    advance(api, 3 * 3600)
    warm = room(api)
    assert warm["temperature"] > 2650 and warm["humidity"] > 6000 and warm["pm10"] > 100
    assert room(api, "empty_room")["temperature"] > 2350

    control(api, reset=True)
    assert room(api)["temperature"] == pytest.approx(2500, abs=1)
    assert room(api)["pm10"] == pytest.approx(40, abs=0.5)


def test_daylight_and_lamps_add_up_at_night(api):
    load(api, "episode.json")
    control(api, running=False, clock_hour=0)
    assert room(api)["illuminance"] < 5
    control(api, running=True)
    response = api.post("/workspaces/living_room/artifacts/lamp/actions/turn_on", json={})
    assert response.status_code == 200, response.text
    advance(api, 5)
    assert room(api)["illuminance"] == pytest.approx(500, abs=5)


def test_auto_weather_off_keeps_an_episode_static(api):
    load(api, "episode.json")
    control(api, auto_weather=False)
    before = room(api)
    advance(api, 6 * 3600)
    after = room(api)
    assert after["temperature"] == pytest.approx(before["temperature"], abs=1)
    assert after["humidity"] == pytest.approx(before["humidity"], abs=1)


def test_speed_accelerates_clock_and_devices_together(api):
    load(api, "lab308")
    control(api, speed=60)
    assert api.post("/workspaces/lab308/artifacts/blinds_308/actions/open_cover", json={}).status_code == 200
    began, start = time.monotonic(), datetime.fromisoformat(api.get("/_clock").json()["iso"])
    time.sleep(1.5)
    end, elapsed = datetime.fromisoformat(api.get("/_clock").json()["iso"]), time.monotonic() - began
    # Generous lower bound: a loaded machine may slow the clock, never rush it.
    assert 20 * elapsed < (end - start).total_seconds() < 66 * elapsed + 12
    assert api.get("/workspaces/lab308/artifacts/blinds_308/properties/state").json() == "open"


def test_lab_sensors_follow_the_day(api):
    load(api, "lab308")
    assert lab_sensor(api, "external_light_sensing_308") == 5000
    assert lab_sensor(api, "internal_light_sensing_308") == 250
    assert lab_sensor(api, "temperature_sensing_308") == 22
    control(api, running=False, clock_hour=13)
    assert lab_sensor(api, "external_light_sensing_308") > 7000
    assert lab_sensor(api, "internal_light_sensing_308") > 350
    assert lab_sensor(api, "temperature_sensing_308") > 23
    control(api, clock_hour=1)
    assert lab_sensor(api, "external_light_sensing_308") < 5
    assert lab_sensor(api, "temperature_sensing_308") < 21


def test_rooms_change_smoothly_across_midnight(api):
    load(api, "episode.json")
    control(api, clock_hour=23.5)
    home = api.runtime.home
    home.stop_simulation()
    previous = None
    for _ in range(60):  # one simulated minute at a time
        assert home._fast_forward_to(home.current_tick + 600).success
        values = {(r, k): agg.baseline_value for r, aggs in home.aggregators_by_room.items() for k, agg in aggs.items()}
        if previous:
            assert max(abs(values[key] - previous[key]) for key in values) < 15
        previous = values
    assert home.sim_moment().day == 24
    home.start_simulation()

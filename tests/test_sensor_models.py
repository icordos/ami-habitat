from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.runtime import Runtime, ScenarioError
from backend.scenarios import LAB308_DEFINITION, LAB308_SENSOR_MODELS, builtin_episode


def make_home(models=None):
    Runtime()
    from backend.virtual_devices import VirtualHome
    return VirtualHome(LAB308_DEFINITION, lambda: {}, sensor_models=models or LAB308_SENSOR_MODELS,
                       tick_interval=0.1, base_time="2026-09-24 09:00:00")


def test_light_brightness_toggle_and_cover_motion_combine():
    home = make_home()
    def read():
        return home.devices_by_id["internal_light_sensing_308"][1].get_all_attributes()["state"]
    def act(device, action, **args):
        assert home._execute_command(device, 1, "Virtual", action, args).success

    assert read() == 250
    act("lights_308", "turn_on")
    assert read() == 500.98
    act("lights_308", "turn_on", brightness=255)
    assert read() == 750
    act("lights_308", "turn_on", brightness=0)
    assert read() == 250
    act("lights_308", "turn_on", brightness=255)
    act("blinds_308", "open_cover")
    assert read() == 750  # Target changes alone must not jump the reading.
    home._fast_forward_to(150)
    assert read() == 1125
    act("blinds_308", "stop_cover")
    home._fast_forward_to(250)
    assert read() == 1125
    act("lights_308", "toggle")
    assert read() == 625
    act("blinds_308", "open_cover")
    home._fast_forward_to(400)
    assert read() == 1000
    act("blinds_308", "close_cover")
    home._fast_forward_to(700)
    assert read() == 250
    assert home.devices_by_id["external_light_sensing_308"][1].get_all_attributes()["state"] == 5000


def test_relationships_are_configurable_not_hardcoded():
    models = deepcopy(LAB308_SENSOR_MODELS)
    models["internal_light_sensing_308"]["lights"]["lights_308"] = 100
    home = make_home(models)
    assert home._execute_command("lights_308", 1, "Virtual", "turn_on", {"brightness": 255}).success
    assert home.devices_by_id["internal_light_sensing_308"][1].get_all_attributes()["state"] == 350


def test_api_snapshot_read_form_and_reload_agree(tmp_path):
    with TestClient(create_app(Runtime(scenario_dir=tmp_path))) as client:
        sensor = "/workspaces/lab308/artifacts/internal_light_sensing_308/properties/state"
        light = "/workspaces/lab308/artifacts/lights_308/actions/"
        for action, args, expected in [("turn_on", {"brightness": 255}, 750),
                                       ("turn_on", {"brightness": 51}, 350), ("turn_off", {}, 250)]:
            assert client.post(light + action, json=args).status_code == 200
            assert client.get(sensor).json() == expected
            devices = client.get("/api/state").json()["rooms"]["lab308"]["devices"]
            assert next(d for d in devices if d["device_id"] == "internal_light_sensing_308")["attributes"]["state"] == expected
        client.post(light + "turn_on", json={"brightness": 255})
        assert client.post(light + "turn_on", json={"brightness": 999}).status_code == 422
        assert client.get(sensor).json() == 750
        client.post("/api/scenarios/load", json={"scenario_id": "lab308"})
        assert client.get(sensor).json() == 250


@pytest.mark.parametrize("field,value", [("external_sensor", "internal_light_sensing_308"),
    ("cover", "lights_308"), ("closed_transmission", -1), ("open_transmission", float("nan")),
    ("lights", {"missing": 200}), ("lights", {"lights_308": True})])
def test_bad_models_leave_active_scenario_intact(tmp_path, field, value):
    import json
    runtime = Runtime(scenario_dir=tmp_path)
    try:
        runtime.load("lab308")
        home, revision = runtime.home, runtime.revision
        episode = builtin_episode("lab308")
        episode["sensor_models"]["internal_light_sensing_308"][field] = value
        (tmp_path / "bad.json").write_text(json.dumps(episode))
        with pytest.raises(ScenarioError):
            runtime.load("bad.json")
        assert runtime.home is home and runtime.revision == revision
    finally:
        runtime.close()

"""Built-in episodes stay in memory; Lab 308 preserves the reference device configuration."""
from copy import deepcopy
import yaml

DEFAULT_SCENARIO_ID = "lab308"

LAB308_YAML = r"""version: 1

devices:
  lights_308:
    - platform: light
      support_brightness: true
      support_color: true
      initial_value: 'off'        # on / off
      initial_brightness: 128     # 0-255 ≈ 50 %

  blinds_308:
    - platform: cover
      initial_value: 'closed'    # 'open' or 'closed'
      open_close_duration: 30    # seconds to go 0 ↔ 100 %
      open_close_tick: 1         # update interval while moving

  internal_light_sensing_308:
    - platform: sensor
      name: internal_light_sensing_308
      class: illuminance
      unit_of_measurement: lx
      initial_value: 250

  external_light_sensing_308:
    - platform: sensor
      name: external_light_sensing_308
      class: illuminance
      unit_of_measurement: lx
      initial_value: 5000

  temperature_sensing_308:
    - platform: sensor
      name: temperature_sensing_308
      class: temperature
      unit_of_measurement: °C
      initial_value: 22

  person_counter_308:
    - platform: sensor
      name: person_counter_308
      unit_of_measurement: persons
      initial_value: 0

  clock_308:
    - platform: sensor
      name: clock_308
      class: timestamp
"""
LAB308_DEFINITION = yaml.safe_load(LAB308_YAML)

# Simulation relationships are separate from the imported device settings.
LAB308_SENSOR_MODELS = {
    "internal_light_sensing_308": {
        "external_sensor": "external_light_sensing_308",
        "cover": "blinds_308",
        "closed_transmission": 0.05,
        "open_transmission": 0.20,
        "lights": {"lights_308": 500.0},
    },
}

_BUILTINS = {
    "lab308": {
        "name": "Lab 308 (built-in)",
        "episode": {
            "query": "Explore Lab 308. Control the color light and blinds, and inspect its five sensors.",
            "virtual_devices": LAB308_DEFINITION,
            "sensor_models": LAB308_SENSOR_MODELS,
            "initial_home_config": {
                "tick_interval": 0.1,
                "base_time": "2026-09-24 09:00:00",
                "enable_aggregators": False,
                "rooms": {"lab308": {"devices": []}},
            },
        },
    },
}


def builtin_catalog():
    return [{"id": sid, "name": entry["name"], "source": "builtin",
             "is_default": sid == DEFAULT_SCENARIO_ID} for sid, entry in _BUILTINS.items()]


def builtin_episode(scenario_id):
    entry = _BUILTINS.get(scenario_id)
    return deepcopy(entry["episode"]) if entry is not None else None

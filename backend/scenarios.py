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

# Embedded HASP semantic profile from aimas-upb/llm-agents-for-ami (BEIA-prototype: beia.yaml).
BEIA_PROFILE_YAML = r"""version: 1

hasp:
  areas: [peroni_22, garaj, telemetrie, invertoare, solaredge]
  clock_entity: sensor.sim_time
  ha_url: ws://localhost:8123/api/websocket
  port: 8080
  base_ws_uri: http://localhost:8080/

semantic:
  areas:
    peroni_22:  {location_class: "homeont:Kitchen"}
    garaj:      {location_class: "homeont:Garage"}
    telemetrie: {group_class: "homeont:DeviceGroup"}
    invertoare: {group_class: "homeont:DeviceGroup"}
    solaredge:  {group_class: "homeont:DeviceGroup"}

  devices:
    "Blue Air Garage":
      device_class: ["homeont:AirPurifier", "homeont:Dehumidifier"]
      properties:
        fan: "homeont:AirPurifierOnOff"
        fan_percentage: "homeont:AirPurifierFanSpeed"
    "Televizor Samsung QE75Q800TATXXH":
      device_class: "homeont:Tv"
      properties:
        switch: "homeont:TvOnOff"
    "Broadlink RM4 pro Garaj":
      device_class: "homeont:InfraredBlaster"
      commands:
        send_command_set_value: "homeont:SendCodeCommand"
      effects: []
    "RFBridge433":
      device_class: "homeont:RadioBridge"
      commands:
        send_code_set_value: "homeont:SendCodeCommand"
      effects: []
    "Homematic CCU3":
      device_class: "homeont:HomeAutomationHub"
    "Camera termica 1": &thermal_camera
      device_class: "homeont:ThermalCamera"
      properties:
        max_temperature: "homeont:SurfaceTemperatureMax"
        min_temperature: "homeont:SurfaceTemperatureMin"
        average_temperature: "homeont:SurfaceTemperatureAverage"
        alarm_threshold: "homeont:TemperatureAlarmThreshold"
    "Camera termica 2": *thermal_camera
    "Weather station 70:ee:50:2e:da:88":
      device_class: "homeont:WeatherStation"
    "SolarAssistant Effekta":
      device_class: "homeont:HybridInverter"
      properties:
        pv_power: "homeont:PhotovoltaicPower"
        grid_power: "homeont:GridPower"
        battery_power: "homeont:BatteryPower"
        load_power: "homeont:LoadPower"
        battery_state_of_charge: "homeont:BatteryStateOfCharge"
        load_percentage: "homeont:InverterLoad"
        device_mode: "homeont:InverterOperatingMode"
        temperature: "homeont:DeviceInternalTemperature"
        charger_source_priority: "homeont:EnergySourcePriority"
        output_source_priority: "homeont:EnergySourcePriority"
    "Solaredge I4":
      device_class: "homeont:SolarInverter"
      properties:
        dc_power: "homeont:PhotovoltaicPower"
        temperature: "homeont:DeviceInternalTemperature"
        status: "homeont:InverterOperatingMode"
    "Solaredge I4 M1":
      device_class: "homeont:EnergyMeter"
      properties:
        ac_power:
          class: "homeont:GridPower"
          description: "positive: exported to the grid; negative: imported from it"
        exported_kwh: "homeont:EnergyExported"

  ranges:
    air_temperature: {min: 16, max: 26, unit: degC}
    carbon_dioxide_concentration: {max: 1000, unit: ppm}
    pm25_mass_concentration: {max: 25, unit: "μg/m³"}
"""
BEIA_PROFILE = yaml.safe_load(BEIA_PROFILE_YAML)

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
    "beia": {
        "name": "BEIA Living Lab (built-in)",
        "episode": {
            "query": (
                "Explore the BEIA Living Lab across Garaj, Peroni 22, Telemetrie, Invertoare, and SolarEdge. "
                "Monitor air quality, climate, windows, solar production, and grid export/import."
            ),
            "beia_lab": True,
            "hasp_profile": BEIA_PROFILE,
            "initial_home_config": {
                "tick_interval": 0.1,
                "base_time": "2026-09-24 12:00:00",
                "enable_aggregators": False,
                "rooms": {area: {"devices": []} for area in BEIA_PROFILE["hasp"]["areas"]},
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

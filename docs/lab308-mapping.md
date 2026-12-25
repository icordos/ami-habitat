# Lab 308: exact YAML import

The device settings come from [lab308.yaml in the EUMAS 2026 AmI agents](https://github.com/aimas-upb/llm-agents-for-ami/blob/dabcbd005b7f236e7853579988fe076403104cf9/ami_agents/environment/integration/HomeAssistant/lab308.yaml).

The seven device configurations are stored as `LAB308_YAML` in `backend/scenarios.py` and parsed into memory. Startup does not depend on that external file. The built-in remains `lab308`; file-backed episodes remain available alongside it.

`backend/virtual_devices.py` implements local SimuHome `Device` and `Home` extensions. All seven devices belong to the simulator's device registry and use its queue and virtual clock. There are exactly seven devices, sidebar entries, models and HASP artifacts. No automatic humidity, PM10, room-environment or `__presence` artifacts are added.

| Original ID | Preserved configuration and behavior |
|---|---|
| `lights_308` | Light; brightness/color support; initially off; brightness 128 on the original 0–255 scale. On/off/toggle plus brightness and hue/saturation control. |
| `blinds_308` | Cover; initially closed; full travel 30 simulation seconds; movement updates every 1 simulation second. Open/close/stop and position control. 0 = closed, 100 = open. |
| `internal_light_sensing_308` | Sensor; original name; class `illuminance`; unit `lx`; initial value 250. |
| `external_light_sensing_308` | Sensor; original name; class `illuminance`; unit `lx`; initial value 5000. Positioned outside the lab in Godot. |
| `temperature_sensing_308` | Sensor; original name; class `temperature`; unit `°C`; initial value 22. |
| `person_counter_308` | Sensor; original name; unit `persons`; initial value 0. Live character count, with the existing six-second viewer lease. |
| `clock_308` | Sensor; original name; class `timestamp`. ISO 8601 timestamp with UTC offset, driven by SimuHome virtual time. |

The YAML does not specify an initial color, clock epoch, room geometry, or physical sensor coupling. AmI-Habitat defaults the light to white (`hs_color: [0, 0]`), uses the scenario's configured virtual epoch, and generates the layout. Relationships are stored separately in the episode's `sensor_models` (`LAB308_SENSOR_MODELS` in `backend/scenarios.py`), preserving the original YAML and all seven device identities.

The indoor illuminance model is `external_lux × (0.05 + 0.15 × current_opening / 100) + lamp_lux`. The lamp contributes `500 × brightness / 255` while on and zero while off. These configurable simulation coefficients are not measurements of the real lab. With the initial 5000 lx outside, closed blinds give 250 lx with the lamp off or 750 lx at full brightness; fully open blinds give 1000 or 1500 lx respectively. Readings use actual blind position, changing every movement tick; stopping freezes the daylight contribution. Lamp effects are immediate, and Godot displays the backend reading on refresh. Hue/saturation do not alter this simplified illuminance model.

Each model maps a sensor ID to `external_sensor`, `cover`, `closed_transmission`, `open_transmission`, and a `lights` object mapping lamp IDs to maximum lux. Virtual-device JSON episodes can supply the same structure. References and coefficients are validated before replacing the active scenario. The external-light and temperature readings start at their configured values and follow the [simulated weather](ENVIRONMENT.md); character presence and clock progression drive their respective sensors.

Each snapshot device retains its complete YAML settings under `configuration`. Properties use the original values and units, without Matter range conversion. `state`, `brightness`, `hs_color`, `current_position`, etc. are readable through the corresponding HASP artifact. Sensor units are exposed as `unit_of_measurement`, and classes as `device_class`.

Examples:

```sh
curl -sS http://127.0.0.1:8088/workspaces/lab308/artifacts/external_light_sensing_308/properties/state
curl -sS http://127.0.0.1:8088/workspaces/lab308/artifacts/person_counter_308/properties/state
curl -sS http://127.0.0.1:8088/workspaces/lab308/artifacts/clock_308/properties/state
curl -sS -X POST -H 'Content-Type: application/json' \
  -d '{"brightness":255,"hs_color":[120,100]}' \
  http://127.0.0.1:8088/workspaces/lab308/artifacts/lights_308/actions/turn_on
curl -sS -X POST -H 'Content-Type: application/json' -d '{"position":50}' \
  http://127.0.0.1:8088/workspaces/lab308/artifacts/blinds_308/actions/set_cover_position
```

Actions are advertised through WoT/HASP forms. Brightness is an integer 0–255; hue is 0–360 degrees and saturation 0–100 percent; cover targets are integers 0–100. Invalid inputs return 422 without changing state. Unsupported actions return 404. The optional `X-AmI-Habitat-Revision` header rejects stale actions with 409. Sensor values are read-only. TD-SOSA queries include the indoor sensor effects of lights and blinds. [Focus and WebSub](hasp-contract.md) can report those changes.

The [optional compatibility check](../CONTRIBUTING.md#python-tests) compares the embedded definition to the reference YAML. The regular tests verify all seven simulator devices and RDF artifacts, preserve initial values and units, exercise discovered light actions and input validation, measure cover travel/tick/stop/reversal using SimuHome fast-forward, check clock progression, and verify character-count expiry and reload reset. The Godot smoke test checks device picking, color/brightness and blind animation; the character test uses the original counter endpoint.

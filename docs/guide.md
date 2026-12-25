# Exploring a home

**Lab 308** loads by default. `backend/scenarios.py` keeps the settings from the reference `lab308.yaml` in memory. Its seven entries become seven SimuHome device extensions, retaining their IDs, platform settings, sensor names/classes/units and initial values. No humidity, PM10, generic environment or extra presence artifacts are added to this scenario. See [the complete mapping](lab308-mapping.md).

## Time and weather

The **Environment** panel sets the time of day, speed and outdoor conditions of any scenario. Click its heading to collapse it, or hide it with the chart button in the toolbar. See [the environment model](ENVIRONMENT.md).

## Devices and controls

Select the color light for on/off, brightness (0–255), and color controls. Select the blinds for open/close/stop and a target opening. Full travel takes 30 simulation seconds, with position updates every second. Internal/external light sensors start at 250/5000 lx, temperature at 22°C, and the people counter at zero. The people counter tracks the character; the clock follows SimuHome's virtual time. The indoor light sensor responds to lamp brightness and actual blind motion using the scenario's configurable [sensor model](lab308-mapping.md). Godot and HASP read the same simulated value.

The scenario picker lists **Lab 308 (built-in)** first, followed by episodes discovered dynamically from `SCENARIO_DIR`. Choose any scenario and click **Load home**. The house is generated with connected rooms, a central hallway, cutaway walls/windows, wood or tile flooring, room-specific furniture, and a landscaped garden. Click an appliance in the scene or select it in the sidebar to inspect its live state. The sidebar shows live readings, units, and device states. Enable **Device attributes** for the original simulator values.

Use the moon or sun button beside the clock to switch between daylight and evening. The scene follows the simulated sun until you use this switch; switching back, or pressing Reset, follows it again. This is a visual preference. The simulation clock, sensor readings and device states are independent of this switch. The lamp follows its simulated color and brightness, and opening Lab 308’s blinds admits more light in the daylight view. The focus button resets the camera. **Controls** opens a shortcut guide.

![Lab 308 in the evening](lab308-evening.png)

Move the resident with **WASD / arrow keys** (relative to the camera), hold **Shift** to run, **Space** to hop, and **R** to return to the entrance. Walk through doorways; walls, appliances and major furniture block movement. Scroll to zoom, middle-drag to pan, **Q/E** to rotate, and **Home** to reset the camera. On startup, the viewer reconnects to the active scenario or loads the first available one.

Walk up to a controllable device and face it to reveal its contextual actions. **Press F** for the first action or click a button: lights offer **Turn on** or **Turn off** according to their latest state; blinds offer **Open**, **Close**, and **Stop** while moving. Actions go through the HASP backend and update the 3D object after confirmation. You must be in the same room, within reach, and have a clear line of sight. Walking away, turning away, or switching scenarios cancels a waiting interaction. These prompts use supported backend actions; read-only sensors and native devices without implemented actions do not advertise controls.

![Contextual light action](interaction-preview.png)

Lab 308 uses its original **person_counter_308** sensor. Dynamic SimuHome rooms have a **People presence** sensor. Entering a room sets its presence to true and increases its people count; leaving for the hallway or outdoors clears it. Sensor lights and the inspector show the backend-confirmed values. Multiple viewers contribute separate residents. A disconnected viewer expires after six seconds; switching scenarios clears occupancy and returns the character to the entrance.

Dynamic SimuHome episodes receive separate temperature, humidity, light and PM10 sensors where the simulator supplies those measurements. Lab 308 uses only its five explicitly declared sensors. Click a sensor model or its sidebar entry to inspect its live reading and unit. Instruments have labeled displays; appliance inspectors show only their own properties. Sensors sample the room physics in Python and expose the same readings through HASP.

Single-room scenarios use a compact footprint with an entrance and no patio.

![Lab 308 with its exact devices](lab308-exact-preview.png)

![Resident triggering room presence](character-preview.png)

## Scene generation

Godot generates an illustrative floor plan and furniture. Only scenario devices and AmI-Habitat sensors expose simulated state.

Visual configuration lives in `godot/room_styles.json` (room palette, flooring and furnishing style) and `godot/device_catalog.json` (device display names). `house_builder.gd` handles layout and `props.gd` creates furniture and appliance models. `surfaces.gd` draws finishes, `garden.gd` places vegetation, `lighting.gd` controls scene lighting, and `dashboard.gd` builds the interface. Unknown room names receive a furnished fallback; unknown visual device types receive a generic model. The simulator still needs to support their device behavior.

Device indicators and lamps reflect live power state, fans animate when powered, and blind positions reflect the simulator's cover position. Visual effects do not change simulation state.

## Backend configuration

- `SIMUHOME_ROOT`: external SimuHome checkout for the separate backend; default `../SimuHome`. The source launcher needs a checkout or a [locally generated fallback](../backend/resources/README.md).
- `SCENARIO_DIR`: directory of episode JSON files; defaults to SimuHome's `data/benchmark`. Subdirectories are supported. Use this for custom generated episodes.
- `AMI_HABITAT_API_URL`: Godot's backend URL (also accepts the older `REALHOME_API_URL`); default `http://127.0.0.1:8088`.
- `TD_SOSA_PROPERTY_RANGES`: optional JSON object of desired property targets; see [TD-SOSA](td-sosa.md).
- `GRAPH_SNAPSHOT_DIR`: graph export directory; default `graph_snapshots/` inside this repository.

The backend loads the in-memory `lab308` scenario on startup, even when `SCENARIO_DIR` is empty or missing. Reconnecting viewers show the backend's currently selected scenario. Loading validates a candidate world before replacing the active one; a failed load preserves the current simulation. Switching scenarios resets virtual time and increments a revision so Godot rebuilds its scene. Reloading Lab 308 creates a fresh simulation from its hardcoded defaults; it never writes an episode file. A dynamic `lab308.json` remains a separate selectable scenario.
